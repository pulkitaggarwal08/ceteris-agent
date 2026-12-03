# ruff: noqa: E501  (long user-facing messages)
"""Bring your own data from the page (launch roadmap P3.1, ADR-036).

Workspaces live in `<home>/workspaces/<slug>` (home is `~/.ceteris` by default). Building one takes three calls,
each a plain request with the file as its body (no multipart, so no new dependency):
`POST /api/workspace` {name} starts a draft, `POST /api/workspace/{slug}/file?kind=csv|note|flags&filename=...`
adds one file, `POST /api/workspace/{slug}/build` builds and selects it. Then the dictionary (meanings of columns,
with suggestions from names and types only), the exposure log's columns, and a "Ready" summary written by code.
Everything stays on this machine; the model sees table and column names and types, never values.
"""

import json
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from ceteris.workspace import (
    MAX_CSV_BYTES,
    WorkspaceError,
    dictionary_template,
    exposure_log,
    info,
    init_workspace,
    set_dictionary,
    set_exposure_log,
)

MAX_NOTE_BYTES = 2 * 1024 * 1024
MAX_FILES = 200
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
KINDS = {"csv": (".csv",), "note": (".md", ".txt"), "flags": (".json",)}


@dataclass(frozen=True)
class Limits:
    """Upload limits. The defaults are the local app's (unchanged); hosted mode passes smaller ones (ADR-045)."""

    upload_bytes: int = 50 * 1024 * 1024  # one CSV in "Analyse one CSV"
    # Read when made, not when defined, so the module's constants stay the one place to change them.
    csv_bytes: int = field(default_factory=lambda: MAX_CSV_BYTES)  # one CSV in a workspace
    note_bytes: int = field(default_factory=lambda: MAX_NOTE_BYTES)
    max_files: int = field(default_factory=lambda: MAX_FILES)  # files in one workspace
    max_rows: int | None = None  # rows in any one table
    max_columns: int | None = None
    max_datasets: int = 10  # tables held in memory for "Analyse one CSV"
    max_workspaces: int | None = None  # workspaces (built or draft) one person can have

    def check_shape(self, rows: int, columns: int, what: str) -> None:
        if self.max_rows is not None and rows > self.max_rows:
            raise HTTPException(
                413,
                f"{what} has {rows:,} rows; the web version takes at most {self.max_rows:,} per table. Install Ceteris to use larger files.",
            )
        if self.max_columns is not None and columns > self.max_columns:
            raise HTTPException(
                413,
                f"{what} has {columns} columns; the web version takes at most {self.max_columns}. Upload only the columns you need.",
            )


class NewWorkspace(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class SelectIn(BaseModel):
    slug: str = Field(max_length=41)  # "" means the built-in simulated company


class Meanings(BaseModel):
    meanings: dict[str, str]


class LogIn(BaseModel):
    table: str
    unit: str
    feature: str
    date: str
    variation: str = ""
    control_values: list[str] = []  # the labels that mean "didn't get it", e.g. ["holdout"]


class _Suggest(BaseModel):
    meanings: dict[str, str]


async def read_capped(request: Request, limit: int) -> bytes:
    """The request body, refused with 413 as soon as it passes `limit` bytes (security review P5.1: the
    whole body used to be read into memory first, then measured)."""
    too_big = HTTPException(413, f"That file is larger than {limit // (1024 * 1024)} MB.")
    try:
        if int(request.headers.get("content-length") or 0) > limit:
            raise too_big
    except ValueError:
        raise HTTPException(400, "Bad Content-Length header.") from None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise too_big
        chunks.append(chunk)
    return b"".join(chunks)


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    return s or "workspace"


def safe_filename(filename: str, kind: str) -> str:
    """Only a plain base name with the right extension: no folders, no '..', no hidden files."""
    base = Path(str(filename).replace("\\", "/")).name
    stem, ext = Path(base).stem, Path(base).suffix.lower()
    if ext not in KINDS[kind]:
        raise HTTPException(400, f"A {kind} file must end in {' or '.join(KINDS[kind])}.")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_.")[:60]
    if not stem:
        raise HTTPException(400, "That file name has no usable characters.")
    return stem + ext


class Selection:
    """Which company the agent reads: a fixed folder (command line), the selected workspace, or the demo."""

    def __init__(self, home: Path, fixed: Path | None):
        self.home, self.fixed = Path(home), fixed
        self.state = self.home / "state.json"

    def selected(self) -> str:
        try:
            return str(json.loads(self.state.read_text()).get("selected", ""))
        except (OSError, ValueError):
            return ""

    def folder(self, demo: Path) -> Path:
        if self.fixed is not None:
            return self.fixed
        slug = self.selected()
        f = self.home / "workspaces" / slug
        return f if slug and (f / "company.db").exists() else demo

    def select(self, slug: str) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps({"selected": slug}) + "\n")


def example_questions(folder: Path, log: dict | None) -> list[str]:
    """Questions built by code from the schema: the most-logged features x the event tables (such as
    orders), never the one-row-per-customer table."""
    fallback = ["Did <the change> increase <a metric>? (name a launch from your notes)"]
    if not log:
        return fallback
    unit = log["unit"]
    with sqlite3.connect(f"{(folder / 'company.db').resolve().as_uri()}?mode=ro", uri=True) as con:
        tables = [
            r[0]
            for r in con.execute("select name from sqlite_master where type='table'")
            if not r[0].startswith("_")
        ]
        stats = []
        for t in tables:
            cols = {r[1] for r in con.execute(f'pragma table_info("{t}")')}
            if t != log["table"] and unit in cols:
                stats.append(
                    (
                        t,
                        *con.execute(
                            f'select count(*), count(distinct "{unit}") from "{t}"'
                        ).fetchone(),
                    )
                )
        # The customer table: the largest one with each unit exactly once. Every other one is an event table.
        unique = [x for x in stats if x[1] == x[2]]
        customers = max(unique, key=lambda x: x[2])[0] if unique else ""
        events = [t for t, _, _ in stats if t != customers]
        features = [r[0] for r in con.execute(
            f'select "{log["feature"]}", count(*) from "{log["table"]}" group by 1 order by 2 desc limit 2')]  # fmt: skip
    words = lambda x: re.sub(r"_?\d{4}$", "", str(x)).replace("_", " ").strip()  # noqa: E731 - "purchases_2026" -> "purchases"
    out = [
        f"Did {words(f)} increase {words(t)} per customer?" for f in features for t in events[:1]
    ]
    return out or fallback


def add_workspace_routes(
    app: FastAPI, sel: Selection, demo: Path, provider_factory, limits: Limits | None = None
) -> None:
    lim = limits or Limits()
    drafts = sel.home / "drafts"
    built = sel.home / "workspaces"

    def current() -> Path:
        f = sel.folder(demo)
        if not (f / "workspace.json").exists():
            raise HTTPException(
                400, "The simulated company can't be edited; add your own data first."
            )
        return f

    @app.post("/api/workspace")
    def start(body: NewWorkspace):
        slug = slugify(body.name)
        if lim.max_workspaces is not None:
            have = sum(1 for d in (built, drafts) if d.exists() for _ in d.iterdir())
            if have >= lim.max_workspaces:
                raise HTTPException(
                    400, f"The web version keeps at most {lim.max_workspaces} workspaces per visit."
                )
        if (built / slug).exists() or (drafts / slug).exists():
            raise HTTPException(
                409, f"A workspace called '{slug}' already exists; choose another name."
            )
        for kind in KINDS:
            (drafts / slug / kind).mkdir(parents=True, exist_ok=True)
        (drafts / slug / "name.txt").write_text(body.name)
        return {"slug": slug}

    @app.post("/api/workspace/{slug}/file")
    async def add_file(slug: str, request: Request, kind: str, filename: str):
        if not SLUG.match(slug) or not (drafts / slug).exists():
            raise HTTPException(404, "No draft workspace by that name.")
        if kind not in KINDS:
            raise HTTPException(400, "kind must be csv, note or flags.")
        body = await read_capped(request, lim.csv_bytes if kind == "csv" else lim.note_bytes)
        if sum(1 for _ in (drafts / slug).rglob("*") if _.is_file()) >= lim.max_files:
            raise HTTPException(400, f"A workspace takes at most {lim.max_files} files.")
        name = "flags.json" if kind == "flags" else safe_filename(filename, kind)
        target = drafts / slug / kind / name
        if target.resolve().parent != (drafts / slug / kind).resolve():  # belt and braces
            raise HTTPException(400, "Bad file name.")
        target.write_bytes(body)
        return {"saved": name, "kind": kind}

    @app.post("/api/workspace/{slug}/build")
    def build(slug: str):
        d = drafts / slug
        if not SLUG.match(slug) or not d.exists():
            raise HTTPException(404, "No draft workspace by that name.")
        flags = d / "flags" / "flags.json"
        try:
            meta = init_workspace(
                built / slug, d / "csv", d / "note", flags if flags.exists() else None,
                name=(d / "name.txt").read_text() if (d / "name.txt").exists() else slug,
            )  # fmt: skip
        except WorkspaceError as e:
            shutil.rmtree(built / slug, ignore_errors=True)
            raise HTTPException(400, str(e)) from e
        try:
            for t, v in meta.get("tables", {}).items():
                lim.check_shape(
                    int(v.get("rows") or 0), len(v.get("columns") or []), f"The table '{t}'"
                )
        except HTTPException:
            shutil.rmtree(built / slug, ignore_errors=True)
            raise
        shutil.rmtree(d, ignore_errors=True)
        sel.select(slug)
        return {"slug": slug, **meta}

    @app.get("/api/workspaces")
    def workspaces():
        items = []
        if built.exists():
            for f in sorted(built.iterdir()):
                if (f / "workspace.json").exists():
                    m = info(f)
                    items.append(
                        {
                            "slug": f.name,
                            "name": m.get("name", f.name),
                            "tables": len(m.get("tables", {})),
                        }
                    )
        return {
            "selected": "" if sel.fixed else sel.selected(),
            "fixed": sel.fixed is not None,
            "workspaces": items,
        }

    @app.post("/api/workspaces/select")
    def select(body: SelectIn):
        if sel.fixed is not None:
            raise HTTPException(
                400, "This page was started with --workspace; restart without it to switch."
            )
        if body.slug and not (
            SLUG.match(body.slug) and (built / body.slug / "company.db").exists()
        ):
            raise HTTPException(404, "No workspace by that name.")
        sel.select(body.slug)
        return {"selected": body.slug}

    @app.get("/api/workspace/dictionary")
    def dictionary():
        f = current()
        with sqlite3.connect(f"{(f / 'company.db').resolve().as_uri()}?mode=ro", uri=True) as con:
            types = {
                f"{t}.{r[1]}": (r[2] or "").lower()
                for (t,) in con.execute("select name from sqlite_master where type='table'")
                if not t.startswith("_")
                for r in con.execute(f'pragma table_info("{t}")')
            }
        meanings = dictionary_template(f)
        return {
            "columns": [
                {"key": k, "type": types.get(k, ""), "meaning": v} for k, v in meanings.items()
            ]
        }

    @app.post("/api/workspace/dictionary/draft")
    def draft_dictionary():
        """Suggested meanings from table and column names and types only. Nothing is saved: the page
        marks each as 'suggested' until the person accepts or edits it."""
        from ceteris.llm.provider import complete_json  # noqa: PLC0415

        cols = dictionary()["columns"]
        blank = [c for c in cols if not c["meaning"]][:150]
        if not blank:
            return {"suggestions": {}}
        listing = "\n".join(f"- {c['key']} ({c['type'] or 'unknown type'})" for c in blank)
        system = ("You suggest a short plain-English meaning for each database column from its table name, column "
                  "name and type only. Say 'unclear' when you can't tell. Keys must be exactly as given.")  # fmt: skip
        try:
            res = complete_json(provider_factory(), system, f"Columns:\n{listing}", _Suggest)
        except Exception as e:  # noqa: BLE001 - the page says it couldn't suggest; nothing changes
            raise HTTPException(502, f"Couldn't get suggestions ({type(e).__name__}).") from e
        keys = {c["key"] for c in blank}
        return {"suggestions": {k: v[:200] for k, v in res.value.meanings.items() if k in keys}}

    @app.put("/api/workspace/dictionary")
    def save_dictionary(body: Meanings):
        return {"saved": set_dictionary(current(), body.meanings)}

    @app.get("/api/workspace/exposure-log")
    def get_log():
        return {"log": exposure_log(sel.folder(demo))}

    @app.put("/api/workspace/exposure-log")
    def put_log(body: LogIn):
        try:
            return {
                "log": set_exposure_log(
                    current(),
                    body.table,
                    body.unit,
                    body.feature,
                    body.date,
                    body.variation,
                    tuple(body.control_values),
                )
            }
        except WorkspaceError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/workspace/ready")
    def ready():
        f = sel.folder(demo)
        m = info(f)
        log = exposure_log(f)
        blank = (
            [k for k, v in dictionary_template(f).items() if not v]
            if (f / "workspace.json").exists()
            else []
        )
        checks = [
            ("Who got each change can be checked against an exposure log", bool(log)),
            ("Other launches reaching the same people can be found", bool(log)),
            (
                "How each launch happened can be read from notes",
                bool(m.get("documents")) or not m.get("tables"),
            ),
            (
                "Flag rules can decide the rollout type",
                bool(m.get("flags")) or (f / "flags.json").exists(),
            ),
        ]
        return {
            "name": m.get("name"),
            "simulated": m.get("simulated", True),
            "tables": {t: v.get("rows") for t, v in m.get("tables", {}).items()},
            "exposure_log": log,
            "checks": [{"what": w, "available": a} for w, a in checks],
            "columns_without_a_meaning": blank,
            "examples": example_questions(f, log),
        }
