"""Workspaces (ADR-031): your own data for agent mode.

A workspace is a folder the agent can read: `company.db` (SQLite, built from your CSV exports),
`docs/` (launch notes, tickets, anything in Markdown or text), an optional `flags.json` (GrowthBook
export) and `workspace.json` (what it was built from). It has the same layout as the simulated
company, so every agent tool works on it unchanged. Nothing leaves this machine except what the
agent sends to the model: table and column names, your column descriptions, the documents it reads
and category labels shared by many rows. Never data rows.
"""

import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

MAX_CSV_BYTES = 500 * 1024 * 1024


class WorkspaceError(ValueError):
    """A plain-English reason the workspace couldn't be built."""


def _name(stem: str) -> str:
    n = re.sub(r"[^a-z0-9_]+", "_", stem.lower()).strip("_")
    if not n or n[0].isdigit():
        n = f"t_{n}"
    return n


def init_workspace(
    out: Path,
    csv_dir: Path,
    docs_dir: Path | None = None,
    flags: Path | None = None,
    dictionary: Path | None = None,
    name: str = "",
) -> dict:
    """Build a workspace from a folder of CSV files. Returns a summary. Refuses to overwrite."""
    out, csv_dir = Path(out), Path(csv_dir)
    if (out / "company.db").exists():
        raise WorkspaceError(f"{out} already holds a workspace. Choose a new folder.")
    csvs = sorted(csv_dir.glob("*.csv"))
    if not csvs:
        raise WorkspaceError(f"No .csv files in {csv_dir}.")
    meanings: dict[str, str] = {}
    if dictionary is not None:
        try:
            meanings = {str(k): str(v) for k, v in json.loads(Path(dictionary).read_text()).items()}
        except (ValueError, AttributeError) as e:
            raise WorkspaceError(
                'The data dictionary must be JSON like {"table.column": "meaning"}.'
            ) from e
    out.mkdir(parents=True, exist_ok=True)
    (out / "docs").mkdir(exist_ok=True)
    tables: dict[str, dict] = {}
    rows = []
    db = out / "company.db"
    try:
        with sqlite3.connect(db) as con:
            for f in csvs:
                if f.stat().st_size > MAX_CSV_BYTES:
                    raise WorkspaceError(f"{f.name} is larger than 500 MB.")
                t = _name(f.stem)
                if t in tables:
                    raise WorkspaceError(f"Two files map to the table name '{t}'.")
                try:
                    df = pd.read_csv(f)
                except Exception as e:  # noqa: BLE001 - report any parse failure plainly
                    raise WorkspaceError(f"Couldn't read {f.name} as CSV ({e}).") from e
                if df.empty or df.shape[1] == 0:
                    raise WorkspaceError(f"{f.name} has no rows or no columns.")
                df.columns = [_name(str(c)) for c in df.columns]
                if len(set(df.columns)) != len(df.columns):
                    raise WorkspaceError(f"{f.name} has two columns with the same name.")
                df.to_sql(t, con, index=False)
                for c in df.columns:
                    if c == "id" or c.endswith("_id"):  # joins on ids, as a warehouse would index
                        con.execute(f'create index "ix_{t}_{c}" on "{t}" ("{c}")')
                    rows.append((t, c, meanings.get(f"{t}.{c}", "")))
                tables[t] = {"rows": len(df), "columns": list(df.columns), "file": f.name}
            pd.DataFrame(rows, columns=["table_name", "column_name", "description"]).to_sql(
                "_columns", con, index=False
            )
    except WorkspaceError:
        db.unlink(missing_ok=True)
        raise
    n_docs = 0
    if docs_dir is not None:
        for f in sorted(Path(docs_dir).iterdir()):
            if f.suffix.lower() in (".md", ".txt") and f.is_file():
                shutil.copyfile(f, out / "docs" / f"{_name(f.stem).replace('_', '-')}.md")
                n_docs += 1
    if flags is not None:
        try:
            json.loads(Path(flags).read_text())
        except ValueError as e:
            raise WorkspaceError("The flag export isn't valid JSON.") from e
        shutil.copyfile(flags, out / "flags.json")
    undescribed = [f"{t}.{c}" for t, c, d in rows if not d]
    meta = {
        "name": name or out.name,
        "simulated": False,
        "created": datetime.now().isoformat(timespec="seconds"),
        "tables": tables,
        "documents": n_docs,
        "flags": flags is not None,
        "columns_without_a_description": len(undescribed),
    }
    (out / "workspace.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def dictionary_template(workspace: Path) -> dict[str, str]:
    """{"table.column": current description} for every column, to fill in and pass back."""
    with sqlite3.connect(Path(workspace) / "company.db") as con:
        return {
            f"{t}.{c}": d or ""
            for t, c, d in con.execute("select table_name, column_name, description from _columns")
        }


def set_dictionary(workspace: Path, meanings: dict[str, str]) -> int:
    """Store column meanings in the workspace. Returns how many were set."""
    n = 0
    with sqlite3.connect(Path(workspace) / "company.db") as con:
        for key, d in meanings.items():
            t, _, c = str(key).partition(".")
            cur = con.execute(
                "update _columns set description = ? where table_name = ? and column_name = ?",
                (str(d)[:300], t, c),
            )
            n += cur.rowcount
    return n


def info(workspace: Path) -> dict:
    f = Path(workspace) / "workspace.json"
    if f.exists():
        return json.loads(f.read_text())
    return {"name": "Simulated company", "simulated": True}


def export_example(company_folder: Path, out: Path) -> dict:
    """Write a company folder's tables as CSVs plus its documents and flags, so people can see the
    input format and build a workspace from it (`ceteris init`)."""
    company_folder, out = Path(company_folder), Path(out)
    (out / "csv").mkdir(parents=True, exist_ok=True)
    (out / "notes").mkdir(exist_ok=True)
    counts, meanings = {}, {}
    with sqlite3.connect(company_folder / "company.db") as con:
        names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        for t in names:
            if t.startswith("_"):
                continue
            df = pd.read_sql_query(f'select * from "{t}"', con)
            df.to_csv(out / "csv" / f"{t}.csv", index=False)
            counts[t] = len(df)
        if "_columns" in names:
            for t, c, d in con.execute("select table_name, column_name, description from _columns"):
                meanings[f"{t}.{c}"] = d
    (out / "dictionary.json").write_text(json.dumps(meanings, indent=2) + "\n")
    from ceteris.agent.tools import Company  # tickets, Slack and dashboards as one note each

    for doc_id, text in Company(company_folder).docs.items():
        (out / "notes" / f"{doc_id}.md").write_text(text)
    if (company_folder / "flags.json").exists():
        shutil.copyfile(company_folder / "flags.json", out / "flags.json")
    return counts


DEFAULT_LOG = {
    "unit": "user_id",
    "feature": "feature_key",
    "variation": "variation",
    "date": "first_seen",
}


def exposure_log(folder: Path) -> dict | None:
    """Which table logs who saw which feature, and its columns (launch roadmap P3.3).

    From `workspace.json` ("exposure_log") when the person said so; otherwise the first table with
    the default column names. Returns {table, unit, feature, variation, date} (variation may be ""),
    or None."""
    folder = Path(folder)
    meta = folder / "workspace.json"
    if meta.exists():
        given = json.loads(meta.read_text()).get("exposure_log")
        if given:
            return given
    db = folder / "company.db"
    if not db.exists():
        return None
    with sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True) as con:
        for (t,) in con.execute("select name from sqlite_master where type='table'"):
            cols = {r[1] for r in con.execute(f'pragma table_info("{t}")')}
            if {DEFAULT_LOG["unit"], DEFAULT_LOG["feature"], DEFAULT_LOG["date"]} <= cols:
                arm = DEFAULT_LOG["variation"] if DEFAULT_LOG["variation"] in cols else ""
                return {"table": t, **DEFAULT_LOG, "variation": arm}
    return None


def set_exposure_log(
    workspace: Path,
    table: str,
    unit: str,
    feature: str,
    date: str,
    variation: str = "",
    control_values: tuple[str, ...] = (),
) -> dict:
    """Say which table is the exposure log and which columns hold the unit, the feature, the arm and
    the first-seen date, without renaming anything. Stored in workspace.json."""
    workspace = Path(workspace)
    with sqlite3.connect(workspace / "company.db") as con:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        if table not in tables or table.startswith("_"):
            raise WorkspaceError(f"There is no table '{table}'.")
        cols = {r[1] for r in con.execute(f'pragma table_info("{table}")')}
    for role, c in (("unit", unit), ("feature", feature), ("date", date), ("variation", variation)):
        if c and c not in cols:
            raise WorkspaceError(f"'{table}' has no column '{c}' (for the {role}).")
        if role != "variation" and not c:
            raise WorkspaceError(f"Say which column holds the {role}.")
    log = {
        "table": table,
        "unit": unit,
        "feature": feature,
        "variation": variation,
        "date": date,
        "control_values": [str(v) for v in control_values],
    }  # e.g. ["holdout"]; empty: control, off, false, 0
    meta_file = workspace / "workspace.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    meta["exposure_log"] = log
    meta_file.write_text(json.dumps(meta, indent=2) + "\n")
    return log
