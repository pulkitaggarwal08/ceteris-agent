"""Handoff T5: the agent eval refuses to run on uncommitted code or over existing results."""

import pytest

from evals.agent import run as harness


def test_refuses_when_output_exists(tmp_path, monkeypatch):
    out = tmp_path / "agent-x.jsonl"
    out.write_text("{}\n")
    monkeypatch.setattr(harness.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": ""})())
    with pytest.raises(SystemExit, match="never overwritten"):
        harness.guard(out)


def test_refuses_with_uncommitted_code(tmp_path, monkeypatch):
    monkeypatch.setattr(
        harness.subprocess,
        "run",
        lambda *a, **k: type("R", (), {"stdout": " M src/ceteris/core.py"})(),
    )
    with pytest.raises(SystemExit, match="uncommitted"):
        harness.guard(tmp_path / "new.jsonl")


def test_returns_the_commit_when_clean(tmp_path, monkeypatch):
    calls = iter(["", "abc123\n"])
    monkeypatch.setattr(
        harness.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": next(calls)})()
    )
    assert harness.guard(tmp_path / "new.jsonl") == "abc123"
