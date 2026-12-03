"""A scripted provider for tests: returns queued responses and records every call."""

from ceteris.llm.provider import RawCompletion


class FakeProvider:
    model = "fake"

    def __init__(self, responses: list[str] | None = None, tokens: tuple[int, int] = (0, 0)):
        self._responses = list(responses or [])
        self._tokens = tokens
        self.calls: list[dict] = []

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if not self._responses:
            raise RuntimeError("FakeProvider has no scripted responses left")
        return RawCompletion(self._responses.pop(0), *self._tokens)
