# ruff: noqa: E501  (API documentation citations and prompt text)
"""Gemini adapter using the google-genai SDK's Interactions API (structured output, tool calling).

Checked against ai.google.dev/gemini-api/docs/structured-output on 11 Nov 2026: requests use
`client.interactions.create(model, input, system_instruction, response_format={...})` and the reply
text is `interaction.output_text`, with token counts in `interaction.usage`.

Tool calling (ADR-035) checked against ai.google.dev/gemini-api/docs/function-calling on 15 Nov 2026:
`tools=[{"type": "function", "name", "description", "parameters"}]`, `generation_config={"tool_choice":
"any"}` constrains the model to call a function, and the call is the `interaction.steps` item with
`type == "function_call"`, carrying `name` and `arguments` (a dict). `store=False` keeps nothing
server-side; each step is a fresh request with the transcript in the prompt (stateless mode).
"""

from google import genai

from ceteris.llm.provider import RawCompletion, StepError, StepReply, ToolSpec

TIMEOUT_S = 60.0  # whole call, including SDK continuation hops; a run must stay under 2 min


class GeminiProvider:
    def __init__(self, model: str, api_key: str):
        if not model:
            raise ValueError("set llm.model in config.toml")
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def __repr__(self) -> str:  # never show the key
        return f"GeminiProvider(model={self.model!r})"

    __str__ = __repr__

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion:
        it = self._client.interactions.create(
            model=self.model,
            input=prompt,
            system_instruction=system,
            response_format={"type": "text", "mime_type": "application/json", "schema": schema},
            timeout=TIMEOUT_S,
        )
        usage = it.usage
        return RawCompletion(
            text=it.output_text or "",
            input_tokens=int(getattr(usage, "total_input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "total_output_tokens", 0) or 0)
            + int(getattr(usage, "total_thought_tokens", 0) or 0),
        )

    def complete_step(self, system: str, prompt: str, tools: list[ToolSpec]) -> StepReply:
        it = self._client.interactions.create(
            model=self.model,
            input=prompt,
            system_instruction=system,
            tools=[
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                }
                for t in tools
            ],  # fmt: skip
            generation_config={"tool_choice": "any"},
            store=False,
            timeout=TIMEOUT_S,
        )
        usage = it.usage
        tin = int(getattr(usage, "total_input_tokens", 0) or 0)
        tout = int(getattr(usage, "total_output_tokens", 0) or 0) + int(
            getattr(usage, "total_thought_tokens", 0) or 0
        )
        call = next(
            (s for s in (it.steps or []) if getattr(s, "type", "") == "function_call"), None
        )
        if call is None:
            raise StepError(f"{self.model} answered without calling a tool")
        args = dict(call.arguments or {})
        reason = str(args.pop("reason", "") or "")
        return StepReply(str(call.name), args, reason, tin, tout, True)
