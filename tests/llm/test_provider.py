"""T8: the LLM layer returns validated typed objects, retries once on bad output, and never
needs the network in unit tests."""

import pytest
from pydantic import BaseModel

from ceteris.llm.fake import FakeProvider
from ceteris.llm.provider import (
    MAX_PROMPT_CHARS,
    LLMOutputError,
    PromptTooLargeError,
    complete_json,
)
from ceteris.llm.settings import MissingKeyError, load_api_key, make_provider


class Answer(BaseModel):
    treatment: str
    outcome: str


def test_valid_json_is_parsed_into_the_schema():
    fake = FakeProvider(['{"treatment": "email", "outcome": "visit"}'])
    res = complete_json(fake, system="s", prompt="p", schema=Answer)
    assert res.value == Answer(treatment="email", outcome="visit")
    assert res.attempts == 1


def test_invalid_output_is_retried_once_with_the_error():
    fake = FakeProvider(['{"treatment": "email"}', '{"treatment": "email", "outcome": "visit"}'])
    res = complete_json(fake, system="s", prompt="p", schema=Answer)
    assert res.attempts == 2
    assert "outcome" in fake.calls[1]["prompt"]  # the validation error is fed back


def test_gives_up_after_the_retry():
    fake = FakeProvider(["not json", "still not json"])
    with pytest.raises(LLMOutputError):
        complete_json(fake, system="s", prompt="p", schema=Answer)


def test_oversized_prompt_is_refused_before_any_call():
    fake = FakeProvider([])
    with pytest.raises(PromptTooLargeError):
        complete_json(fake, system="s", prompt="x" * (MAX_PROMPT_CHARS + 1), schema=Answer)
    assert fake.calls == []


def test_token_usage_is_summed_across_attempts():
    fake = FakeProvider(["bad", '{"treatment": "a", "outcome": "b"}'], tokens=(10, 5))
    res = complete_json(fake, system="s", prompt="p", schema=Answer)
    assert (res.input_tokens, res.output_tokens) == (20, 10)


def test_load_api_key_reads_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text('# comment\nGEMINI_API_KEY= "abc123" \nOTHER=\n')
    assert load_api_key("GEMINI_API_KEY", env) == "abc123"


def test_missing_key_gives_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=\n")
    with pytest.raises(MissingKeyError, match="GEMINI_API_KEY"):
        load_api_key("GEMINI_API_KEY", tmp_path / ".env")


def test_error_message_never_contains_the_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=secret-value-xyz\n")
    key = load_api_key("GEMINI_API_KEY", tmp_path / ".env")
    p = make_provider("gemini", "gemini-3.8-flash", env_path=tmp_path / ".env")
    assert key not in repr(p) and key not in str(p)


def test_make_provider_fake():
    assert isinstance(make_provider("fake", ""), FakeProvider)
