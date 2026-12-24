# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Turns what a visitor said about a column into 1 and 0: who got the launch, and which word counts as the result.

Exports rarely hold a tidy yes/no. They hold "Yes" or a blank, the day somebody switched it on, or control/A/B.
"""

from __future__ import annotations

import pandas as pd

from ceteris.web.limits import CheckError

ANY = "\x00any"  # any value that is filled in, except the one that means they didn't get it
BLANK = "\x00blank"
REST = "\x00rest"  # everyone else, blanks included
MOST_VALUES = 20


def _shown(token: str) -> str:
    return {ANY: "anything filled in", BLANK: "blank", REST: "everyone else"}.get(
        token, f"'{token[:60]}'"
    )


def label(v) -> str:
    """How a value is shown and matched: 1.0 is '1', because a blank elsewhere turned the column into decimals."""
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()


def _text(s: pd.Series) -> pd.Series:
    return s.map(label, na_action="ignore")


def who_got_it(df: pd.DataFrame, column: str, got: str, didnt: str) -> tuple[pd.DataFrame, str]:
    """The rows of the two groups, with the column as 1 and 0, and a sentence saying how it was read."""
    if got == didnt or got in (BLANK, REST) or didnt == ANY:
        raise CheckError("Choose two different values: one for got it, one for didn't.", "answers")
    s, blank = _text(df[column]), df[column].isna()
    no = blank if didnt == BLANK else (s == didnt) if didnt != REST else None
    yes = (~blank & ~no) if got == ANY and no is not None else ~blank if got == ANY else s == got
    no = ~yes if no is None else no
    if not yes.any() or not no.any():
        raise CheckError(
            f"Nobody in '{column}' {'got it' if not yes.any() else 'went without it'}, read that way. Choose the values again.",
            "one_group",
        )
    keep = yes | no
    out = df[keep].reset_index(drop=True)
    out[column] = yes[keep].astype(int).to_numpy()
    said = f"In '{column}', {_shown(got)} was read as got it and {_shown(didnt)} as didn't."
    if left := int((~keep).sum()):
        said += f" {left:,} rows with other values were left out."
    return out, said


def result_as_yes_no(df: pd.DataFrame, column: str, yes: str) -> tuple[pd.DataFrame, str]:
    """A result in words, such as Active or Cancelled, as 1 and 0. The new name carries the word that was chosen."""
    s = _text(df[column])
    if not (s == yes).any():
        raise CheckError(f"'{yes[:60]}' isn't one of the values in '{column}'.", "answers")
    name = f"{column} ({yes[:60]})"
    if name in df.columns:
        raise CheckError(f"Two columns would be called '{name}'. Rename one.", "same_name")
    out = df.rename(columns={column: name})
    out[name] = (s == yes).astype(float).where(s.notna())
    return out, name
