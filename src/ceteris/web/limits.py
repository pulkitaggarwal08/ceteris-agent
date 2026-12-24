# ruff: noqa: E501  (long user-facing messages)
"""Upload limits and errors with nothing heavy imported, so the server can start before pandas is loaded."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from fastapi import HTTPException, Request


def _csv_bytes() -> int:
    from ceteris import workspace

    return workspace.MAX_CSV_BYTES


def _note_bytes() -> int:
    from ceteris.web import workspace_api

    return workspace_api.MAX_NOTE_BYTES


def _max_files() -> int:
    from ceteris.web import workspace_api

    return workspace_api.MAX_FILES


@dataclass(frozen=True)
class Limits:
    """Upload limits. The defaults are the local app's (unchanged); hosted mode passes smaller ones (ADR-045)."""

    upload_bytes: int = 50 * 1024 * 1024  # one CSV in "Analyse one CSV"
    # Read when made, not when defined: those modules load pandas, and hosted mode sets its own limits instead.
    csv_bytes: int = field(default_factory=_csv_bytes)  # one CSV in a workspace
    note_bytes: int = field(default_factory=_note_bytes)
    max_files: int = field(default_factory=_max_files)  # files in one workspace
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


HUGE = 1e12  # bigger amounts are a mistake in the file, and they overflow the statistics


class TrialLimitReached(RuntimeError):
    """Raised instead of calling the AI when a cap is reached. The message is shown to the visitor."""


class CheckError(ValueError):
    """A plain-words problem the visitor can fix. `code` is what the server may count; never the message."""

    def __init__(self, message: str, code: str = "file", can_drop_rows: bool = False):
        super().__init__(message)
        self.code, self.can_drop_rows = code, can_drop_rows


async def read_capped(request: Request, limit: int, quiet: float | None = None) -> bytes:
    """The request body, refused with 413 as soon as it passes `limit` bytes (security review P5.1: the
    whole body used to be read into memory first, then measured). `quiet` seconds without a byte: TimeoutError."""
    size_name = f"{limit // (1024 * 1024)} MB" if limit >= 1024 * 1024 else f"{limit:,} bytes"
    too_big = HTTPException(413, f"That is larger than {size_name}.")
    try:
        if int(request.headers.get("content-length") or 0) > limit:
            raise too_big
    except ValueError:
        raise HTTPException(400, "Bad Content-Length header.") from None
    chunks, size = [], 0
    stream = aiter(request.stream())
    while True:
        try:
            async with asyncio.timeout(quiet):
                chunk = await anext(stream)
        except StopAsyncIteration:
            break
        size += len(chunk)
        if size > limit:
            raise too_big
        chunks.append(chunk)
    return b"".join(chunks)
