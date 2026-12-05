"""No AI key (ADR-056): Ceteris still works; the person answers the drafting questions.

Every call raises NoKeyError straight away, so each drafting step falls through to the person's
checkpoint, exactly like a failed call does. Nothing is sent anywhere.
"""

from ceteris.llm.provider import RawCompletion


class NoKeyError(RuntimeError):
    pass


class NoKeyProvider:
    model = None
    available = False

    def complete(self, system: str, prompt: str, schema: dict) -> RawCompletion:
        raise NoKeyError("no AI key is set")
