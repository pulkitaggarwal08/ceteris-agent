"""Rollout agent (T10): team text (release notes, PR, ticket, Slack) -> draft RolloutStory.

Guardrails enforced in code, not trusted to the prompt:
- Every quote must appear verbatim in the source text (whitespace and quote marks normalised).
  A paraphrase gets one corrective retry, then the draft is rejected.
- Drivers are mapped to real column names when one matches; otherwise they are kept as named
  factors that are NOT in the data, which makes the rule table refuse (ADR-006).
- Randomised or unknown stories carry no drivers; the treatment and outcome are never drivers.
The draft is a suggestion. A person confirms or edits it in step 3.
"""

import dataclasses
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field

from ceteris.agents.question import column_schema
from ceteris.connectors import SourceDoc
from ceteris.llm.provider import Provider, complete_json
from ceteris.schema import Evidence, RolloutStory

PROMPT = (Path(__file__).resolve().parents[1] / "prompts" / "rollout.md").read_text()
MAX_TEXT_CHARS = 12_000


class RolloutAgentError(RuntimeError):
    pass


class _LLMRollout(BaseModel):
    assignment_type: Literal["randomized", "opt_in", "targeted", "staggered", "unknown"]
    quotes: list[str]
    selection_on: list[str]
    explanation: str
    ambiguities: list[str]


@dataclass(frozen=True)
class RolloutDraft:
    story: RolloutStory
    explanation: str
    ambiguities: tuple[str, ...]
    missing_drivers: tuple[str, ...]
    attempts: int
    input_tokens: int
    output_tokens: int
    masked: int = 0  # P5.2: personal details masked in the text before it was sent


_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_QUOTE_MARKS)).strip()


def _map_drivers(raw: list[str], columns: list[str], exclude: set[str]) -> tuple[str, ...]:
    by_lower = {c.lower(): c for c in columns}
    out: list[str] = []
    for d in raw:
        d = d.strip()
        if not d:
            continue
        name = by_lower.get(d.lower(), d)
        if name not in exclude and name not in out:
            out.append(name)
    return tuple(out)


def draft_rollout(
    provider: Provider,
    text: str,
    df: pd.DataFrame,
    treatment: str,
    outcome: str | None = None,
    descriptions: dict[str, str] | None = None,
    source_name: str = "rollout notes",
) -> RolloutDraft:
    """Pasted text: one document, cited as `source_name`."""
    if not text.strip():
        raise RolloutAgentError("paste some rollout text first")
    doc = SourceDoc("text", "notes", source_name, "", text.strip())
    return draft_rollout_docs(provider, [doc], df, treatment, outcome, descriptions)


def _render(docs: list[SourceDoc]) -> str:
    if len(docs) == 1 and docs[0].source == "text":
        return docs[0].text  # same prompt input as T10 (prompt v1 is frozen until T11 is scored)
    return "\n\n".join(
        f"[Document {i}: {d.title} ({d.url})]\n{d.text}" for i, d in enumerate(docs, 1)
    )


def draft_rollout_docs(
    provider: Provider,
    docs: list[SourceDoc],
    df: pd.DataFrame,
    treatment: str,
    outcome: str | None = None,
    descriptions: dict[str, str] | None = None,
) -> RolloutDraft:
    """Each quote must sit inside ONE document, and is cited to that document's URL (ADR-008).
    A quote that only matches across two documents or in a header is rejected."""
    from ceteris.redact import mask  # noqa: PLC0415

    # P5.2 (ADR-040): masked before the model sees it; quotes are checked against the masked text.
    masked = [(d, mask(d.text)) for d in docs if d.text.strip()]
    docs = [dataclasses.replace(d, text=m.text) for d, m in masked]
    n_masked = sum(m.count for _, m in masked)
    if not docs:
        raise RolloutAgentError("paste some rollout text first")
    total = sum(len(d.text) for d in docs)
    if total > MAX_TEXT_CHARS:
        raise RolloutAgentError(
            f"the text is {total:,} characters; paste the relevant part (up to {MAX_TEXT_CHARS:,})"
        )
    cols = column_schema(df, descriptions)
    names = [c["name"] for c in cols]
    base = (
        f"The change being studied is the column '{treatment}'.\n\n"
        f"Text:\n<<<\n{_render(docs)}\n>>>\n\nColumns (JSON):\n{json.dumps(cols)}"
    )
    normed = [_norm(d.text) for d in docs]

    def home(q: str) -> SourceDoc | None:
        return next((d for d, t in zip(docs, normed, strict=True) if q in t), None)

    prompt, attempts, tin, tout = base, 0, 0, 0
    problem = ""
    for _ in range(2):
        res = complete_json(provider, system=PROMPT, prompt=prompt, schema=_LLMRollout)
        attempts += res.attempts
        tin += res.input_tokens
        tout += res.output_tokens
        v = res.value
        quotes = list(dict.fromkeys(q for q in (_norm(q) for q in v.quotes) if q))
        homes = [home(q) for q in quotes]
        bad = [q for q, h in zip(quotes, homes, strict=True) if h is None]
        if v.assignment_type != "unknown" and not quotes:
            problem = "no quote was given for the claimed rollout type"
        elif bad:
            problem = f"quote not found in the text: {bad[0][:120]!r}"
        else:
            kind = v.assignment_type
            drivers = (
                ()
                if kind in ("randomized", "unknown")
                else _map_drivers(v.selection_on, names, {treatment, outcome or ""})
            )
            story = RolloutStory(
                assignment_type=kind,
                evidence=[
                    Evidence(source=h.source, url_or_path=h.url, quote=q)
                    for q, h in zip(quotes, homes, strict=True)
                ],
                selection_on=drivers,
            )
            missing = tuple(d for d in drivers if d not in names)
            return RolloutDraft(
                story, v.explanation, tuple(v.ambiguities), missing, attempts, tin, tout, n_masked
            )
        prompt = (
            f"{base}\n\nYour previous answer was invalid: {problem}. Quotes must be copied "
            "exactly from the text" + (", each from a single document." if len(docs) > 1 else ".")
        )
    raise RolloutAgentError(f"couldn't get a cited reading of the text: {problem}")


SECOND_PROMPT = (Path(__file__).resolve().parents[1] / "prompts" / "second_reading.md").read_text()


class _SecondReading(BaseModel):
    agree: bool
    reason: str = Field(default="", max_length=300)


def second_reading(provider: Provider, quote: str, rollout_type: str) -> tuple[bool | None, str]:
    """Launch roadmap D-C: a separate, short reading of the one judgement code can't check: does
    the quote mean what the first reading says? Sees only the quote and the type. Returns
    (agree, reason); agree is None when the reading couldn't be done. Disagreement never blocks;
    it is shown as a doubt."""
    prompt = f"Quoted sentence:\n{quote}\n\nRollout type concluded from it: {rollout_type}"
    try:
        res = complete_json(provider, system=SECOND_PROMPT, prompt=prompt, schema=_SecondReading)
    except Exception as e:  # noqa: BLE001 - a failed check is reported, never silently passed
        return None, f"the second reading couldn't be done ({type(e).__name__})"
    return res.value.agree, res.value.reason.strip()
