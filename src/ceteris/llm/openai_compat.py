# ruff: noqa: E501  (API documentation citations and prompt text)
"""OpenAI-compatible chat providers (ADR-030, ADR-035): any server speaking the chat-completions API, via
httpx. Groq is a preset (open-weight models). Local servers are out of scope (owner, 15 Nov 2026).

Structured output checked against console.groq.com/docs/structured-outputs on 14 Nov 2026:
`response_format = {"type": "json_schema", "json_schema": {"name", "strict", "schema"}}`; best-effort
(`strict: false`) because the schemas have optional fields, and `complete_json` validates and retries.

Tool calling checked against console.groq.com/docs/tool-use on 15 Nov 2026: `tools = [{"type": "function",
"function": {"name", "description", "parameters"}}]`; the reply's `choices[0].message.tool_calls[i]` has
`function.name` and `function.arguments` (a JSON string). `tool_choice = "required"` asks for a call.
A 429 is retried after the seconds in the server's `retry-after` header (capped), twice at most.
"""

import json
import re
import time

import httpx

from ceteris.llm.provider import OffStageToolError, RawCompletion, StepError, StepReply, ToolSpec

PRESETS = {"groq": "https://api.groq.com/openai/v1"}
TIMEOUT_S = 60.0
MAX_RETRY_WAIT_S = 30.0
NO_NATIVE_TOOLS = (
    "\n\nReply with exactly one JSON object that matches the schema, as plain message content. "
    "Do not call functions or tools: there are none."
)


class OpenAICompatProvider:
    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str,
        name: str = "openai-compatible",
        http: httpx.Client | None = None,
        sleep=time.sleep,
    ):
        if not model:
            raise ValueError(f"set the {name} model in config.toml")
        self.model = model
        self.name = name
        self._key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._http = http or httpx.Client(timeout=TIMEOUT_S)
        self._sleep = sleep

    def __repr__(self) -> str:  # never show the key
        return f"OpenAICompatProvider(name={self.name!r}, model={self.model!r})"

    __str__ = __repr__

    def _post(self, body: dict) -> dict:
        for attempt in range(3):
            r = self._http.post(
                self._url, json=body, headers={"Authorization": f"Bearer {self._key}"}
            )
            if r.status_code == 429 and attempt < 2:
                try:
                    wait = float(r.headers.get("retry-after", "5"))
                except ValueError:
                    wait = 5.0
                self._sleep(min(max(wait, 0.5), MAX_RETRY_WAIT_S))
                continue
            if r.status_code == 400 and "which was not in request" in r.text:
                # The model called a tool it wasn't offered; the server refused it (seen live 15 Nov).
                m = re.search(r"call tool '([^']+)'", r.text)
                raise OffStageToolError(m.group(1) if m else "unknown")
            if r.status_code != 200:
                # The body may echo the request; keep it short and never include headers.
                text = re.sub(r"org_[A-Za-z0-9]+", "org_[masked]", r.text[:200])  # account ids
                raise RuntimeError(f"{self.name} returned {r.status_code}: {text}")
            return r.json()
        raise RuntimeError(f"{self.name} kept returning 429 (rate limit)")

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion:
        data = self._post(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system + NO_NATIVE_TOOLS},
                    {"role": "user", "content": prompt},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "reply", "strict": False, "schema": schema},
                },
                "temperature": 0,
            }
        )
        usage = data.get("usage") or {}
        return RawCompletion(
            text=(data["choices"][0]["message"].get("content") or ""),
            input_tokens=int(usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage.get("completion_tokens", 0) or 0),
        )

    def complete_step(self, system: str, prompt: str, tools: list[ToolSpec]) -> StepReply:
        data = self._post(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters,
                        },
                    }
                    for t in tools
                ],  # fmt: skip
                "tool_choice": "required",
                "temperature": 0,
            }
        )
        usage = data.get("usage") or {}
        msg = data["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            raise StepError(f"{self.model} answered without calling a tool")
        fn = calls[0].get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError as e:
            raise StepError(f"{self.model} sent arguments that aren't JSON") from e
        if not isinstance(args, dict):
            raise StepError(f"{self.model} sent arguments that aren't an object")
        reason = str(args.pop("reason", "") or msg.get("content") or "")
        return StepReply(
            str(fn.get("name", "")),
            args,
            reason[:400],
            int(usage.get("prompt_tokens", 0) or 0),
            int(usage.get("completion_tokens", 0) or 0),
            True,
        )


def groq(model: str, api_key: str, http: httpx.Client | None = None) -> OpenAICompatProvider:
    return OpenAICompatProvider(model, api_key, PRESETS["groq"], name="Groq", http=http)
