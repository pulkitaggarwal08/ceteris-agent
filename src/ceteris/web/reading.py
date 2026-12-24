# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Reads a table the way people really export it (ADR-059), and says what it changed.

Comma, semicolon or tab; Excel's Unicode text; a title line above the header; `$1,200` and `12%`; an empty or "Total"
last row. Nothing is changed silently: every change is a sentence in `notes`, shown under the answer.
"""

from __future__ import annotations

import csv
import io
import re
import warnings
from dataclasses import dataclass, field

import pandas as pd

from ceteris.web.limits import CheckError


@dataclass(frozen=True)
class Shape:
    bytes: int
    rows: int
    columns: int


@dataclass
class Table:
    df: pd.DataFrame
    notes: list[str] = field(default_factory=list)


EMPTY = ["", "NaN", "nan", "NULL", "null", "#N/A", "N/A", "n/a", "#DIV/0!", "#VALUE!"]
SOFT_EMPTY = {"na", "none", "nil", "-", "–", "—", "unknown"}  # empty only in a column of numbers
NUMBER = re.compile(
    r"^\(?[-+−]?\s?(?:[$€£₹¥]|Rs\.?|USD|EUR|GBP|INR)?\s?[-+−]?(?:\d{1,3}(?:,\d{2,3})+|\d+)?(?:\.\d+)?\s?(?:%|[$€£₹¥]|USD|EUR|GBP|INR)?\)?$"
)
DECIMAL_COMMA = re.compile(r"^[-+−]?(?:\d{1,3}(?:[. ]\d{3})+|\d+)(?:,\d+)?\s?(?:%|€)?$")
TOTAL = re.compile(r"^\s*(?:grand\s+)?(?:totals?|sum|average|avg\.?|mean)\s*:?\s*$", re.I)
PERSON = re.compile(
    r"(?:^|[ _.-])(?:id|uuid|guid|email|user|customer|cust|client|account|acct|visitor|member|subscriber|person|shopper|device|company|contact)"
    r"(?:[ _.-]?(?:id|uuid|no|number|email|key))?$", re.I)  # fmt: skip


UNEVEN = (
    "Some rows have more values than there are column names. A comma inside a value, such as 1,200, does that. "
    "Export the file again from your spreadsheet, which adds the quotes it needs."
)


def _text(body: bytes) -> str:
    if not body.removeprefix(b"\xef\xbb\xbf").strip():
        raise CheckError("That file is empty.", "empty_file")
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):  # Excel's "Unicode text"
        try:
            return body.decode("utf-16")
        except UnicodeDecodeError:
            raise CheckError("Couldn't read the text in that file. Save it as CSV UTF-8 and try again.", "encoding") from None  # fmt: skip
    if body[:2] == b"PK" or body[:4] == b"\xd0\xcf\x11\xe0" or b"\x00" in body[:4096]:
        raise CheckError(
            "That isn't a CSV file. In Excel or Google Sheets, choose Download or Save as CSV.",
            "not_csv",
        )
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


def _layout(text: str, limits: Shape) -> tuple[str, int]:
    """The separator, and how many title lines come before the column names."""
    lines = [x for x in text[:200_000].splitlines()[:30]]
    longest = max((x for x in lines[:12]), key=len, default="")
    for sep in ",;\t":  # counted before parsing: a small file can hold millions of empty columns
        if longest.count(sep) >= limits.columns * 5:
            raise CheckError(
                f"The file has too many columns. Keep at most {limits.columns}.", "too_many_columns"
            )

    def widths(sep: str) -> list[int]:
        try:
            return [len(r) for r in csv.reader(lines, delimiter=sep)]
        except csv.Error:
            return []

    best, sep = 0, ","
    for s in ",;\t":
        w = [n for n in widths(s) if n > 1]
        usual = max(set(w), key=w.count) if w else 0
        score = usual * w.count(usual) if usual else 0
        if score > best:
            best, sep = score, s
    rows = list(csv.reader(lines, delimiter=sep)) if best else []
    w = [len(r) for r in rows if len(r) > 1]
    if not w:
        return sep, 0
    usual = max(set(w), key=w.count)
    for i, r in enumerate(rows[:10]):
        filled = sum(bool(c.strip()) for c in r)
        if filled >= 2 and filled > usual / 2:
            return sep, i
    return sep, 0


def _to_number(s: pd.Series, decimal_comma: bool) -> pd.Series | None:
    """`$1,200`, `12%`, `(300)` or `1.200,50` as numbers, when every value in the column reads that way."""
    v = s.dropna().astype(str).str.strip()
    v = v[~v.str.lower().isin(SOFT_EMPTY)]
    if v.empty or not v.str.contains(r"\d").all():
        return None
    if decimal_comma and v.str.match(DECIMAL_COMMA).all():
        clean = v.str.replace(r"[.\s%€]", "", regex=True).str.replace(",", ".")
    elif v.str.match(NUMBER).all():
        clean = v.str.replace("Rs.", "", regex=False).str.replace(r"[^\d.()\-−]", "", regex=True)
        clean = clean.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    else:
        return None
    out = pd.to_numeric(clean.str.replace("−", "-"), errors="coerce")
    return None if out.isna().any() else out.reindex(s.index)


def read_table(body: bytes, limits: Shape) -> Table:
    text = _text(body)
    sep, skip = _layout(text, limits)
    first = text.split("\n", skip + 2)[skip + 1 : skip + 2]
    trailing = bool(first) and first[0].rstrip("\r ").endswith(
        sep
    )  # "1,2," under "a,b" is harmless
    try:
        with warnings.catch_warnings():
            if not trailing:  # otherwise pandas would drop the extra values with only a warning
                warnings.simplefilter("error", pd.errors.ParserWarning)
            df = pd.read_csv(io.StringIO(text), sep=sep, skiprows=skip, nrows=limits.rows + 2,
                             keep_default_na=False, na_values=EMPTY, skipinitialspace=True, index_col=False,
                             low_memory=False)  # fmt: skip
    except pd.errors.ParserWarning as e:
        raise CheckError(UNEVEN, "uneven_rows") from e
    except Exception as e:  # noqa: BLE001 - any parse failure is the same to a visitor
        if "Expected" in str(e) and "fields" in str(e):
            raise CheckError(UNEVEN, "uneven_rows") from e
        raise CheckError(
            "Couldn't read that file as a table. It should be a CSV with column names in the first row.",
            "unreadable",
        ) from e
    del text
    notes = (
        [f"Skipped {skip} line{'s' if skip > 1 else ''} above the column names."] if skip else []
    )
    df.columns = [str(c).strip() for c in df.columns]
    blank = [c for c in df.columns if (c.startswith("Unnamed:") or not c) and df[c].isna().all()]
    df = df.drop(columns=blank).dropna(how="all")
    if df.shape[1] < 2 or len(df) < 1:
        raise CheckError(
            "The file needs column names in the first row, at least 2 columns, and rows below them.",
            "too_small",
        )
    if df.shape[1] > limits.columns:
        raise CheckError(
            f"The file has {df.shape[1]} columns. Keep at most {limits.columns}.",
            "too_many_columns",
        )
    if len(set(df.columns)) != df.shape[1] or any(
        re.fullmatch(r"(.+)\.\d+", c) and c.rsplit(".", 1)[0] in df.columns for c in df.columns
    ):
        raise CheckError("Two columns have the same name. Rename one and try again.", "same_name")
    last = df.iloc[-1]
    if len(df) > 1 and any(isinstance(x, str) and TOTAL.match(x) for x in last):
        df = df.iloc[:-1]
        notes.append("Left out the last row, which is a total.")
    if len(df) > limits.rows:
        raise CheckError(
            f"The file has more than {limits.rows:,} rows. Use a random sample of that many, not the first ones.",
            "too_many_rows",
        )
    df = df.reset_index(drop=True)
    for c in df.columns:
        if pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c]):
            continue
        num = _to_number(df[c], decimal_comma=sep == ";")
        if num is not None:
            signs = df[c].dropna().astype(str).str.contains(r"[^\d.\s\-]").any()
            df[c] = num
            if signs:
                notes.append(f"Read '{c}' as numbers, without signs such as $ , or %.")
        elif df[c].dtype != bool:
            low = df[c].dropna().astype(str).str.strip()
            if set(low.str.lower()) <= {"true", "false"} and not df[c].isna().any() and len(low):
                df[c] = low.str.lower() == "true"
            else:
                df[c] = df[c].where(df[c].isna(), df[c].astype(str).str.strip())
    return Table(df, notes)


def _is_person(df: pd.DataFrame, c: str) -> bool:
    """A customer ID by its name and its values: many different ones, and never fractions."""
    if not PERSON.search(c) or re.search(r"(?:^|[ _])per[ _]", c, re.I):
        return False
    if pd.api.types.is_float_dtype(df[c]) and (df[c].dropna() % 1 != 0).any():
        return False
    return df[c].nunique() >= max(20, len(df) // 200)


def refuse_repeated_people(df: pd.DataFrame) -> None:
    """One row per customer is what the ranges rest on. A customer in several rows makes them falsely narrow."""
    ids = [c for c in df.columns if _is_person(df, c)]
    repeats = {c: int(df[c].nunique()) for c in ids if df[c].dropna().duplicated().any()}
    if not repeats or len(repeats) < len(ids):  # something identifies each row: fine
        return
    c, n = max(repeats.items(), key=lambda x: x[1])
    raise CheckError(
        f"'{c}' has {n:,} different values in {len(df):,} rows, so some customers appear more than once. That would make "
        "the answer look surer than it is. Make it one row per customer, for example with a pivot table that adds up "
        f"each customer's orders. If the rows really are different customers, remove '{c}' from the file.",
        "repeated_customers",
    )
