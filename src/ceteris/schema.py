"""Typed contracts passed between pipeline steps.

Every model is strict (unknown fields rejected) and frozen (no mutation after creation), so a bad
value fails loudly at the step that produced it instead of travelling silently downstream.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Estimand = Literal["ATE", "ATT"]
AssignmentType = Literal["randomized", "opt_in", "targeted", "staggered", "unknown"]
MethodName = Literal[
    "difference_in_means", "aipw", "difference_in_differences", "adjusted_difference_in_differences"
]
CheckStatus = Literal["pass", "warn", "fail", "unavailable"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CausalQuestion(Contract):
    """Step 1 output: the precise causal question."""

    treatment: str = Field(min_length=1)
    outcome: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    estimand: Estimand
    population: str = ""
    window: str = ""
    # ADR-013: the same outcome measured before the launch (and an earlier "before" for the
    # pre-trend check). Only used by difference-in-differences.
    baseline: str = ""
    pre_baseline: str = ""
    # Handoff T2: the column naming the launch groups (markets, platforms) for dated launches.
    group: str = ""

    @model_validator(mode="after")
    def _distinct(self) -> "CausalQuestion":
        if self.treatment == self.outcome:
            raise ValueError("treatment and outcome must be different columns")
        named = [c for c in (self.treatment, self.outcome, self.baseline, self.pre_baseline) if c]
        if len(set(named)) != len(named):
            raise ValueError(
                "the change, outcome, baseline and pre-baseline must be different columns"
            )
        if self.pre_baseline and not self.baseline:
            raise ValueError("a pre-baseline needs a baseline")
        return self


class Evidence(Contract):
    """One cited piece of rollout evidence. The quote must be verbatim from the source."""

    source: Literal["text", "github"]
    url_or_path: str = Field(min_length=1)
    quote: str

    @field_validator("quote")
    @classmethod
    def _non_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("evidence needs a non-empty quote")
        return v


class RolloutStory(Contract):
    """Step 2 output: how units ended up treated. Any claim other than 'unknown' needs evidence."""

    assignment_type: AssignmentType
    evidence: tuple[Evidence, ...] = ()
    # Variables the rollout targeted or that drove opt-in (e.g. "recently active users" -> recency).
    # Structured so a rule can check they are in the data (ADR-006).
    selection_on: tuple[str, ...] = ()
    rules: str = ""
    start_date: str = ""
    eligibility: str = ""
    # Share that got the change when a flag or document states it (e.g. 0.5); checked for random
    # rollouts (handoff T1).
    stated_split: float | None = None

    @model_validator(mode="after")
    def _claims_are_cited(self) -> "RolloutStory":
        if self.assignment_type != "unknown" and not self.evidence:
            raise ValueError(f"'{self.assignment_type}' needs at least one cited piece of evidence")
        return self


class DataQualityReport(Contract):
    """Step 3 output: what the data step did to the table, so nothing happens silently."""

    n_rows_in: int = Field(ge=0)
    n_rows_used: int = Field(ge=0)
    dropped_reasons: tuple[str, ...] = ()
    excluded_columns: tuple[str, ...] = ()
    coercions: tuple[str, ...] = ()


class MethodChoice(Contract):
    """Step 4 output when a method applies."""

    method: MethodName
    estimand: Estimand
    covariates: tuple[str, ...] = ()
    reason: str = Field(min_length=1)


class Refusal(Contract):
    """Step 4 or 6 output when the agent won't answer."""

    reason: str = Field(min_length=1)
    proposed_experiment: str = ""


class Estimate(Contract):
    """Step 5 output. Numbers only ever come from code (ADR-002)."""

    estimand: Estimand
    value: float
    ci_low: float
    ci_high: float
    n_treated: int = Field(gt=0)
    n_control: int = Field(gt=0)
    method: str = Field(min_length=1)
    # ADR-015 (D4): lowest and highest point estimate over 5 cross-fitting seeds, when computed.
    seed_low: float | None = None
    seed_high: float | None = None

    @model_validator(mode="after")
    def _finite_and_ordered(self) -> "Estimate":
        nums = (self.value, self.ci_low, self.ci_high)
        if not all(math.isfinite(x) for x in nums):
            raise ValueError("estimate and CI must be finite")
        if not self.ci_low <= self.value <= self.ci_high:
            raise ValueError("CI must contain the point estimate")
        return self


class CheckResult(Contract):
    """Step 6 output: one critic check.

    pass: no problem found. warn: answer allowed but confidence can't be high. fail: veto.
    unavailable: the check couldn't run; never counts as a pass.
    """

    name: str = Field(min_length=1)
    status: CheckStatus
    detail: str
    metric: float | None = None


ConfidenceLabel = Literal["high", "medium", "refused"]


class Verdict(Contract):
    """Final deterministic result handed to the report step. Invariants are enforced here so that
    no later step (including the LLM) can present a refused or check-failed answer as confident."""

    label: ConfidenceLabel
    method: MethodChoice | None = None
    estimate: Estimate | None = None
    checks: tuple[CheckResult, ...] = ()
    refusal: Refusal | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "Verdict":
        if self.label == "refused":
            if self.refusal is None:
                raise ValueError("a refused verdict needs a Refusal")
            return self
        if self.estimate is None:
            raise ValueError("a non-refused verdict needs an estimate")
        if any(c.status == "fail" for c in self.checks):
            raise ValueError("a failed check must produce a refusal")
        if self.label == "high" and any(c.status != "pass" for c in self.checks):
            raise ValueError("'high' requires every check to pass")
        return self
