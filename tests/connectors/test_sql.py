"""U2 / ADR-016: read-only SQL sources. Only SELECT runs; the database itself refuses writes."""

import sqlite3

import pytest

from ceteris.connectors.sql import SqlError, SQLiteSource, check_select_only


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "shop.db"
    con = sqlite3.connect(p)
    con.execute("create table users (id int, got_email int, visited int, recency real)")
    con.executemany(
        "insert into users values (?,?,?,?)", [(i, i % 2, i % 3 == 0, i / 10) for i in range(50)]
    )
    con.commit()
    con.close()
    return p


@pytest.mark.parametrize(
    "sql",
    [
        "delete from users",
        "select 1; drop table users",
        "update users set visited = 1",
        "with x as (select 1) insert into users select * from x",
        "attach database 'other.db' as o",
        "pragma writable_schema = 1",
        "create table t as select * from users",
        "",
    ],
)
def test_anything_but_one_select_is_refused(sql):
    with pytest.raises(SqlError):
        check_select_only(sql)


def test_keywords_inside_strings_and_comments_are_fine():
    q = "select id, 'please delete me' as note from users -- drop later\n"
    assert check_select_only(q + ";").startswith("select id")


def test_sqlite_runs_a_select_and_lists_tables(db):
    src = SQLiteSource(db)
    assert src.tables() == {"users": ["id", "got_email", "visited", "recency"]}
    r = src.run("select got_email, visited, recency from users where id < 20")
    assert list(r.df.columns) == ["got_email", "visited", "recency"] and len(r.df) == 20
    assert r.source == "shop.db (SQLite)"


def test_row_limit(db):
    with pytest.raises(SqlError, match="more than 10 rows"):
        SQLiteSource(db).run("select * from users", max_rows=10)


def test_database_itself_refuses_writes(db):
    con = SQLiteSource(db)._connect()  # bypass the guard on purpose
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        con.execute("delete from users")


def test_bad_query_reports_the_database_message(db):
    with pytest.raises(SqlError, match="no such table"):
        SQLiteSource(db).run("select * from orders")


def test_cli_answers_from_a_read_only_query(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from ceteris import cli
    from ceteris.llm.fake import FakeProvider
    from tests.test_orchestrator import NOTES, q_reply, r_reply, report_reply, roles_reply, table

    p = tmp_path / "crm.db"
    with sqlite3.connect(p) as con:
        table().to_sql("customers", con, index=False)
    notes = tmp_path / "plan.md"
    notes.write_text(NOTES)
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Plain words.")])
    monkeypatch.setattr("ceteris.llm.settings.make_provider", lambda *a, **k: fake)
    out = tmp_path / "r.md"
    q = "select got_email, visit, recency, channel, spend_after from customers"
    args = ["ask", "Did the email increase visits?", "--sqlite", str(p), "--query", q]
    args += ["--rollout", str(notes), "--yes", "--out", str(out), "--trace-dir", str(tmp_path)]
    r = CliRunner().invoke(cli.app, args)
    assert r.exit_code == 0, r.output
    assert "read-only" in r.output and "3,000 rows" in r.output
    assert "a query on crm.db (SQLite)" in out.read_text()
    bad = CliRunner().invoke(cli.app, [*args[:4], "--query", "delete from customers"])
    assert bad.exit_code != 0 and "Only SELECT" in bad.output
    listing = CliRunner().invoke(cli.app, ["tables", "--sqlite", str(p)])
    assert "customers: customer_id, recency" in listing.output


def test_trailing_comment_and_replace_function_work(db):
    r = SQLiteSource(db).run("select id, replace('a-b', '-', '') as k from users -- my note")
    assert len(r.df) == 50 and r.df.k.iloc[0] == "ab"


def test_a_runaway_query_is_stopped(db):
    q = (  # 312 million joined rows, each checked: far longer than 0.2 s
        "select count(*) from users a, users b, users c, users d, users e "
        "where a.id + b.id + c.id + d.id + e.id = -1"
    )
    with pytest.raises(SqlError, match="stopped after"):
        SQLiteSource(db).run(q, max_seconds=0.2)
