"""Report agent (T14, ADR-011): Gemini writes ONLY the "In plain words" paragraphs.

Everything with a number or a label (headline, effect, range, confidence, checks, data notes) comes
from the deterministic readout (ADR-002). A code fence checks the paragraphs before they are used.
If any check fails, the template paragraph is used instead and the reason goes to the trace. The
fence is the guarantee; the prompt is not.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from ceteris.llm.provider import Provider, complete_json
from ceteris.schema import Verdict

PROMPT = (Path(__file__).resolve().parents[1] / "prompts" / "report.md").read_text()
_NUM = re.compile(r"(?<![\w.])[-+−]?\$?\d[\d,]*(?:\.\d+)?")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
# Numbers spelled out in words would slip past the digit check above (seen in the 5 Dec video
# run: "plus four point four percentage points"). Any such word, or a small number word right
# before a unit, sends the paragraph back to the template (ADR-056). Stricter only.
_WORD_NUM = re.compile(
    r"\b(?:three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand|million|billion|half|quarter|third)s?\b"
    r"|\b(?:zero|one|two)[- ](?:percent|percentage|point|points|per cent)\b"
    r"|\bpoint (?:zero|one|two|three|four|five|six|seven|eight|nine)\b"
)
CERTAINTY = ("proves", "proven", "definitely", "certainly", "guarantee", "clearly", "without doubt")


class _LLMReport(BaseModel):
    plain_words: str


@dataclass(frozen=True)
class ReportDraft:
    plain_words: str
    used_llm: bool
    violations: tuple[str, ...]
    attempts: int
    input_tokens: int
    output_tokens: int
    rejected_text: str = ""  # kept for the trace and error analysis, never shown


def _norm(tok: str) -> str:
    t = tok.replace("−", "-").replace("$", "").replace(",", "").lstrip("+")
    try:
        f = float(t)
    except ValueError:
        return t
    return f"{abs(f):g}"


def numbers_in(text: str) -> set[str]:
    return {_norm(m) for m in _NUM.findall(_LIST_MARKER.sub("", text))}


def facts_text(readout: dict, question: str, data_lines: list[str], evidence: list[str]) -> str:
    parts = [f"Question: {question}", f"Title: {readout['title']}"]
    if readout["effect"]:
        parts += [
            f"Effect: {readout['effect']} ({readout['who']}; {readout['range']})",
            readout["body"],
            readout["confidence_reason"],
        ]
    else:
        parts += [readout["body"], f"What would settle it: {readout['next_step']}"]
    parts += [
        f"Check - {c['question']} {c['status_words']}. {c['plain']}" for c in readout["checks"]
    ]
    parts += [f"Data: {line}" for line in data_lines]
    parts += [f"Rollout evidence: {e}" for e in evidence]
    return "\n".join(p for p in parts if p)


def template_paragraph(readout: dict) -> str:
    if readout["effect"] is None:
        return f"{readout['body']} What would settle it: {readout['next_step']}"
    return f"{readout['who']}, the effect is {readout['effect']} ({readout['range']}). " + " ".join(
        x for x in (readout["body"], readout["confidence_reason"]) if x
    )


def fence(text: str, facts: str, verdict: Verdict, readout: dict) -> list[str]:
    """Everything that would make the paragraph unsafe to show. Empty means it may be used."""
    problems = []
    extra = sorted(numbers_in(text) - numbers_in(facts))
    if extra:
        problems.append(f"numbers not in the facts: {', '.join(extra[:5])}")
    low = text.lower()
    spelled = sorted({m.group(0) for m in _WORD_NUM.finditer(low)})
    if spelled:
        problems.append(f"numbers written as words: {', '.join(spelled[:5])}")
    said = [w for w in CERTAINTY if re.search(rf"\b{w}", low)]
    if said:
        problems.append(f"certainty words: {', '.join(said)}")
    if verdict.label == "refused" and verdict.estimate is not None:
        vetoed = numbers_in(f"{verdict.estimate.value:.4g} {verdict.estimate.value:.3g}")
        leaked = vetoed & numbers_in(text)
        if leaked:
            problems.append("mentions the vetoed estimate")
    if verdict.estimate and verdict.label != "refused":
        e = verdict.estimate
        if e.ci_low <= 0 <= e.ci_high and not re.search(r"\bzero\b|\bno effect\b", low):
            problems.append("the range includes zero but the text doesn't say so")
    # "not high confidence" is the honest phrase; only an un-negated claim is a violation.
    # A negation within the 4 words before the phrase counts ("can't claim high confidence").
    if verdict.label != "high":
        for m in re.finditer(r"high[- ]confidence", low):
            before = " ".join(low[: m.start()].split()[-4:])
            if not re.search(r"\b(?:not|no|never|without|cannot)\b|n't\b|short of", before):
                problems.append("claims high confidence")
                break
    # T3 removed the confidence label (it read "medium" for right and wrong answers alike); the
    # recorded demo of 14 Nov showed the report reintroducing it ("moderate confidence").
    if "claims high confidence" not in problems:
        for m in re.finditer(r"\bconfiden", low):
            before = " ".join(low[: m.start()].split()[-4:])
            if not re.search(r"\b(?:not|no|never|without|cannot)\b|n't\b|short of", before):
                problems.append("gives a confidence level")
                break
    if not text.strip():
        problems.append("empty")
    return problems


def draft_report(
    provider: Provider,
    verdict: Verdict,
    readout: dict,
    question: str,
    data_lines: list[str],
    evidence: list[str],
) -> ReportDraft:
    facts = facts_text(readout, question, data_lines, evidence)
    res = complete_json(provider, system=PROMPT, prompt=f"Facts:\n{facts}", schema=_LLMReport)
    text = res.value.plain_words.strip()
    problems = fence(text, facts, verdict, readout)
    if problems:
        return ReportDraft(
            template_paragraph(readout),
            False,
            tuple(problems),
            res.attempts,
            res.input_tokens,
            res.output_tokens,
            rejected_text=text,
        )
    return ReportDraft(text, True, (), res.attempts, res.input_tokens, res.output_tokens)


def render_markdown(
    readout: dict,
    plain_words: str,
    data_lines: list[str],
    evidence: list[str],
    label: str,
    caveats: list[str],
) -> str:
    """The final report. Numbers and labels come only from `readout`; `plain_words` is fenced."""
    badge = {"high": "Answer", "medium": "Answer", "refused": "No answer"}[label]
    out = [f"# {readout['title']}", ""]
    if readout.get("glossary"):
        out += [" · ".join(readout["glossary"]), ""]
    out += [f"**{badge}**", ""]
    if readout["effect"]:
        out += [f"**{readout['effect']}** · {readout['who']} · {readout['range']}", ""]
    if readout.get("rests_on"):
        out += [readout["rests_on"], ""]
    out += ["## In plain words", "", plain_words, ""]
    for key, head in (
        ("likely", "Most likely explanations"),
        ("can_say", "What can still be said"),
        ("settle", "What would settle it"),
    ):
        if readout.get(key):
            out += [f"## {head}", ""] + [f"- {x}" for x in readout[key]] + [""]
    if readout["checks"]:
        out += ["## How Ceteris tried to break its own answer", ""]
        out += [
            f"- **{c['question']}** {c['status_words']}. {c['plain']} `{c['detail']}`"
            for c in readout["checks"]
        ]
        out.append("")
    out += ["## What Ceteris did to your data", ""] + [f"- {x}" for x in data_lines] + [""]
    if evidence:
        out += ["## How the rollout was established", ""] + [f"- {x}" for x in evidence] + [""]
    if caveats:
        out += ["## Read this before acting", ""] + [f"- {x}" for x in caveats] + [""]
    return "\n".join(out).rstrip() + "\n"
