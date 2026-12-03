"""Groq adapter (ADR-030): open-weight models behind an OpenAI-compatible HTTP API, via httpx.

Checked against console.groq.com/docs/structured-outputs on 14 Nov 2026: POST
https://api.groq.com/openai/v1/chat/completions with `response_format = {"type": "json_schema",
"json_schema": {"name", "strict", "schema"}}`. Best-effort mode (`strict: false`) is used because
the pydantic schemas have optional fields; `complete_json` validates the reply and retries once.
"""

import httpx

from ceteris.llm.openai_compat import NO_NATIVE_TOOLS, PRESETS, OpenAICompatProvider
from ceteris.llm.provider import RawCompletion

URL = PRESETS["groq"] + "/chat/completions"
__all__ = ["URL", "NO_NATIVE_TOOLS", "GroqProvider", "FallbackProvider"]


class GroqProvider(OpenAICompatProvider):
    """Groq as a preset of the OpenAI-compatible provider (ADR-035)."""

    def __init__(self, model: str, api_key: str, http: httpx.Client | None = None, sleep=None):
        if not model:
            raise ValueError("set the Groq model in config.toml")
        kw = {"sleep": sleep} if sleep is not None else {}
        super().__init__(model, api_key, PRESETS["groq"], name="Groq", http=http, **kw)

    def __repr__(self) -> str:  # never show the key
        return f"GroqProvider(model={self.model!r})"

    __str__ = __repr__


class FallbackProvider:
    """Tries each provider in order; a failed call moves to the next. `model` names the one that
    answered last, so traces show which model produced each step."""

    def __init__(self, providers: list):
        if not providers:
            raise ValueError("no providers")
        self.providers = providers
        self.model = providers[0].model
        self.switches = 0

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion:
        last: Exception | None = None
        for i, p in enumerate(self.providers):
            try:
                out = p.complete(system, prompt, schema)
            except Exception as e:  # noqa: BLE001 - any failure tries the next provider
                last = e
                continue
            if i:
                self.switches += 1
            self.model = p.model
            return out
        raise last  # type: ignore[misc]

    def complete_step(self, system: str, prompt: str, tools):
        """ADR-035: each provider's own tool calling (or the JSON-action path), in order."""
        from ceteris.llm.provider import OffStageToolError, complete_step  # noqa: PLC0415

        last: Exception | None = None
        for i, p in enumerate(self.providers):
            try:
                out = complete_step(p, system, prompt, tools)
            except OffStageToolError:
                raise  # the model's choice, not a provider failure: the loop counts it as a step
            except Exception as e:  # noqa: BLE001 - any failure tries the next provider
                last = e
                continue
            if i:
                self.switches += 1
            self.model = p.model
            return out
        raise last  # type: ignore[misc]
