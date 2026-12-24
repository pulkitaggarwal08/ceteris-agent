# ruff: noqa: E501  (HTML)
"""The /check page on an installed copy: the website's page, with words that are true on this computer (ADR-059)."""

from __future__ import annotations

import re

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse

from ceteris.web.check_api import SITE

FILES = ("site.css", "site.js", "check.js", "xlsx.js", "favicon.svg", "examples.json", "example-picked.csv",
         "example-everybody.csv")  # fmt: skip
NAV = '<nav id="site-nav" class="site-nav" aria-label="Main"><a href="/">Ask, plan and past results</a></nav>'
PRIVACY = (
    '<p class="small muted">Up to 5 MB and 50,000 rows. Your file stays on this computer. No AI sees it, and nothing '
    "is saved.</p>"
)


def local_page() -> str:
    page = (SITE / "check.html").read_text()
    page = re.sub(r'<nav id="site-nav".*?</nav>', NAV, page, count=1, flags=re.S)
    page = re.sub(r"<!-- web only -->.*?<!-- /web only -->", "", page, flags=re.S)
    page = re.sub(r"<!-- privacy -->.*?<!-- /privacy -->", PRIVACY, page, count=1, flags=re.S)
    page = re.sub(r"<footer.*?</footer>", "", page, count=1, flags=re.S)
    return page.replace('href="index.html"', 'href="/"').replace("<body>", "<body data-local>", 1)


def add_local_page(app: FastAPI) -> None:
    @app.get("/check")
    def check_page():
        return HTMLResponse(local_page(), headers={"Cache-Control": "no-cache"})

    def serve(name: str):
        return lambda: FileResponse(SITE / name, headers={"Cache-Control": "no-cache"})

    for name in FILES:
        app.add_api_route(f"/{name}", serve(name), methods=["GET"], include_in_schema=False)
