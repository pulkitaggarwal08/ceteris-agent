"""Question agent (T9): plain-English question + column schema -> draft CausalQuestion.

The LLM sees column names, types and distinct counts only, never row values (spec Boundaries).
The draft is a suggestion; a person confirms or edits it before anything is computed.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from ceteris.llm.provider import Provider, complete_json
from ceteris.schema import CausalQuestion

PROMPT = (Path(__file__).resolve().parents[1] / "prompts" / "question.md").read_text()


class QuestionAgentError(RuntimeError):
    pass


class _LLMQuestion(BaseModel):
    treatment: str
    outcome: str
    estimand: Literal["ATE", "ATT"]
    unit: str
    explanation: str
    ambiguities: list[str]


@dataclass(frozen=True)
class QuestionDraft:
    question: CausalQuestion
    explanation: str
    ambiguities: tuple[str, ...]
    attempts: int
    input_tokens: int
    output_tokens: int


def _type(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_integer_dtype(s):
        return "integer"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    return "text"


def column_schema(df: pd.DataFrame, descriptions: dict[str, str] | None = None) -> list[dict]:
    """Column metadata for the LLM: names, types, distinct counts and (if the user or a data
    dictionary supplied them) descriptions. Never row values."""
    out = []
    for c in df.columns:
        item = {"name": str(c), "type": _type(df[c]), "distinct": int(df[c].nunique(dropna=True))}
        if descriptions and descriptions.get(str(c)):
            item["description"] = descriptions[str(c)]
        out.append(item)
    return out


def draft_question(
    provider: Provider, text: str, df: pd.DataFrame, descriptions: dict[str, str] | None = None
) -> QuestionDraft:
    cols = column_schema(df, descriptions)
    names = {c["name"] for c in cols}
    base = f"Question: {text.strip()}\n\nColumns (JSON):\n{json.dumps(cols)}"
    prompt, attempts, tin, tout = base, 0, 0, 0
    for _ in range(2):
        res = complete_json(provider, system=PROMPT, prompt=prompt, schema=_LLMQuestion)
        attempts += res.attempts
        tin += res.input_tokens
        tout += res.output_tokens
        v = res.value
        bad = [c for c in (v.treatment, v.outcome) if c not in names]
        if not bad and v.treatment != v.outcome:
            q = CausalQuestion(
                treatment=v.treatment, outcome=v.outcome, unit=v.unit or "row", estimand=v.estimand
            )
            return QuestionDraft(q, v.explanation, tuple(v.ambiguities), attempts, tin, tout)
        problem = f"{bad} are not columns" if bad else "treatment and outcome must differ"
        prompt = f"{base}\n\nYour previous answer was invalid: {problem}. Use exact column names."
    raise QuestionAgentError(f"could not map the question to columns: {problem}")
