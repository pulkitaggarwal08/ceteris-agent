# ruff: noqa: E501  (API documentation citations and prompt text)
"""LLM provider interface (ADR-005). Every LLM call returns a validated pydantic object or fails.

Rules enforced here, for every provider:
- Output must parse into the given schema. One retry, with the validation error fed back.
- Prompts above MAX_PROMPT_CHARS are refused before any call. Agents send schemas, summaries and
  text evidence, never user-level rows (spec Boundaries); a size cap is the backstop.
- Token usage is summed across attempts so the cost of every run is logged.
"""

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

MAX_PROMPT_CHARS = 20_000  # about 5k tokens; far above any schema + summary + evidence we send


class LLMOutputError(RuntimeError):
    """The model did not return valid output for the schema, even after one retry."""


class PromptTooLargeError(ValueError):
    """Refused before calling: the prompt is too large, likely raw data leaking into it."""


@dataclass(frozen=True)
class RawCompletion:
    text: str
    input_tokens: int
    output_tokens: int


class Provider(Protocol):
    model: str

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion: ...


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    value: T
    model: str
    attempts: int
    input_tokens: int
    output_tokens: int


def complete_json(provider: Provider, system: str, prompt: str, schema: type[T]) -> LLMResult[T]:
    from ceteris.redact import mask_text  # noqa: PLC0415

    prompt = mask_text(prompt)  # P5.2 backstop: every prompt, whatever built it (ADR-040)
    if len(system) + len(prompt) > MAX_PROMPT_CHARS:
        raise PromptTooLargeError(
            f"prompt is {len(system) + len(prompt)} chars (limit {MAX_PROMPT_CHARS}); "
            "send summaries, not rows"
        )
    json_schema = schema.model_json_schema()
    tokens_in = tokens_out = 0
    current = prompt
    last_error = ""
    for attempt in (1, 2):
        raw = provider.complete(system, current, json_schema)
        tokens_in += raw.input_tokens
        tokens_out += raw.output_tokens
        try:
            value = schema.model_validate_json(raw.text)
        except ValidationError as e:
            last_error = str(e)
            current = (
                f"{prompt}\n\nYour previous answer was invalid:\n{last_error}\n"
                "Return only JSON that matches the schema."
            )
            continue
        return LLMResult(value, provider.model, attempt, tokens_in, tokens_out)
    raise LLMOutputError(f"{provider.model} returned invalid output twice: {last_error[:500]}")


# --- Native tool calling (launch roadmap D-D, P2.1, ADR-035) -------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    """One tool the model may call: a name, a description and a JSON schema for its arguments."""

    name: str
    description: str
    parameters: dict


@dataclass(frozen=True)
class StepReply:
    tool: str
    arguments: dict
    reason: str
    input_tokens: int
    output_tokens: int
    native: bool  # True when the provider's own tool calling produced it


class StepError(RuntimeError):
    """The model didn't return a usable tool call."""


class OffStageToolError(StepError):
    """The model called a tool it wasn't offered (a server that checks calls refused it). The agent
    loop counts this as a used-up step, like any tool outside the stage."""

    def __init__(self, tool: str):
        super().__init__(f"the model called '{tool}', which wasn't offered")
        self.tool = tool


def _json_action_step(
    provider: Provider, system: str, prompt: str, tools: list[ToolSpec], also: tuple[str, ...] = ()
) -> StepReply:
    """For providers without native tool calling (and the test fake): one JSON action
    {reason, tool, args_json}, the path every run used before ADR-035."""
    import json  # noqa: PLC0415
    from typing import Literal  # noqa: PLC0415

    from pydantic import Field, create_model  # noqa: PLC0415

    names = tuple(
        dict.fromkeys([*(t.name for t in tools), *also])
    )  # `also`: refused by code, not by the schema
    action = create_model(
        "AgentStep",
        reason=(str, Field(max_length=400)),
        tool=(Literal[names], ...),  # type: ignore[valid-type]
        args_json=(str, Field(max_length=8000)),
    )
    catalog = "\n".join(
        f"- {t.name}: {t.description} Arguments: {json.dumps(t.parameters)[:1500]}" for t in tools
    )
    res = complete_json(
        provider,
        system
        + "\n\nReply with exactly one tool call as JSON: a short reason, the tool name, and args_json (a JSON "
        "object encoded as a string).\nTools:\n" + catalog,
        prompt,
        action,
    )
    try:
        args = json.loads(res.value.args_json or "{}")
    except ValueError:
        args = None
    if not isinstance(args, dict):
        args = {"_unparsed": res.value.args_json}
    return StepReply(
        res.value.tool, args, res.value.reason, res.input_tokens, res.output_tokens, False
    )


def complete_step(
    provider: Provider, system: str, prompt: str, tools: list[ToolSpec], also: tuple[str, ...] = ()
) -> StepReply:
    """One agent step: the provider's native tool calling if it has it, else the JSON-action path.
    The size cap applies either way. `also` names tools outside `tools` that the JSON path may still
    name (so the caller's code can refuse them visibly); native calling only offers `tools`."""
    from ceteris.redact import mask_text  # noqa: PLC0415

    prompt = mask_text(prompt)  # P5.2 backstop (ADR-040)
    if len(system) + len(prompt) > MAX_PROMPT_CHARS:
        raise PromptTooLargeError(
            f"prompt is {len(system) + len(prompt)} chars (limit {MAX_PROMPT_CHARS}); "
            "send summaries, not rows"
        )
    native = getattr(provider, "complete_step", None)
    if native is not None:
        return native(system, prompt, tools)
    return _json_action_step(provider, system, prompt, tools, also)
