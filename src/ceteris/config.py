"""Non-secret settings from config.toml. Secrets come from .env, never from here (ADR-005)."""

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LLMConfig(_Strict):
    provider: Literal["fake", "gemini", "groq", "claude"] = "fake"
    model: str = ""
    # ADR-030: used when a call to `provider` fails (timeout, 503). Empty = no fallback.
    fallback: Literal["", "gemini", "groq"] = ""
    fallback_model: str = ""
    # USD per 1M tokens, for the trace's cost line (ADR-011). Output includes thinking tokens.
    input_usd_per_mtok: float = 0.0
    output_usd_per_mtok: float = 0.0


class OSRCTConfig(_Strict):
    biasing_covariate: str = "recency"
    beta: float = 1.5
    draws: int = 20


class AgentConfig(_Strict):
    # ADR-032: the agent describes its table and code writes the SQL. True also offers the
    # expert run_query tool (the model's own SQL); reports then say the table was written that way.
    free_sql: bool = False


class PrivacyConfig(_Strict):
    # Launch roadmap P5.2 (ADR-040): mask emails, phone numbers and long digit strings before text
    # is sent to a model. See src/ceteris/redact.py for exactly what is and isn't masked.
    redact: bool = True


class Config(_Strict):
    llm: LLMConfig = LLMConfig()
    privacy: PrivacyConfig = PrivacyConfig()
    agent: AgentConfig = AgentConfig()
    osrct: OSRCTConfig = OSRCTConfig()


def load_config(path: Path | str = "config.toml") -> Config:
    """Read and validate config.toml. Raises ValueError (pydantic) on bad values."""
    with open(path, "rb") as f:
        return Config.model_validate(tomllib.load(f))
