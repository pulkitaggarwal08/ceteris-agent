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
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import islice

import numpy as np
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
    percent: set[str] = field(default_factory=set)  # columns written with a % sign


EMPTY = ["", "NaN", "nan", "NULL", "null", "#N/A", "N/A", "n/a", "#DIV/0!", "#VALUE!"]
SOFT_EMPTY = {"na", "none", "nil", "-", "–", "—", "unknown"}  # empty only in a column of numbers
NUMBER = re.compile(
    r"^\(?[-+−]?\s?(?:[$€£₹¥]|Rs\.?|USD|EUR|GBP|INR)?\s?[-+−]?(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)?(?:\.\d+)?\s?(?:%|[$€£₹¥]|USD|EUR|GBP|INR)?\)?$"
)
DECIMAL_COMMA = re.compile(r"^[-+−]?(?:\d{1,3}(?:[. ]\d{3})+|\d+)(?:,\d+)?\s?(?:%|€)?$")
THOUSANDS = re.compile(r"^[-+−]?[1-9]\d{0,2}(?:([.,])\d{3})(?:\1\d{3})*$")  # 1.030 or 1,030
WHOLE = re.compile(r"^[-+−]?\d{1,3}$")
FULL_DATE = re.compile(
    r"^\s*(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2}\.? [A-Za-z]{3,9}\.? \d{4})"
    r"(?:[T ]\d.*)?\s*$"
)
TOTAL = re.compile(r"(?:grand\s+)?(?:totals?|sum|average|avg\.?|mean)(?:\s*:)?", re.I)
PERSON = re.compile(
    r"(?:^|[ _.-])(?:id|uuid|guid|email|user|customer|cust|client|account|acct|visitor|member|subscriber|person|shopper|device|company|contact)"
    r"(?:[ _.-]?(?:id|uuid|no|number|email|key))?$", re.I)  # fmt: skip
CUSTOMER = re.compile(  # one of these in several rows is one person counted several times, whatever else is unique
    r"(?:^|[ _.-])(?:email|user|customer|cust|client|visitor|member|subscriber|person|shopper|buyer|patient|contact)"
    r"(?:[ _.-]?(?:id|uuid|no|number|email|key))?$", re.I)  # fmt: skip


WIDE = "The file has too many columns. Keep the ones you need, at most 60, and delete empty ones."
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


WIDEST = 2_000  # separators in one line. Wider than any export, and still cheap to look at
LONG = 60  # characters: a number, a date or the word "total" is never longer, and patterns are slow on long text
LINE = re.compile(r"\r\n|\r|\n")  # the line ends pandas knows; str.splitlines() has several more


def _records(text: str, sep: str) -> Iterator[tuple[int, list[str]]]:
    """Each record with the place in the text where it starts, split exactly as pandas will split it."""
    at = 0

    def lines() -> Iterator[str]:
        nonlocal at
        for line in io.StringIO(text, newline=""):
            at += len(line)
            yield line

    rows = csv.reader(lines(), delimiter=sep, skipinitialspace=True)
    while True:
        start = at
        try:
            row = next(rows, None)
        except csv.Error:  # a cell over 131,072 characters, usually a quote that is never closed
            return
        if row is None:
            return
        yield start, row


def _layout(text: str) -> tuple[str, int, int]:
    """The separator, where the column names start in the text, and how many title lines come before them."""
    for sep in ",;\t":  # counted before parsing: a small file can hold millions of empty columns
        if text.count(sep) > WIDEST and any(line.count(sep) > WIDEST for line in LINE.split(text)):
            raise CheckError(WIDE, "too_many_columns")
    found = {s: list(islice(_records(text, s), 30)) for s in ",;\t"}

    def usual(sep: str) -> tuple[int, int]:
        w = [len(r) for _, r in found[sep] if len(r) > 1]
        most = max(set(w), key=w.count) if w else 0
        return most * w.count(most) if w else 0, most

    sep = max(",;\t", key=lambda s: usual(s)[0])
    score, width = usual(sep)
    if score:
        for i, (start, r) in enumerate(found[sep][:10]):
            filled = sum(bool(c.strip()) for c in r)
            if filled >= 2 and filled > width / 2:
                return sep, start, i
    return sep, 0, 0


def _is_date(cell: str) -> bool:
    return len(cell) <= LONG and bool(FULL_DATE.match(cell))


def _turn(text: str, sep: str, head: list[str]) -> str | None:
    """A table with the dates across the top, as dashboards export it, turned so each date is a row."""
    at = [i for i, c in enumerate(head) if _is_date(c)]
    if len(at) < 10 or len(at) < len(head) / 2:
        return None
    rows = (r for _, r in islice(_records(text, sep), 1, None) if any(c.strip() for c in r))
    body = list(islice(rows, 51))
    if len(body) > 50:
        raise CheckError(
            "This file has the dates across the top and too many lines below. Keep the lines you need, at most 50.",
            "too_many_columns",
        )
    names = [" ".join(r[i].strip() for i in range(len(head)) if i not in at and i < len(r)).strip() or f"line {n}"
             for n, r in enumerate(body, 1)]  # fmt: skip
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["date", *names])
    w.writerows([head[i].strip(), *(r[i] if i < len(r) else "" for r in body)] for i in at)
    return out.getvalue()


def _needs_names(head: list[str]) -> bool:
    """True when the first row is data: mostly numbers and dates."""
    values = [c for c in head if re.fullmatch(r"\s*[-+]?[\d.,]+%?\s*", c[:LONG]) or _is_date(c)]
    return len(values) >= max(1, len(head) / 2)


def _thousands(v: pd.Series, mark: str, foreign: bool) -> bool | None:
    """Is the mark in 1.030 (or 1,030) a thousands mark? None when the column alone can't say."""
    marked = v[v.str.contains(mark, regex=False)]
    if marked.empty or not marked.str.match(THOUSANDS).all():
        return False
    whole = v[~v.str.contains(mark, regex=False)]
    if not whole.str.match(WHOLE).all():  # 12345 next to 1.030: nobody writes thousands both ways
        return False
    # 947 next to 1.030: decimals would have been written 947.000
    if len(whole) and pd.to_numeric(whole.str.replace("−", "-")).abs().max() >= 100:
        return True
    return True if foreign else None


def _to_number(s: pd.Series, decimal_comma: bool) -> pd.Series | None:
    """`$1,200`, `12%`, `(300)` or `1.200,50` as numbers, when every value in the column reads that way."""
    v = s.dropna().astype(str).str.strip()
    v = v[~v.str.lower().isin(SOFT_EMPTY)]
    if v.empty or v.str.len().max() > LONG or not v.str.contains(r"\d").all():
        return None
    comma = v.str.match(DECIMAL_COMMA).all() and v.str.contains(",").any()
    if comma and not decimal_comma:  # 234,56 can only be a decimal comma; 1,234 usually isn't
        decimal_comma = not v.str.match(NUMBER).all()
    if decimal_comma and comma and _thousands(v, ",", foreign=False):  # 947 next to 1,030
        decimal_comma = False
    if decimal_comma and v.str.match(DECIMAL_COMMA).all():
        clean = v.str.replace(r"[.\s%€]", "", regex=True).str.replace(",", ".")
    elif v.str.match(NUMBER).all():
        clean = v.str.replace("Rs.", "", regex=False).str.replace(r"[^\d.()\-−]", "", regex=True)
        clean = clean.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    else:
        return None
    out = pd.to_numeric(clean.str.replace("−", "-"), errors="coerce")
    return None if out.isna().any() else out.reindex(s.index)


def _says_total(cell) -> bool:
    return isinstance(cell, str) and len(cell) <= LONG and bool(TOTAL.fullmatch(cell.strip()))


def _maybe_thousands(s: pd.Series) -> bool:
    if not pd.api.types.is_float_dtype(s):
        return False
    v = s.dropna().abs()
    v = v[np.isfinite(v)]
    part = v[v % 1 != 0]
    if part.empty or v.max() >= 1000 or part.min() < 1:
        return False
    return bool((((part * 1000).round() - part * 1000).abs() < 1e-6).all())


def read_table(body: bytes, limits: Shape) -> Table:
    text = _text(body)
    sep, start, skip = _layout(text)
    text = text[start:]
    notes = (
        [f"Skipped {skip} line{'s' if skip > 1 else ''} above the column names."] if skip else []
    )
    head = next((r for _, r in _records(text, sep) if any(c.strip() for c in r)), [])
    turned = _turn(text, sep, head)
    if turned is not None:
        text, sep = turned, ","
        head = next((r for _, r in _records(text, sep)), [])
        notes.append("The dates ran across the top, so the table was turned: one row per date.")
    if _needs_names(head):
        raise CheckError(
            "The first row looks like data, not column names. Add a row of names on top, such as date and orders, and try again.",
            "no_names",
        )
    # Checked before pandas reads anything: it would make room for every column in every row.
    named = [c.strip() for c in head if c.strip()]
    if len(named) > limits.columns or len(head) > limits.columns * 2:
        raise CheckError(WIDE, "too_many_columns")
    if any(len(c) > 200 for c in named):
        raise CheckError("A column name is longer than 200 characters. Shorten it and try again.", "long_name")  # fmt: skip
    if len(set(named)) != len(named):
        raise CheckError("Two columns have the same name. Rename one and try again.", "same_name")
    first = text.split("\n", 2)[1:2]
    trailing = bool(first) and first[0].rstrip("\r ").endswith(
        sep
    )  # "1,2," under "a,b" is harmless
    try:
        with warnings.catch_warnings():
            if not trailing:  # otherwise pandas would drop the extra values with only a warning
                warnings.simplefilter("error", pd.errors.ParserWarning)
            # The names as pandas sees them: it could split a strange header differently from the check above.
            wide = pd.read_csv(
                io.StringIO(text), sep=sep, nrows=0, skipinitialspace=True, index_col=False
            ).shape[1]
            if wide > limits.columns * 2:
                raise CheckError(WIDE, "too_many_columns")
            df = pd.read_csv(io.StringIO(text), sep=sep, nrows=limits.rows + 2,
                             keep_default_na=False, na_values=EMPTY, skipinitialspace=True, index_col=False,
                             low_memory=False)  # fmt: skip
    except CheckError:
        raise
    except pd.errors.ParserWarning as e:
        raise CheckError(UNEVEN, "uneven_rows") from e
    except Exception as e:  # noqa: BLE001 - any parse failure is the same to a visitor
        if "Expected" in str(e) and "fields" in str(e):
            raise CheckError(UNEVEN, "uneven_rows") from e
        raise CheckError(
            "Couldn't read that file as a table. It should be a CSV with column names in the first row.",
            "unreadable",
        ) from e
    # pandas has already read 1.030 as 1.03. Look again at the few columns where that could be a thousand and thirty.
    unsure = [i for i in range(df.shape[1]) if _maybe_thousands(df.iloc[:, i])]
    df.columns = [str(c).strip() for c in df.columns]
    if unsure:
        raw = pd.read_csv(io.StringIO(text), sep=sep, nrows=limits.rows + 2, usecols=unsure, dtype=str,
                          keep_default_na=False, na_values=EMPTY, skipinitialspace=True, index_col=False)  # fmt: skip
        foreign = sep == ";" or bool(
            re.search(r"\d\.\d{3},\d|\b\d{1,2}\.\d{1,2}\.\d{4}\b", text[:200_000])
        )
        for k, i in enumerate(unsure):
            c, v = df.columns[i], raw.iloc[:, k].str.strip()
            seen = v.dropna()
            is_thousands = _thousands(seen, ".", foreign)
            if is_thousands:
                example = seen[seen.str.contains(".", regex=False)].iloc[0]
                df.isetitem(
                    i, pd.to_numeric(v.str.replace(".", "", regex=False).str.replace("−", "-"))
                )
                notes.append(
                    f"In '{c}', {example} was read as {example.replace('.', ',')}: the dot marks thousands."
                )
            elif is_thousands is None:
                example = seen.iloc[0]
                notes.append(
                    f"In '{c}', {example} was read as a little over {example.split('.')[0]}, not as {example.replace('.', ',')}."
                )
    del text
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
    if len(set(df.columns)) != df.shape[1]:
        raise CheckError("Two columns have the same name. Rename one and try again.", "same_name")
    last = df.iloc[-1].dropna()
    if len(df) > 1 and len(last) and _says_total(last.iloc[0]):
        df = df.iloc[:-1]
        notes.append("Left out the last row, which is a total.")
    if len(df) > limits.rows:
        raise CheckError(
            f"The file has more than {limits.rows:,} rows. Use a random sample of that many, not the first ones.",
            "too_many_rows",
        )
    df = df.reset_index(drop=True)
    percent: set[str] = set()
    for c in df.columns:
        if pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c]):
            continue
        num = _to_number(df[c], decimal_comma=sep == ";")
        if num is not None:
            if df[c].dropna().astype(str).str.rstrip().str.endswith("%").all():
                percent.add(c)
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
    return Table(df, notes, percent)


def _is_person(df: pd.DataFrame, c: str) -> bool:
    """A customer ID by its name and its values: many different ones, and never fractions."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", c)  # customerId
    if (
        not PERSON.search(name)
        and not CUSTOMER.search(name)
        or re.search(r"(?:^|[ _])per[ _]", c, re.I)
    ):
        return False
    if pd.api.types.is_float_dtype(df[c]) and (df[c].dropna() % 1 != 0).any():
        return False
    return df[c].nunique() >= (20 if CUSTOMER.search(name) else max(20, len(df) // 200))


def refuse_repeated_people(df: pd.DataFrame) -> None:
    """One row per customer is what the ranges rest on. A customer in several rows makes them falsely narrow."""
    ids = [c for c in df.columns if _is_person(df, c)]
    repeats = {c: int(df[c].nunique()) for c in ids if df[c].dropna().duplicated().any()}
    person = {c for c in ids if CUSTOMER.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", c))}
    if any(c not in repeats for c in person):  # one row per customer, however many share an account
        return
    # An order number that is different in every row doesn't make ten orders ten customers.
    repeats = {c: n for c, n in repeats.items() if c in person} or (
        repeats if len(repeats) == len(ids) else {}
    )
    if not repeats:
        return
    c, n = max(repeats.items(), key=lambda x: x[1])
    raise CheckError(
        f"'{c}' has {n:,} different values in {len(df):,} rows, so some customers appear more than once. That would make "
        "the answer look surer than it is. Make it one row per customer, for example with a pivot table that adds up "
        f"each customer's orders. If the rows really are different customers, remove '{c}' from the file.",
        "repeated_customers",
    )
