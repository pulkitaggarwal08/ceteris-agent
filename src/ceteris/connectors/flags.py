"""Feature-flag targeting rules as rollout evidence (usage spec U3, ADR-017).

A flag tool's rules are the rollout story written by software, so they're read deterministically,
with no LLM: the attributes a rule targets on become the drivers, and a hashed percentage split or
an experiment counts as random assignment. Supported: GrowthBook feature definitions, the
documented SDK shape (`{"features": {key: {"defaultValue": ..., "rules": [...]}}}`, rules with
`condition`, `force`, `coverage`, `variations`, `weights`, `hashAttribute`). Read from an exported
or pasted file; no API calls, no keys.
"""

import json
from dataclasses import dataclass

import pandas as pd

from ceteris.agents.rollout import RolloutDraft
from ceteris.connectors import SourceDoc
from ceteris.schema import Evidence, RolloutStory


class FlagError(ValueError):
    pass


def _attributes(cond) -> list[str]:
    """Attribute names a MongoDB-style condition targets (through $and/$or/$nor/$not)."""
    out: list[str] = []
    if isinstance(cond, dict):
        for k, v in cond.items():
            if k in ("$and", "$or", "$nor"):
                for c in v:
                    out += _attributes(c)
            elif k == "$not":
                out += _attributes(v)
            elif not k.startswith("$"):
                out.append(k)
    return list(dict.fromkeys(out))


def _describe(i: int, rule: dict) -> tuple[str, str, list[str]]:
    """(plain sentence, kind, attributes). kind: targeted | random | everyone."""
    attrs = _attributes(rule.get("condition", {}))
    who = (
        f"users matching {json.dumps(rule['condition'], sort_keys=True)}" if attrs else "all users"
    )
    cov = rule.get("coverage", 1)
    hashed_on = rule.get("hashAttribute", "id")
    if "variations" in rule:
        w = rule.get("weights")
        split = f"weights {w}" if w else "equal weights"
        s = (
            f"Rule {i}: experiment '{rule.get('key', '')}' splits {who} at random between "
            f"{len(rule['variations'])} variations ({split}), hashed on '{hashed_on}'"
        )
        if cov < 1:
            s += f", covering {cov:.0%} of them"
        return s + ".", "random", attrs
    if "force" in rule:
        value = json.dumps(rule["force"])
        if cov < 1:
            s = (
                f"Rule {i}: a random {cov:.0%} of {who} (hashed on '{hashed_on}') get the value "
                f"{value}."
            )
            return s, "random", attrs
        kind = "targeted" if attrs else "everyone"
        return f"Rule {i}: {who} get the value {value}.", kind, attrs
    return f"Rule {i}: no force or variations; it changes nothing.", "none", attrs


@dataclass
class FlagReading:
    doc: SourceDoc
    draft: RolloutDraft


def read_growthbook(text: str, feature: str, columns: list[str] | None = None) -> FlagReading:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as e:
        raise FlagError(f"The flag file isn't valid JSON ({e}).") from e
    features = payload.get("features", payload) if isinstance(payload, dict) else {}
    if feature not in features:
        known = ", ".join(sorted(features)[:10]) or "none"
        raise FlagError(f"No feature '{feature}' in the flag file. Features found: {known}.")
    f = features[feature]
    rules = f.get("rules", [])
    lines = [f"GrowthBook feature '{feature}', default value {json.dumps(f.get('defaultValue'))}."]
    kinds, drivers, random_attrs = [], [], []
    for i, r in enumerate(rules, 1):
        sentence, kind, attrs = _describe(i, r)
        lines.append(sentence)
        kinds.append((kind, sentence))
        if kind == "targeted":
            drivers += attrs
        elif kind == "random":
            random_attrs += attrs
    text_out = "\n".join(lines)
    doc = SourceDoc(
        "flags", "growthbook", f"growthbook:{feature}", f"GrowthBook flag '{feature}'", text_out
    )

    targeted = [s for k, s in kinds if k == "targeted"]
    random = [s for k, s in kinds if k == "random"]
    ambiguities: list[str] = []
    if targeted:
        assignment, quotes = "targeted", targeted
        drivers = list(dict.fromkeys(drivers))
        if random:
            ambiguities.append(
                "Some rules also split users at random; the targeted rules decide the comparison."
            )
    elif random:
        assignment, quotes, drivers = "randomized", random, []
        if random_attrs:
            ambiguities.append(
                "The random split only covers users matching a condition; the answer applies to "
                "them."
            )
    else:
        assignment, quotes, drivers = "unknown", [], []
        ambiguities.append(
            "No rule targets or randomises anyone, so the flag doesn't say who got it."
        )
    evidence = tuple(Evidence(source="text", url_or_path=doc.url, quote=q) for q in quotes)
    story = RolloutStory(assignment_type=assignment, evidence=evidence, selection_on=tuple(drivers))
    cols = {c.lower() for c in (columns or [])}
    missing = tuple(d for d in drivers if columns is not None and d.lower() not in cols)
    explanation = f"Read from the flag's rules (no LLM): {assignment.replace('_', ' ')}."
    if drivers:
        explanation += f" Targeted on: {', '.join(drivers)}."
    draft = RolloutDraft(story, explanation, tuple(ambiguities), missing, 1, 0, 0)
    return FlagReading(doc, draft)


def columns_of(df: pd.DataFrame) -> list[str]:
    return [str(c) for c in df.columns]
