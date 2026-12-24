# ruff: noqa: E501  (patterns and plain-words docs)
"""Mask personal details before text leaves this computer (launch roadmap P5.2, ADR-040).

What is masked, in documents, flag exports, pasted notes, fetched GitHub text and log lines, and again in every
prompt as a backstop:
- email addresses -> [email]
- phone numbers with 9 to 15 digits that start with "+", "(" or "0", or have 3+ groups split by dots or
  dashes (555-123-4567) -> [phone]; longer ones split by dots or dashes, such as a card number -> [number].
  A series of counts split by spaces ("4120 4380 4510") is left alone, so a card or phone number written with
  spaces and no "+", "(" or "0" in front is NOT masked. What visitors write to us goes through `mask_numbers` too
- any run of 9 or more digits (card, account and ID numbers) -> [number]

What is NOT masked: names, street addresses, short ids such as "A17" or "user 4521", dates, and numbers with
fewer than 9 digits. This narrows the gap in SECURITY.md; it does not close it.

Switch: `config.toml` [privacy] redact = true (default). Dates written YYYY-MM-DD are never touched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# A phone number: optional +country, then 3+ groups of digits split by space, dot, dash or brackets.
PHONE = re.compile(
    r"(?<![\w.-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{1,5}\)[\s.-]?)?\d{2,5}(?:[\s.-]\d{2,8}){1,4}(?![\w-])"
)
LONG_DIGITS = re.compile(r"(?<!\d)\d{9,}(?!\d)")

ENABLED = True  # set from config at start-up (cli, web app); tests may switch it


@dataclass
class Masked:
    text: str
    count: int


def _phone(m: re.Match) -> str:
    """Phone-shaped, not a list of numbers: "+44 20 7946 0958", "(555) 123 4567", "020 7946 0958",
    "555-123-4567" and "555.123.4567" are masked; "4120 4380 4510" (a series of counts) is not."""
    s = m.group(0).strip()
    digits = sum(ch.isdigit() for ch in s)
    groups = len(re.findall(r"\d+", s))
    if 15 < digits <= 19 and re.fullmatch(r"\d+(?:[.-]\d+){2,}", s):
        return "[number]"
    if not 9 <= digits <= 15:
        return m.group(0)
    if s[0] in "+(" or (s[0] == "0" and groups >= 2) or (groups >= 3 and re.search(r"\d[.-]\d", s)):
        return "[phone]"
    return m.group(0)


def mask(text: str) -> Masked:
    """Mask emails, phone numbers and long digit strings. Returns the new text and how many were masked."""
    if not ENABLED or not text:
        return Masked(text, 0)
    n = 0
    dates: list[str] = []

    def keep_date(
        m: re.Match,
    ) -> str:  # protect dates from the phone pattern (2026-05-04 looks like groups)
        dates.append(m.group(0))
        return f"\x00{len(dates) - 1}\x00"

    out = DATE.sub(keep_date, text)
    out, k = EMAIL.subn("[email]", out)
    n += k
    before = out.count("[phone]") + out.count("[number]")
    out = PHONE.sub(_phone, out)
    n += out.count("[phone]") + out.count("[number]") - before
    out, k = LONG_DIGITS.subn("[number]", out)
    n += k
    out = re.sub(r"\x00(\d+)\x00", lambda m: dates[int(m.group(1))], out)
    return Masked(out, n)


def mask_numbers(text: str) -> str:
    """Every run of 9 or more digits, with or without spaces, dots, dashes or brackets inside. For what visitors
    write to us, where losing a series of counts does no harm."""
    return re.sub(r"\+?\(?\d(?:[\s().-]{0,2}\d){8,}", "[number]", text)


def mask_text(text: str) -> str:
    return mask(text).text


def configure(config_path) -> None:
    """Read [privacy] redact from config.toml. A file that can't be read leaves masking on."""
    global ENABLED  # noqa: PLW0603 - one process-wide switch, set at start-up
    from ceteris.config import load_config  # noqa: PLC0415

    try:
        ENABLED = load_config(config_path).privacy.redact
    except (OSError, ValueError):
        ENABLED = True
