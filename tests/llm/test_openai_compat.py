# ruff: noqa: E501  (API documentation citations and prompt text)
"""ADR-035: native tool calls through the OpenAI-compatible provider (Groq preset), no network."""

import json

import httpx
import pytest

from ceteris.llm.openai_compat import OpenAICompatProvider
from ceteris.llm.provider import StepError, ToolSpec

TOOLS = [
    ToolSpec(
        "read_doc",
        "Read one document.",
        {"type": "object", "properties": {"doc_id": {"type": "string"}}},
    )
]


def provider(handler, waits):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatProvider(
        "m", "secret-key", "https://x.test/v1", name="Test", http=http, sleep=waits.append
    )


def reply(args: dict | None):
    msg = {"role": "assistant", "content": None}
    if args is not None:
        msg["tool_calls"] = [{"id": "c1", "type": "function",
                              "function": {"name": "read_doc", "arguments": json.dumps(args)}}]  # fmt: skip
    return {"choices": [{"message": msg}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}


def test_a_native_tool_call_becomes_a_step_and_the_request_offers_only_the_given_tools():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(
            200, json=reply({"reason": "need the ticket", "doc_id": "ticket-118"})
        )

    step = provider(handler, []).complete_step("sys", "prompt", TOOLS)
    assert (step.tool, step.arguments, step.reason, step.native) == (
        "read_doc",
        {"doc_id": "ticket-118"},
        "need the ticket",
        True,
    )
    body = seen[0]
    assert [t["function"]["name"] for t in body["tools"]] == ["read_doc"] and body[
        "tool_choice"
    ] == "required"
    assert "secret-key" not in json.dumps(body)


def test_a_rate_limit_waits_the_seconds_the_server_asks_for():
    calls, waits = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, text="slow down")
        return httpx.Response(200, json=reply({"doc_id": "x"}))

    assert provider(handler, waits).complete_step("s", "p", TOOLS).tool == "read_doc"
    assert waits == [2.0] and len(calls) == 2


def test_no_tool_call_is_an_error_and_errors_never_show_the_key():
    with pytest.raises(StepError):
        provider(lambda r: httpx.Response(200, json=reply(None)), []).complete_step("s", "p", TOOLS)
    with pytest.raises(RuntimeError) as e:
        provider(lambda r: httpx.Response(500, text="boom"), []).complete_step("s", "p", TOOLS)
    assert "secret-key" not in str(e.value)


def test_a_tool_the_model_was_not_offered_is_its_own_error():
    from ceteris.llm.provider import OffStageToolError

    body = '{"error":{"message":"Tool call validation failed: attempted to call tool \'search_docs\' which was not in request.tools"}}'
    with pytest.raises(OffStageToolError) as e:
        provider(lambda r: httpx.Response(400, text=body), []).complete_step("s", "p", TOOLS)
    assert e.value.tool == "search_docs"


def test_error_messages_mask_the_account_id():
    body = '{"error":{"message":"Rate limit reached in organization `org_01abcdef0123456789` service tier"}}'
    with pytest.raises(RuntimeError) as e:
        provider(lambda r: httpx.Response(500, text=body), []).complete_step("s", "p", TOOLS)
    assert "org_01abcdef" not in str(e.value) and "org_[masked]" in str(e.value)
