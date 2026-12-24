# ruff: noqa: E501  (plain-words messages shown to visitors)
"""The requests behind /check, for the website and the installed copy alike (ADR-057, ADR-059).

This module stays light: pandas and scikit-learn are loaded by the first piece of work, not when the server starts,
so pages are served at once on a small server. All work runs on one thread of its own, so a long check never holds
up a page. When a few requests are already in progress, another is turned away and its file is never kept.
"""

from __future__ import annotations

import asyncio
import contextlib
import faulthandler
import json
import re
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.requests import ClientDisconnect

from ceteris.web.limits import CheckError, read_capped

SITE = Path(__file__).parent / "site"
EXAMPLES = SITE / "examples.json"
# Sized for the free server: 512 MB, of which the site itself uses about 220.
MAX_BYTES = 5 * 1024 * 1024
MAX_ANSWERS = 32 * 1024
MAX_FEEDBACK = 4000  # bytes
AT_ONCE = 4  # one running, three waiting
AT_ONCE_EACH = 2  # from one address
ARRIVING = (
    8  # uploads being received, counted apart: a slow one never takes a place in the queue for work
)
READ_SECONDS = 90  # to receive an upload
QUIET_SECONDS = 15  # without a single byte
STUCK_SECONDS = 300  # no real check takes this long, even on a tenth of a processor
BUSY = "Several people are checking a launch right now. Try again in a minute."


class Busy(RuntimeError):
    pass


def _clean(answers: dict) -> dict:
    """Answers without the empty ones, lists in a fixed order: for recognising the prefilled example."""
    return {k: sorted(v) if isinstance(v, list) else v for k, v in answers.items() if v}


class Checker:
    """One check at a time, and the counts that say whether anybody uses this."""

    def __init__(self, quiet: bool = False, prepared: Path | None = None) -> None:
        self.quiet = quiet  # the installed copy counts nothing
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="ceteris-check")
        self.lock = threading.Lock()
        self.inside: Counter[str] = Counter()  # waiting for the check thread, or on it
        self.arriving: Counter[str] = Counter()
        self.watched = False  # set by the website: see `_watch`
        self.examples = json.loads(EXAMPLES.read_text())
        self.example_files = {k: (SITE / e["file"]).read_bytes() for k, e in self.examples.items()}
        # Answers to the made-up examples: worked out when the image was made, or by `warm`.
        self.ready: dict[str, dict] = json.loads(prepared.read_text()) if prepared else {}

    def log(self, event: str, **facts) -> None:
        """One line in the server's log. Never a file name, column, value or address."""
        if not self.quiet:
            print(json.dumps({"ceteris": event, **facts}), flush=True)

    # ----- places: one count for uploads arriving, one for work -----
    @contextlib.contextmanager
    def place(self, who: str, held: Counter[str], at_once: int) -> Iterator[None]:
        with self.lock:
            if held.total() >= at_once or held[who] >= AT_ONCE_EACH:
                raise Busy(BUSY)
            held[who] += 1
        try:
            yield
        finally:
            with self.lock:
                held[who] -= 1
                if not held[who]:
                    del held[who]

    # ----- the work, always on the one check thread -----
    def warm(self) -> Future:
        """Load the libraries and work out the made-up examples, so the first visitor doesn't wait for that."""
        return self.pool.submit(self._warm)

    def _warm(self) -> None:
        from ceteris.web import check  # loading this is most of the wait for somebody's own file

        if self.ready:
            return
        for name, e in self.examples.items():
            csv = self.example_files[name]
            self.ready[f"columns {name}"] = check.open_file(csv)
            self.ready[f"run {name}"] = check.answer(json.dumps(e["answers"]).encode(), csv)

    def prepare(self, path: Path) -> None:
        """For the image: the free server would need half a minute for the examples each time it wakes."""
        self._warm()
        path.write_text(json.dumps(self.ready))

    def example_of(self, csv: bytes) -> str:
        """The made-up examples are counted apart, so the counts show how many people brought their own file."""
        return next((k for k, v in self.example_files.items() if csv == v), "")

    async def _do(self, who: str, work: Callable, *args) -> dict:
        with self.place(who, self.inside, AT_ONCE):
            return await asyncio.get_running_loop().run_in_executor(
                self.pool, self._watch, work, *args
            )

    def _watch(self, work: Callable, *args) -> dict:
        """A file that hangs a check would hold up everybody after it, or the whole site, for hours. Python can't
        stop a thread, so after five minutes the server ends itself and the host starts a fresh one. The note it
        leaves in the log names lines of code only."""
        if not self.watched:
            return work(*args)
        faulthandler.dump_traceback_later(STUCK_SECONDS, exit=True)
        try:
            return work(*args)
        finally:
            faulthandler.cancel_dump_traceback_later()

    async def columns(self, who: str, body: bytes) -> dict:
        name = self.example_of(body)
        out = self.ready.get(f"columns {name}") or await self._do(who, _open_file, body)
        up_to = next((n for n in (100, 1000, 10_000) if out["rows"] <= n), 50_000)
        self.log("file_opened", example=bool(name), rows_up_to=up_to, has_dates=bool(out["dates"]))
        return out

    async def run(self, who: str, body: bytes) -> dict:
        head, _, csv = body.partition(b"\n")
        if len(head) > MAX_ANSWERS:
            raise CheckError("Those answers are too long.", "answers")
        name = self.example_of(csv)
        out = self._ready_answer(name, head) or await self._do(who, _answer, head, csv)
        self.log("check", result=out["kind"], how=out["how"], example=bool(name))
        return {**out, "example": bool(name)}

    def _ready_answer(self, name: str, head: bytes) -> dict | None:
        try:
            same = name and _clean(json.loads(head)) == _clean(self.examples[name]["answers"])
        except (ValueError, TypeError, AttributeError, RecursionError):
            return None
        return self.ready.get(f"run {name}") if same else None

    def feedback(self, body: bytes) -> None:
        """What a visitor typed to us, with emails and every long number masked, however it is spaced."""
        from ceteris.redact import mask_numbers, mask_text

        text = re.sub(r"\s+", " ", body.decode("utf-8", errors="replace")).strip()
        if text:
            self.log("feedback", text=mask_numbers(mask_text(text))[:1000])


def _open_file(body: bytes) -> dict:
    from ceteris.web import check

    return check.open_file(body)


def _answer(head: bytes, csv: bytes) -> dict:
    from ceteris.web import check

    return check.answer(head, csv)


async def _throw_away(request: Request, limit: int) -> None:
    """Read a refused upload without keeping it. Hanging up halfway shows in a browser as a broken connection, so
    the visitor would never see the reply (7 of 50 in the load test of 24 December)."""
    with contextlib.suppress(TimeoutError, ClientDisconnect):
        async with asyncio.timeout(READ_SECONDS):
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    return


def add_check_routes(app: FastAPI, checker: Checker, allow: Callable[[Request], str]) -> None:
    """`allow` refuses a request that may not come in (by raising) and returns the visitor's address."""

    async def checked(request: Request, step: str, work: Callable, limit: int) -> Response:
        try:
            who = allow(request)
        except HTTPException as e:
            if e.status_code == 429:
                await _throw_away(request, limit)
            raise
        body = None
        try:
            with checker.place(who, checker.arriving, ARRIVING):
                async with asyncio.timeout(READ_SECONDS):
                    body = await read_capped(request, limit, QUIET_SECONDS)
            return JSONResponse(await work(who, body))
        except Busy as e:
            checker.log("busy", step=step)
            if body is None:
                await _throw_away(request, limit)
            return JSONResponse({"detail": str(e)}, status_code=503, headers={"Retry-After": "15"})
        except ClientDisconnect:  # they closed the page; nobody is left to answer
            return Response(status_code=400)
        except TimeoutError:
            return JSONResponse(
                {"detail": "The upload took too long. Try again on a faster connection."}, 408
            )
        except CheckError as e:
            checker.log("stopped", step=step, why=e.code)
            return JSONResponse({"detail": str(e), "can_drop_rows": e.can_drop_rows}, 400)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 - its text can quote the visitor's data, so only its type is logged
            checker.log("check_failed", step=step, error=type(e).__name__)
            return JSONResponse(
                {"detail": "Something went wrong on our side, and this file set it off. Trying again won't help."}, 500
            )  # fmt: skip

    @app.post("/check/columns")
    async def check_columns(request: Request):
        return await checked(request, "file", checker.columns, MAX_BYTES)

    @app.post("/check/run")
    async def check_run(request: Request):
        return await checked(request, "answer", checker.run, MAX_BYTES + MAX_ANSWERS + 1)

    @app.post("/check/useful")
    async def check_useful(request: Request, yes: bool):
        allow(request)
        checker.log("useful", yes=yes)
        return {"thanks": True}

    @app.post("/check/feedback")
    async def check_feedback(request: Request):
        allow(request)
        try:
            async with asyncio.timeout(READ_SECONDS):
                body = await read_capped(request, MAX_FEEDBACK, QUIET_SECONDS)
        except ClientDisconnect:
            return Response(status_code=400)
        except TimeoutError:
            raise HTTPException(408, "That took too long to arrive. Try again.") from None
        checker.feedback(body)
        return {"thanks": True}
