"""T1 smoke tests: the package imports, config loads, the CLI runs, and secrets stay out of git."""

import subprocess
from pathlib import Path

from typer.testing import CliRunner

import ceteris
from ceteris.cli import app
from ceteris.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def test_package_has_version():
    assert ceteris.__version__ == "0.1.0"


def test_config_loads_defaults_from_repo():
    cfg = load_config(ROOT / "config.toml")
    assert cfg.llm.provider == "gemini" and cfg.llm.model
    assert not hasattr(cfg, "checks")  # thresholds are fixed in code, not config (ADR-010)
    assert not hasattr(cfg, "aipw")


def test_config_rejects_unknown_provider(tmp_path):
    bad = tmp_path / "config.toml"
    bad.write_text('[llm]\nprovider = "gpt"\nmodel = ""\n')
    try:
        load_config(bad)
    except ValueError:
        return
    raise AssertionError("an unknown provider must be rejected")


def test_cli_version_command():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_env_file_is_gitignored():
    out = subprocess.run(["git", "check-ignore", ".env"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, ".env must be ignored by git"
