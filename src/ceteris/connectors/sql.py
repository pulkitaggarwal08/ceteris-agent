"""Read-only SQL sources (usage spec U2, ADR-016).

The person writes (or approves) one SELECT query; Ceteris runs it in their database and gets a table
back. Rows stay on this machine; the LLM never sees them. Guards, each tested:
- only a single SELECT (or WITH ... SELECT) statement is ever sent;
- SQLite files are opened read-only by the database itself, not just by convention;
- a row limit, enforced by asking for one row more than allowed;
- BigQuery: a dry run first, refusing queries that would scan more than a byte limit.

SQLite is tested. BigQuery is written against the public client API but **not live-verified** (no
credentials in this project); it needs `google-cloud-bigquery`, which is not a dependency.
"""

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

MAX_ROWS = 2_000_000
MAX_SECONDS = 30  # a query running longer is stopped (usually a join that multiplies rows)
MAX_BYTES = 10 * 1024**3  # BigQuery: refuse a query that would scan more than 10 GB

FORBIDDEN = {
    "insert", "update", "delete", "merge", "drop", "create", "alter", "truncate",
    "attach", "detach", "pragma", "grant", "revoke", "copy", "call", "exec", "execute",
    "vacuum", "reindex", "export", "load", "into",
}  # fmt: skip


class SqlError(ValueError):
    """A plain-English reason the query wasn't run."""


def _strip(sql: str) -> str:
    """Remove comments and string literals so keywords inside them aren't counted."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    return re.sub(r'"(?:[^"]|"")*"', '""', sql)


def check_select_only(sql: str) -> str:
    """Return the query without a trailing semicolon, or raise SqlError saying why it's refused."""
    q = sql.strip().rstrip(";").strip()
    bare = _strip(q).strip()
    if not bare:
        raise SqlError("The query is empty.")
    if ";" in bare:
        raise SqlError("Only one statement is allowed; remove the extra ';'.")
    first = bare.split(None, 1)[0].lower()
    if first not in ("select", "with"):
        raise SqlError("Only SELECT queries are run. Ceteris never changes your data.")
    words = set(re.findall(r"[a-z_]+", bare.lower()))
    bad = sorted(words & FORBIDDEN)
    if bad:
        raise SqlError(
            f"The query contains {', '.join(bad)}; only read-only SELECT queries are run."
        )
    return q


@dataclass
class QueryResult:
    df: pd.DataFrame
    sql: str
    source: str  # e.g. "sales.db (SQLite)"


class SQLiteSource:
    def __init__(self, path: Path):
        if not Path(path).is_file():
            raise SqlError(f"No database file at {path}.")
        self.path = Path(path)
        self.name = f"{self.path.name} (SQLite)"

    def _connect(self) -> sqlite3.Connection:
        # mode=ro: the database refuses writes even if a guard were bypassed.
        return sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)

    def tables(self) -> dict[str, list[str]]:
        with self._connect() as con:
            names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
            return {n: [r[1] for r in con.execute(f'pragma table_info("{n}")')] for n in names}

    def run(
        self,
        sql: str,
        max_rows: int = MAX_ROWS,
        max_seconds: float = MAX_SECONDS,
        params: dict | None = None,  # named bound parameters (ADR-032: compiled tables)
    ) -> QueryResult:
        q = check_select_only(sql)
        with self._connect() as con:
            deadline = time.monotonic() + max_seconds
            con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
            try:
                # Newline before ')': a trailing '-- comment' would otherwise swallow it.
                df = pd.read_sql_query(
                    f"select * from ({q}\n) limit {max_rows + 1}", con, params=params or None
                )
            except Exception as e:  # noqa: BLE001 - report the database's own message
                if time.monotonic() > deadline:
                    raise SqlError(
                        f"The query was stopped after {max_seconds:g} s. Aggregate each event "
                        "table in its own subquery before joining, so rows don't multiply."
                    ) from e
                raise SqlError(f"The database rejected the query: {e}") from e
        if len(df) > max_rows:
            raise SqlError(
                f"The query returns more than {max_rows:,} rows. Narrow it (a date range or a "
                "sample) so the analysis stays manageable."
            )
        return QueryResult(df, q, self.name)


class BigQuerySource:
    """NOT LIVE-VERIFIED. Uses Application Default Credentials (a read-only service account)."""

    def __init__(self, project: str, max_bytes: int = MAX_BYTES):
        try:
            from google.cloud import bigquery  # noqa: PLC0415 - optional, not a dependency
        except ImportError as e:
            raise SqlError(
                "BigQuery support needs the google-cloud-bigquery package, which isn't installed. "
                "Export a CSV instead, or install it yourself."
            ) from e
        self._bq = bigquery
        self.client = bigquery.Client(project=project)
        self.max_bytes = max_bytes
        self.name = f"{project} (BigQuery)"

    def run(self, sql: str, max_rows: int = MAX_ROWS) -> QueryResult:
        q = check_select_only(sql)
        dry = self.client.query(q, job_config=self._bq.QueryJobConfig(dry_run=True))
        if dry.total_bytes_processed > self.max_bytes:
            gb = dry.total_bytes_processed / 1024**3
            raise SqlError(f"The query would scan {gb:,.1f} GB, over the limit; narrow it first.")
        cfg = self._bq.QueryJobConfig(maximum_bytes_billed=self.max_bytes)
        df = self.client.query(
            f"select * from ({q}\n) limit {max_rows + 1}", job_config=cfg
        ).to_dataframe()
        if len(df) > max_rows:
            raise SqlError(f"The query returns more than {max_rows:,} rows. Narrow it first.")
        return QueryResult(df, q, self.name)
