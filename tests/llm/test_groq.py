"""ADR-030: Groq adapter, fallback between providers, and the .env reader's next-line tolerance."""

import httpx
import pytest

from ceteris.llm.fake import FakeProvider
from ceteris.llm.groq import URL, FallbackProvider, GroqProvider
from ceteris.llm.settings import _read_env_file, make_provider


def test_groq_sends_schema_and_reads_usage_without_leaking_the_key():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"] = str(req.url), req.headers["authorization"]
        seen["body"] = req.read().decode()
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"a": 1}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )

    p = GroqProvider("m", "secret-key", http=httpx.Client(transport=httpx.MockTransport(handler)))
    out = p.complete("sys", "hello", {"type": "object"})
    assert out.text == '{"a": 1}' and (out.input_tokens, out.output_tokens) == (12, 3)
    assert seen["url"] == URL and seen["auth"] == "Bearer secret-key"
    assert '"json_schema"' in seen["body"] and "secret-key" not in seen["body"]
    assert "secret-key" not in repr(p)


def test_groq_error_is_short_and_has_no_key():
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503, text="busy")))
    with pytest.raises(RuntimeError, match="503") as e:
        GroqProvider("m", "secret-key", http=http).complete("s", "p", {})
    assert "secret-key" not in str(e.value)


def test_fallback_moves_to_the_next_provider_and_records_the_model():
    class Down:
        model = "down"

        def complete(self, *a):
            raise TimeoutError("timed out")

    ok = FakeProvider(['{"x": 1}'])
    ok.model = "backup"
    fb = FallbackProvider([Down(), ok])
    assert fb.complete("s", "p", {}).text == '{"x": 1}'
    assert fb.model == "backup" and fb.switches == 1
    with pytest.raises(TimeoutError):
        FallbackProvider([Down()]).complete("s", "p", {})


def test_env_reader_accepts_a_key_pasted_on_the_next_line(tmp_path):
    f = tmp_path / ".env"
    f.write_text("# c\nGEMINI_API_KEY=abc\nGROQ_API_KEY=\ngsk_value123\nOTHER=\nnot a key line\n")
    env = _read_env_file(f)
    assert env["GEMINI_API_KEY"] == "abc" and env["GROQ_API_KEY"] == "gsk_value123"
    assert env["OTHER"] == ""  # a line with spaces is not taken as a value


def test_fallback_is_skipped_when_its_key_is_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    f = tmp_path / ".env"
    f.write_text("")
    p = make_provider("fake", "", env_path=f, fallback="groq", fallback_model="m")
    assert isinstance(p, FakeProvider)
