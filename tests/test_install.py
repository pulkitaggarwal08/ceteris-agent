# ruff: noqa: E501
"""Installed copies (launch roadmap P6.1, ADR-041): settings and keys found without the repository, `ceteris doctor`,
and the page without a key."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ceteris import paths
from ceteris.cli import app as cli_app

REPO = Path(__file__).resolve().parents[1]
FAKE_KEY = "AIza-test-not-a-real-key-123"


@pytest.fixture()
def installed(tmp_path, monkeypatch):
    """Behave like a wheel install: no repository, an empty ~/.ceteris, no keys in the environment."""
    monkeypatch.setattr(paths, "is_checkout", lambda: False)
    monkeypatch.setenv("CETERIS_HOME", str(tmp_path / "home"))
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "CETERIS_CONFIG", "CETERIS_ENV"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path / "home"


def test_the_packaged_defaults_match_the_repository_file():
    assert (REPO / "src/ceteris/default_config.toml").read_text() == (
        REPO / "config.toml"
    ).read_text()


def test_settings_are_found_without_the_repository(installed, monkeypatch, tmp_path):
    assert paths.config_path() == paths.PACKAGE / "default_config.toml"
    installed.mkdir(parents=True)
    (installed / "config.toml").write_text("[llm]\nprovider = 'fake'\n")
    assert paths.config_path() == installed / "config.toml"
    monkeypatch.setenv("CETERIS_CONFIG", str(tmp_path / "x.toml"))
    assert paths.config_path() == tmp_path / "x.toml"
    assert paths.runs_dir() == installed / "runs"


def test_keys_come_from_home_and_are_never_echoed(installed):
    from ceteris.llm.settings import MissingKeyError, load_api_key

    with pytest.raises(MissingKeyError, match=str(installed / ".env")):
        load_api_key("GEMINI_API_KEY")
    installed.mkdir(parents=True)
    (installed / ".env").write_text(f"GEMINI_API_KEY={FAKE_KEY}\n")
    assert load_api_key("GEMINI_API_KEY") == FAKE_KEY


def test_doctor_says_what_is_missing_and_never_prints_a_key(installed):
    r = CliRunner().invoke(cli_app, ["doctor", "--no-model"])
    # ADR-056: no key is a working setup (the person answers the drafting questions), not a problem.
    assert (
        r.exit_code == 0
        and "GEMINI_API_KEY: not set (optional)" in r.output
        and "Ready (without the AI" in r.output
        and "PROBLEM" not in r.output
    )
    assert "default_config.toml" in r.output
    installed.mkdir(parents=True, exist_ok=True)
    (installed / ".env").write_text(f"GEMINI_API_KEY={FAKE_KEY}\nGROQ_API_KEY={FAKE_KEY}x\n")
    r = CliRunner().invoke(cli_app, ["doctor", "--no-model"])
    assert r.exit_code == 0 and "Ready." in r.output and FAKE_KEY not in r.output
    assert f"set in {installed / '.env'}" in r.output


def test_the_page_without_a_key(installed):
    import ceteris.web.app as web

    c = TestClient(web.create_app(home=installed), headers={"x-ceteris": "1"})
    co = c.get("/api/agent/company").json()
    assert co["key"]["ok"] is False and co["key"]["env"] == str(installed / ".env")
    r = c.post("/api/agent", json={"question": "Did smart search increase orders?"})
    assert r.status_code == 400 and "Ask needs an AI key" in r.json()["detail"]
    opts = c.get("/api/plan/options").json()  # Plan mode works without a key
    m = next(o["metric"] for o in opts["metrics"] if o["metric"]["table"] == "orders")
    assert (
        c.post(
            "/api/plan",
            json={"request": {"metric": m, "rollout": "everyone", "effect": 0.1, "weeks": 4}},
        ).status_code
        == 200
    )
