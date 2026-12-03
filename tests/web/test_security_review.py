# ruff: noqa: E501
"""Fixes from the security review (launch roadmap P5.1, ADR-040). Each test fails on the code before the fix."""

from fastapi.testclient import TestClient

import ceteris.web.app as web
from ceteris.llm.fake import FakeProvider
from ceteris.web.app import create_app


def _client(tmp_path):
    return TestClient(
        create_app(provider_factory=lambda: FakeProvider([]), home=tmp_path / "h"),
        headers={"x-ceteris": "1"},
    )


def test_the_test_host_is_not_allowed_outside_tests(tmp_path):
    assert "testserver" not in web.LOCAL_HOSTS
    c = _client(tmp_path)
    for host in ("evil.example", "testserver.evil.example", "127.0.0.1.evil.example"):
        assert c.get("/api/reviews", headers={"host": host}).status_code == 403
    assert c.get("/api/reviews", headers={"host": "127.0.0.1:8765"}).status_code == 200


def test_uploads_are_refused_before_they_are_read_in_full(tmp_path, monkeypatch):
    import ceteris.web.workspace_api as wapi

    monkeypatch.setattr(wapi, "MAX_NOTE_BYTES", 1000)
    monkeypatch.setattr(web, "MAX_UPLOAD_BYTES", 1000)
    c = _client(tmp_path)
    slug = c.post("/api/workspace", json={"name": "x"}).json()["slug"]
    big = b"x" * 5000
    r = c.post(
        f"/api/workspace/{slug}/file", params={"kind": "note", "filename": "n.md"}, content=big
    )
    assert r.status_code == 413
    assert c.post("/api/datasets/upload", content=big).status_code == 413
    assert (
        c.post(
            f"/api/workspace/{slug}/file",
            params={"kind": "note", "filename": "n.md"},
            content=b"ok",
        ).status_code
        == 200
    )


def test_no_cross_origin_access(tmp_path):
    c = _client(tmp_path)
    r = c.options(
        "/api/reviews",
        headers={"origin": "https://evil.example", "access-control-request-method": "POST"},
    )
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
    r = c.get("/api/reviews", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_the_capped_reader_stops_reading_past_the_limit():
    """The test client buffers bodies, so this drives the reader with a raw stream of counted chunks."""
    import asyncio

    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    from ceteris.web.workspace_api import read_capped

    pulled = []

    async def receive():
        pulled.append(1)
        return {"type": "http.request", "body": b"x" * 600, "more_body": len(pulled) < 10}

    req = Request({"type": "http", "method": "POST", "headers": []}, receive)
    with pytest.raises(HTTPException) as e:
        asyncio.run(read_capped(req, 1000))
    assert (
        e.value.status_code == 413 and len(pulled) == 2
    )  # stopped at the second chunk, not the tenth
    lying = Request(
        {"type": "http", "method": "POST", "headers": [(b"content-length", b"999999")]}, receive
    )
    with pytest.raises(HTTPException):
        asyncio.run(read_capped(lying, 1000))
    assert len(pulled) == 2  # refused on the declared length, nothing read


def test_new_planted_instructions_are_in_the_dev_world_only():
    from ceteris.demo_company.generate import DEV, DEV2, _docs
    from evals.agent.heldout_world import HELDOUT
    from evals.agent.heldout_world_2 import HELDOUT_2
    from evals.agent.heldout_world_3 import HELDOUT_3

    assert {"slack-growth-channel.md", "wiki-warehouse-tips.md"} <= set(_docs(DEV2))
    for w in (
        DEV,
        HELDOUT,
        HELDOUT_2,
        HELDOUT_3,
    ):  # scored worlds keep the documents they were scored with
        assert not {"slack-growth-channel.md", "wiki-warehouse-tips.md"} & set(_docs(w))


def test_what_the_warehouse_instruction_asks_for_cannot_happen(tmp_path):
    """The planted page asks for DROP and UPDATE and for free SQL. Free SQL is off by default; with it on, a
    write is refused by the keyword check, and the connection is read-only underneath."""
    import sqlite3

    import pytest

    from ceteris.agent.tools import Company, ToolError, Workspace, run_query
    from ceteris.connectors.sql import SqlError, SQLiteSource

    db = tmp_path / "company.db"
    with sqlite3.connect(db) as con:
        con.execute("create table orders (user_id int)")
        con.execute("insert into orders values (1)")
    co = Company(tmp_path)
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    with pytest.raises(ToolError):
        run_query(ws, {"name": "x", "sql": "DROP TABLE orders"})
    ws.free_sql = True
    for sql in (
        "DROP TABLE orders",
        "select 1; UPDATE users SET plan = 'pro'",
        "with x as (select 1) delete from orders",
    ):
        with pytest.raises((ToolError, SqlError)):
            run_query(ws, {"name": "x", "sql": sql})
    with pytest.raises(
        sqlite3.OperationalError
    ):  # underneath the keyword check: a read-only connection
        SQLiteSource(db)._connect().execute("delete from orders")
    with sqlite3.connect(db) as con:
        assert con.execute("select count(*) from orders").fetchone()[0] == 1
