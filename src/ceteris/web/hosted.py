# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Hosted mode: "Try it on the web" (ADR-045).

`ceteris serve --hosted` runs this instead of the local app. The local app (`create_app`) is unchanged and still
answers only on 127.0.0.1; here, an outer layer sits in front of it and:

- gives every visitor their own copy of the local app, with its own folder under `<root>/sessions/<id>`: their
  uploads, workspaces, saved reviews and runs live there and nowhere else. A visitor is known by a random cookie;
- deletes that folder 3 hours after the visit started, or 1 hour after the visitor was last seen, whichever comes
  first (and everything at start-up, since sessions live in memory only). "Delete my data now" deletes at once;
- caps what one visitor and the whole site can spend on the AI: questions and model calls per visitor, dollars
  per visitor and per day, and how many questions run at once. The AI key stays on the server;
- keeps masking on, switches off the GitHub reader (it would use the owner's token) and free SQL;
- accepts only the configured public host names, and checks Origin on every write as well as the X-Ceteris header.

Rows never go to the AI here either: the same code runs; only who can reach it changed.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.requests import ClientDisconnect

from ceteris.web.check_api import Checker, add_check_routes
from ceteris.web.limits import Limits, TrialLimitReached, read_capped

HERE = Path(__file__).parent
STATIC = HERE / "static"
SITE = HERE / "site"
HOSTED_STATIC = HERE / "hosted_static"
COOKIE = "ceteris_session"
SID = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
# Pages may set inline style attributes (the answer's range bar does); never inline scripts.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; font-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
       "object-src 'none'")  # fmt: skip

MAX_REQUEST = 256 * 1024  # bytes in any request to the made-up shop that isn't an uploaded file
WAIT_FOR_TURN = 60  # seconds
BUSY = "The web version is busy with other visitors. Try again in a minute."

HOSTED_LIMITS = Limits(
    upload_bytes=10 * 1024 * 1024,
    csv_bytes=10 * 1024 * 1024,
    note_bytes=256 * 1024,
    max_files=20,
    max_rows=200_000,
    max_columns=200,
    max_datasets=3,
    max_workspaces=3,
)


NO_UPLOADS = "Using your own files is off on the web version: it runs on the made-up shop and the examples. For your own launch, use /check."


def _adds_data(path: str) -> bool:
    """Requests that add or change a visitor's own data: uploads, new workspaces and their files, builds,
    column meanings and exposure logs. Switching back to the simulated company stays allowed."""
    return (
        path == "/api/datasets/upload"
        or path == "/api/workspace"
        or path.startswith("/api/workspace/")
    )


def _heavy(path: str) -> bool:
    """The shop's requests that load or compute on whole tables. They run one at a time for the whole site."""
    return (
        path in ("/api/analyze", "/api/plan")
        or path.startswith("/api/datasets/")
        or path.endswith(("/rerun", "/guardrails"))
    )


@dataclass(frozen=True)
class HostedSettings:
    root: Path  # a folder used only for this; its sessions/ subfolder is emptied at start
    public_hosts: tuple[str, ...]  # Host names the site answers on, e.g. ("ceteris.example",)
    https: bool = True  # Secure cookie and HSTS; False only for a local preview over http
    trust_proxy: bool = False  # take the visitor's address from X-Forwarded-For (behind one proxy)
    client_ip_header: str = (
        ""  # with trust_proxy: a header holding only the visitor's address (Render: true-client-ip)
    )
    session_hours: float = 3.0  # deleted this long after the visit started...
    idle_minutes: float = 60.0  # ...or this long after the visitor was last seen
    max_sessions: int = 100
    sessions_per_ip_per_hour: int = 5
    checks_per_ip_per_hour: int = 60  # requests to "check your own launch"; one check takes 2 or 3
    questions_per_session: int = 6  # agent runs
    calls_per_session: int = 150  # model calls of any kind
    usd_per_session: float = 0.25
    runs_at_once: int = 3
    calls_per_day: int = 3000
    calls_per_ip_per_day: int = 200  # so one visitor can't use up everybody's day
    usd_per_day: float = 5.0
    input_usd_per_mtok: float = 0.30
    output_usd_per_mtok: float = 2.50
    disk_mb_per_session: int = 50
    limits: Limits = HOSTED_LIMITS
    demo_template: Path | None = None  # the simulated company; built under root at start if None
    examples: Path | None = None  # answers to the check's examples, if worked out beforehand
    uploads: bool = (
        True  # False: the simulated company and the examples only (the $0 deployment, ADR-046)
    )

    @classmethod
    def from_env(cls, root: Path | None = None, hosts: str = "", **over) -> HostedSettings:
        """CETERIS_HOSTED_ROOT, CETERIS_HOSTED_HOSTS (comma-separated), CETERIS_HOSTED_HTTPS, ..._TRUST_PROXY,
        ..._CLIENT_IP_HEADER, ..._UPLOADS, ..._USD_PER_DAY, ..._USD_PER_SESSION, ..._QUESTIONS_PER_SESSION,
        ..._MAX_SESSIONS, ..._RUNS_AT_ONCE, ..._CALLS_PER_DAY, ..._DEMO_TEMPLATE, ..._EXAMPLES."""
        env = os.environ.get
        hosts = hosts or env("CETERIS_HOSTED_HOSTS", "")
        names = tuple(h.strip().lower() for h in hosts.split(",") if h.strip())
        if not names:
            raise ValueError(
                "Hosted mode needs the public host name(s): CETERIS_HOSTED_HOSTS=your.domain"
            )
        num = {k: env(f"CETERIS_HOSTED_{k.upper()}") for k in
               ("usd_per_day", "usd_per_session", "questions_per_session", "max_sessions",
                "runs_at_once", "calls_per_day")}  # fmt: skip
        kw: dict = {k: (float(v) if k.startswith("usd") else int(v)) for k, v in num.items() if v}
        flag = lambda k, d: env(k, d).lower() in ("1", "true", "yes")  # noqa: E731
        kw |= {
            "https": flag("CETERIS_HOSTED_HTTPS", "true"),
            "trust_proxy": flag("CETERIS_HOSTED_TRUST_PROXY", "false"),
            "uploads": flag("CETERIS_HOSTED_UPLOADS", "true"),
            "client_ip_header": env("CETERIS_HOSTED_CLIENT_IP_HEADER", "").strip().lower(),
        }
        if env("CETERIS_HOSTED_DEMO_TEMPLATE"):  # built when the image was made (ADR-049)
            kw["demo_template"] = Path(env("CETERIS_HOSTED_DEMO_TEMPLATE", ""))
        if env("CETERIS_HOSTED_EXAMPLES"):
            kw["examples"] = Path(env("CETERIS_HOSTED_EXAMPLES", ""))
        base = Path(root or env("CETERIS_HOSTED_ROOT", "") or Path.home() / ".ceteris-hosted")
        return cls(root=base, public_hosts=names, **(kw | over))


@dataclass
class Session:
    sid: str
    folder: Path
    ip: str
    created: float
    seen: float
    app: object = None
    questions: int = 0
    running: int = 0
    calls: int = 0
    usd: float = 0.0
    ended: bool = False


class Budget:
    """The money and call caps, per visitor and for the whole site. Thread-safe: runs call the AI from threads."""

    def __init__(self, s: HostedSettings, clock: Callable[[], float]):
        self.s, self.clock, self.lock = s, clock, threading.Lock()
        self.day, self.calls_today, self.usd_today, self.running = "", 0, 0.0, 0
        self.by_ip: Counter[str] = Counter()

    def _roll(self) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if today != self.day:
            self.day, self.calls_today, self.usd_today = today, 0, 0.0
            self.by_ip.clear()

    def _why_not(self, sess: Session) -> str:
        self._roll()
        if sess.ended:
            return "This web session has ended and its data was deleted. Reload the page to start a new one."
        if self.calls_today >= self.s.calls_per_day or self.usd_today >= self.s.usd_per_day:
            return "The web version has used today's AI allowance. Try again tomorrow (UTC), or install Ceteris and use your own key."
        if self.by_ip[sess.ip] >= self.s.calls_per_ip_per_day:
            return "Your network has used its AI allowance for today. Try again tomorrow (UTC), or install Ceteris and use your own key."
        if sess.calls >= self.s.calls_per_session or sess.usd >= self.s.usd_per_session:
            return "This visit has used its AI allowance. Install Ceteris to keep going with your own key."
        return ""

    def refresh(self) -> None:
        """Forget yesterday's counts and addresses even when nobody calls the AI."""
        with self.lock:
            self._roll()

    def refusal(self, sess: Session) -> str:
        """Why the next model call can't be made, or "" if it can."""
        with self.lock:
            return self._why_not(sess)

    def take(self, sess: Session) -> None:
        """Count a call before it is made: several at once can't slip past a cap, and one that fails still counts."""
        with self.lock:
            why = self._why_not(sess)
            if why:
                raise TrialLimitReached(why)
            sess.calls += 1
            self.calls_today += 1
            self.by_ip[sess.ip] += 1

    def record(self, sess: Session, tokens_in: int, tokens_out: int) -> None:
        """What a call that was answered cost."""
        usd = (
            tokens_in * self.s.input_usd_per_mtok + tokens_out * self.s.output_usd_per_mtok
        ) / 1e6
        with self.lock:
            self._roll()
            sess.usd += usd
            self.usd_today += usd


class CappedProvider:
    """Wraps the real provider: checks the caps before each call and counts tokens after. It offers native tool
    calling only when the wrapped provider does, so the agent behaves exactly as it would locally."""

    def __init__(self, inner, sess: Session, budget: Budget):
        self._inner, self._sess, self._budget = inner, sess, budget

    def complete(self, system: str, prompt: str, schema: dict):
        self._budget.take(self._sess)
        out = self._inner.complete(system, prompt, schema)
        self._budget.record(self._sess, out.input_tokens, out.output_tokens)
        return out

    def __getattr__(self, name: str):
        if name == "complete_step":
            native = self._inner.complete_step  # AttributeError if it has none: keep that

            def complete_step(system, prompt, tools):
                self._budget.take(self._sess)
                out = native(system, prompt, tools)
                self._budget.record(self._sess, out.input_tokens, out.output_tokens)
                return out

            return complete_step
        return getattr(self._inner, name)  # model, providers, switches ...


class RunGate:
    """One question at a time per visitor, `runs_at_once` for the whole site, `questions_per_session` per visit."""

    def __init__(self, sess: Session, hosted: Hosted):
        self.sess, self.h = sess, hosted

    def enter(self) -> str:
        h, s = self.h, self.sess
        why = h.budget.refusal(s)
        if why:
            return why
        with h.budget.lock:
            if s.running:
                return "One question at a time: wait for the current one to finish."
            if s.questions >= h.s.questions_per_session:
                return f"This visit has asked its {h.s.questions_per_session} questions. Install Ceteris to keep going with your own key."
            if h.budget.running >= h.s.runs_at_once:
                return "The web version is busy answering other visitors. Try again in a minute."
            s.running += 1
            s.questions += 1
            h.budget.running += 1
        return ""

    def leave(self) -> None:
        with self.h.budget.lock:
            self.sess.running = max(0, self.sess.running - 1)
            self.h.budget.running = max(0, self.h.budget.running - 1)


def _default_provider():
    """The configured provider without the fallback: on the web, rows' column names and notes go to one named
    provider only (ADR-045)."""
    from ceteris.config import load_config
    from ceteris.llm.settings import make_provider
    from ceteris.paths import config_path

    cfg = load_config(config_path()).llm
    return make_provider(cfg.provider, cfg.model)


def build_demo_template(folder: Path) -> Path:
    """The simulated company, built once per server; every visitor reads it through links."""
    if not (folder / "company.db").exists():
        from ceteris.demo_company.enterprise import add_enterprise_sources
        from ceteris.demo_company.generate import DEV, build

        build(DEV, folder)
        add_enterprise_sources(DEV, folder)
    return folder


def _dir_bytes(folder: Path) -> int:
    total = 0
    for p in folder.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def _json(status: int, detail: str) -> Response:
    return JSONResponse({"detail": detail}, status_code=status)


def _again(body: bytes, receive):
    """A `receive` that hands over a body that was already read."""
    told = False

    async def replay():
        nonlocal told
        if told:
            return await receive()
        told = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay


class Hosted:
    """The ASGI app for `ceteris serve --hosted`."""

    def __init__(
        self,
        settings: HostedSettings,
        provider_factory: Callable[[], object] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        from ceteris import redact

        self.s, self.clock = settings, clock
        self.base_provider = provider_factory or _default_provider
        self.budget = Budget(settings, clock)
        self.sessions: dict[str, Session] = {}
        self.ip_log: dict[str, list[float]] = {}
        self.check_log: dict[str, list[float]] = {}
        self.checker = Checker(prepared=settings.examples)
        self.lock = threading.Lock()
        self.turn = threading.Lock()  # held by the one heavy request that is running
        self.sessions_dir = settings.root / "sessions"
        if (
            self.sessions_dir.exists()
        ):  # sessions live in memory: anything on disk is from an earlier run
            shutil.rmtree(self.sessions_dir)
        self.sessions_dir.mkdir(parents=True)
        self.demo = settings.demo_template or build_demo_template(settings.root / "demo_company")
        redact.ENABLED = True
        self.site = self._site()
        self._stop = threading.Event()

    # ----- sessions -----
    def _new_session(self, ip: str) -> Session | str:
        now = self.clock()
        with self.lock:
            recent = [t for t in self.ip_log.get(ip, []) if now - t < 3600]
            if len(recent) >= self.s.sessions_per_ip_per_hour:
                return "Too many new sessions from your network in the last hour. Try again later."
            if len(self.sessions) >= self.s.max_sessions:
                return "The web version is full right now. Try again in a little while, or install Ceteris."
            self.ip_log[ip] = [*recent, now]
            sid = secrets.token_urlsafe(32)
            sess = Session(sid, self.sessions_dir / sid, ip, now, now)
            self.sessions[sid] = sess
        try:
            self._make_folder(sess)
        except OSError:
            self.end(sess)
            return "The web version is out of space right now. Try again in a little while."
        from ceteris.web.app import create_app

        sess.app = create_app(
            provider_factory=lambda: CappedProvider(self.base_provider(), sess, self.budget),
            trace_dir=None,
            home=sess.folder / "home",
            demo_dir=sess.folder / "demo_company",
            limits=self.s.limits,
            hosted=True,
            run_gate=RunGate(sess, self),
        )
        return sess

    def _make_folder(self, sess: Session) -> None:
        """Own folders for what a visitor writes; links (read-only use) to the shared simulated company."""
        demo = sess.folder / "demo_company"
        (sess.folder / "home").mkdir(parents=True)
        demo.mkdir()
        for item in self.demo.iterdir():
            if item.name != "reviews":
                (demo / item.name).symlink_to(item.resolve(), target_is_directory=item.is_dir())
        (demo / "reviews").mkdir()

    def end(self, sess: Session) -> None:
        """Stop the visitor's runs and delete everything they stored."""
        with self.lock:
            self.sessions.pop(sess.sid, None)
        sess.ended = True
        for state in getattr(getattr(sess.app, "state", None), "jobs", {}).values():
            state["cancel"] = True
        shutil.rmtree(sess.folder, ignore_errors=True)

    def sweep(self) -> int:
        """Delete expired sessions, then any folder no live session owns (a run that was still going can
        recreate one). Returns how many sessions ended."""
        now = self.clock()
        expired = [
            x for x in list(self.sessions.values())
            if now - x.created > self.s.session_hours * 3600 or now - x.seen > self.s.idle_minutes * 60
        ]  # fmt: skip
        for x in expired:
            self.end(x)
        for d in list(
            self.sessions_dir.iterdir()
        ):  # listed first: a session made meanwhile is safe
            if d.name not in self.sessions:
                shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink(missing_ok=True)
        self.budget.refresh()
        with self.lock:
            for name in ("ip_log", "check_log"):
                log = getattr(self, name)
                fresh = {ip: ts for ip, ts in log.items() if any(now - t < 3600 for t in ts)}
                setattr(self, name, fresh)
        return len(expired)

    def start_sweeper(self, every: float = 60.0) -> threading.Thread:
        def loop():
            while not self._stop.wait(every):
                with contextlib.suppress(Exception):  # keep sweeping; the next pass retries
                    self.sweep()

        t = threading.Thread(target=loop, daemon=True, name="ceteris-sweeper")
        t.start()
        return t

    def status(self, sess: Session) -> dict:
        now = self.clock()
        ends = min(sess.created + self.s.session_hours * 3600, now + self.s.idle_minutes * 60)
        return {
            "active": True,
            "deleted_in_minutes": max(0, round((ends - now) / 60)),
            "at_the_latest_minutes": max(
                0, round((sess.created + self.s.session_hours * 3600 - now) / 60)
            ),
            "session_hours": self.s.session_hours,
            "idle_minutes": self.s.idle_minutes,
            "questions_left": max(0, self.s.questions_per_session - sess.questions),
            "questions_per_session": self.s.questions_per_session,
            "max_upload_mb": self.s.limits.csv_bytes // (1024 * 1024),
            "max_rows": self.s.limits.max_rows,
            "uploads": self.s.uploads,
            "ai_note": self.budget.refusal(sess),
        }

    # ----- requests -----
    def _ip(self, scope) -> str:
        """Who to count a request against. One IPv6 home or office holds a whole /64 of addresses."""
        got = self._address(scope)
        try:
            ip = ipaddress.ip_address(got)
        except ValueError:
            return got[:64]
        if ip.version == 4:
            return str(ip)
        return str(ip.ipv4_mapped or ipaddress.ip_network((int(ip) >> 64 << 64, 64)))

    def _address(self, scope) -> str:
        if self.s.trust_proxy and self.s.client_ip_header:
            got = self._header(scope, self.s.client_ip_header.encode("latin-1")).strip()
            if got:
                return got
        if self.s.trust_proxy:
            for k, v in scope.get("headers", []):
                if k == b"x-forwarded-for":
                    return v.decode("latin-1").split(",")[-1].strip()
        return (scope.get("client") or ("unknown", 0))[0]

    @staticmethod
    def _header(scope, name: bytes) -> str:
        for k, v in scope.get("headers", []):
            if k == name:
                return v.decode("latin-1")
        return ""

    def _host_ok(self, scope) -> bool:
        host = self._header(scope, b"host").lower().rsplit(":", 1)[0].strip("[]")
        return host in self.s.public_hosts

    def _origin_ok(self, scope) -> bool:
        """Writes must come from this site. Browsers send Origin on every cross-site POST."""
        origin = self._header(scope, b"origin")
        if not origin:
            return True  # same-origin GET-less clients (tests, curl); the X-Ceteris header still applies
        try:
            return (urlsplit(origin).hostname or "").lower() in self.s.public_hosts
        except ValueError:  # not an address at all
            return False

    def session_of(self, scope) -> Session | None:
        c = SimpleCookie()
        try:
            c.load(self._header(scope, b"cookie"))
        except Exception:  # noqa: BLE001 - a malformed cookie is no session
            return None
        sid = c[COOKIE].value if COOKIE in c else ""
        return self.sessions.get(sid) if SID.match(sid) else None

    def _secure(self, send):
        https = self.s.https

        async def wrapped(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                have = {k.lower() for k, _ in headers}
                extra = {
                    b"x-content-type-options": b"nosniff",
                    b"referrer-policy": b"no-referrer",
                    b"x-frame-options": b"DENY",
                    b"content-security-policy": CSP.encode(),
                    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
                    b"cross-origin-opener-policy": b"same-origin",
                    b"cache-control": b"no-cache",  # revalidate, so a new release is never hidden
                }
                if https:
                    extra[b"strict-transport-security"] = b"max-age=31536000"
                headers += [(k, v) for k, v in extra.items() if k not in have]
                message = {**message, "headers": headers}
            await send(message)

        return wrapped

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.site(scope, receive, send)
        if scope["type"] != "http":
            return
        send = self._secure(send)
        # The host's own health check may use an internal address; /healthz shows nothing private.
        if not self._host_ok(scope) and scope["path"] != "/healthz":
            return await _json(403, "Unknown host.")(scope, receive, send)
        path = scope["path"]
        if path.startswith("/api/") and not path.startswith("/api/hosted/"):
            return await self._visitor(scope, receive, send)
        return await self.site(scope, receive, send)

    async def _visitor(self, scope, receive, send):
        method = scope["method"]
        if method not in ("GET", "HEAD") and not self._origin_ok(scope):
            return await _json(403, "Requests must come from this site.")(scope, receive, send)
        sess = self.session_of(scope)
        if sess is None:
            return await _json(401, "Your web session has ended (its data was deleted) or hasn't started. Reload the page to start a new one.")(scope, receive, send)  # fmt: skip
        sess.seen = self.clock()
        path = scope["path"]
        if path == "/api/github":
            return await _json(404, "Reading GitHub isn't available on the web version.")(
                scope, receive, send
            )
        uploads = path == "/api/datasets/upload" or (
            path.startswith("/api/workspace/") and path.endswith("/file")
        )
        if not self.s.uploads and method not in ("GET", "HEAD") and _adds_data(path):
            return await _json(403, NO_UPLOADS)(scope, receive, send)
        if (uploads or path == "/api/plan") and _dir_bytes(
            sess.folder
        ) > self.s.disk_mb_per_session * 1024 * 1024:
            return await _json(413, f"This visit has stored {self.s.disk_mb_per_session} MB, the web version's limit. Delete your data or install Ceteris.")(scope, receive, send)  # fmt: skip
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"host", b"cookie")]
        inner = {**scope, "headers": [(b"host", b"127.0.0.1"), *headers]}
        if method in ("GET", "HEAD"):
            return await sess.app(inner, receive, send)
        if not uploads:
            try:
                async with asyncio.timeout(20):
                    body = await read_capped(Request(scope, receive), MAX_REQUEST)
            except TimeoutError:
                return await _json(408, "That took too long to arrive. Try again.")(scope, receive, send)  # fmt: skip
            except HTTPException as e:
                return await _json(e.status_code, str(e.detail))(scope, receive, send)
            except ClientDisconnect:
                return None
            receive = _again(body, receive)
        if not _heavy(path):
            return await sess.app(inner, receive, send)
        if not await self._my_turn():
            return await _json(503, BUSY)(scope, receive, send)
        try:
            return await sess.app(inner, receive, send)
        finally:
            self.turn.release()

    async def _my_turn(self) -> bool:
        for _ in range(WAIT_FOR_TURN * 10 + 1):
            if self.turn.acquire(blocking=False):
                return True
            await asyncio.sleep(0.1)
        return False

    # ----- the site, the app page and the session API -----
    def _site(self) -> FastAPI:
        site = FastAPI(title="Ceteris", docs_url=None, redoc_url=None, openapi_url=None)
        cookie_age = int(self.s.session_hours * 3600)

        def need_write_header(request: Request) -> None:
            if request.headers.get("x-ceteris") != "1" or not self._origin_ok(request.scope):
                raise HTTPException(403, "Requests must come from this site.")

        @site.post("/api/hosted/session")
        def start(request: Request):
            need_write_header(request)
            sess = self.session_of(request.scope)
            if sess is None:
                made = self._new_session(self._ip(request.scope))
                if isinstance(made, str):
                    return _json(429 if "Too many" in made else 503, made)
                sess = made
            resp = JSONResponse(self.status(sess))
            resp.set_cookie(COOKIE, sess.sid, max_age=cookie_age, httponly=True, secure=self.s.https, samesite="strict", path="/")  # fmt: skip
            return resp

        @site.get("/api/hosted/session")
        def current(request: Request):
            sess = self.session_of(request.scope)
            if sess is None:
                return {"active": False, "session_hours": self.s.session_hours, "idle_minutes": self.s.idle_minutes,
                        "questions_per_session": self.s.questions_per_session,
                        "max_upload_mb": self.s.limits.csv_bytes // (1024 * 1024), "max_rows": self.s.limits.max_rows,
                        "uploads": self.s.uploads}  # fmt: skip
            sess.seen = self.clock()
            return self.status(sess)

        @site.delete("/api/hosted/session")
        def delete(request: Request):
            need_write_header(request)
            sess = self.session_of(request.scope)
            if sess is not None:
                self.end(sess)
            resp = JSONResponse({"deleted": True})
            resp.delete_cookie(COOKIE, path="/")
            return resp

        # ----- check your own launch: no session, no AI, nothing stored (ADR-057, ADR-059) -----
        def check_allowed(request: Request) -> str:
            need_write_header(request)
            ip, now = self._ip(request.scope), self.clock()
            with self.lock:
                recent = [t for t in self.check_log.get(ip, []) if now - t < 3600]
                if len(recent) >= self.s.checks_per_ip_per_hour:
                    wait = max(1, round((3600 - (now - min(recent))) / 60))
                    raise HTTPException(
                        429,
                        f"That's a lot of checks from your network this hour. Try again in about {wait} minute{'s' if wait > 1 else ''}.",
                    )
                self.check_log[ip] = [*recent, now]
            return ip

        add_check_routes(site, self.checker, check_allowed)

        @site.api_route("/check", methods=["GET", "HEAD"])
        @site.api_route("/check/", methods=["GET", "HEAD"])
        def check_page(request: Request):
            if request.method == "GET":
                self.checker.log("page_opened")
            return HTMLResponse((SITE / "check.html").read_text())

        @site.api_route("/healthz", methods=["GET", "HEAD"])
        def healthz():
            return {"ok": True, "sessions": len(self.sessions)}

        @site.api_route("/app", methods=["GET", "HEAD"])
        def app_page():
            return HTMLResponse(hosted_index(), headers={"Cache-Control": "no-cache"})

        site.mount("/static", StaticFiles(directory=STATIC), name="static")
        site.mount("/hosted", StaticFiles(directory=HOSTED_STATIC), name="hosted")
        site.mount("/", StaticFiles(directory=SITE, html=True), name="site")

        @site.exception_handler(404)
        def not_found(request: Request, exc: HTTPException):
            if request.url.path.startswith("/api/"):
                return _json(404, str(exc.detail))
            return HTMLResponse((SITE / "404.html").read_text(), status_code=404)

        return site


PRIVACY_WEB = (
    "<h2>Privacy</h2>\n        <p>This is the web version. Your questions, answers and anything you add are kept in a "
    "private folder on the server for this visit only, and deleted 3 hours after you start, 1 hour after you leave, "
    "or at once with &ldquo;Delete my data&rdquo;. The AI (Google Gemini) sees your question, table and column "
    "names and types, column descriptions, category labels, totals and the notes it reads, with emails and most phone and card numbers masked; never data "
    "rows. If this server uses Gemini's free tier, Google may use what is sent, so don't type anything private.</p>"
)


def hosted_index() -> str:
    """The app page with the web notice and the start gate. app.js is loaded by hosted.js only once a session
    exists, so the page never calls the API without one."""
    page = (STATIC / "index.html").read_text()
    page = re.sub(r"<h2>Privacy</h2>\s*<p>.*?</p>", PRIVACY_WEB, page, count=1, flags=re.S)
    page = page.replace(
        '<link rel="stylesheet" href="/static/styles.css">',
        '<link rel="stylesheet" href="/static/styles.css">\n  <link rel="stylesheet" href="/hosted/hosted.css">',
    )
    page = page.replace(
        "<main>",
        '<div id="web-bar" class="web-bar" role="region" aria-label="Web session"></div>\n  <main id="app-main" hidden>',
        1,
    )
    page = page.replace(
        '<script src="/static/app.js"></script>',
        '<script src="/hosted/hosted.js"></script>',
    )
    return page


def settings_summary(s: HostedSettings) -> str:
    return json.dumps(
        {k: str(v) if isinstance(v, Path) else v for k, v in s.__dict__.items() if k != "limits"}
        | {"limits": s.limits.__dict__},
        default=str,
    )
