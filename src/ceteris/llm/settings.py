"""Load API keys from the environment or the gitignored .env file, and build the provider.

Keys are never logged, printed, or put in error messages.
"""

import os
from pathlib import Path

from ceteris.llm.fake import FakeProvider

ROOT = Path(__file__).resolve().parents[3]  # the repository, in a checkout (kept for older callers)
KEY_NAMES = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY", "groq": "GROQ_API_KEY"}


class MissingKeyError(RuntimeError):
    pass


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    pending = ""  # a NAME= line with nothing after it: the value may be on the next line
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            if pending and " " not in line:  # a key pasted on the line below its name
                out[pending] = line.strip("\"'").strip()
            pending = ""
            continue
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip().strip("\"'").strip()
        out[name] = value
        pending = "" if value else name
    return out


def load_api_key(name: str, env_path: Path | None = None) -> str:
    """The environment first, then the .env files in order (P6.1: an installed copy reads
    ~/.ceteris/.env). The value is never printed."""
    from ceteris.paths import env_paths, home  # noqa: PLC0415

    value = os.environ.get(name, "").strip()
    for p in [env_path] if env_path else env_paths():
        value = value or _read_env_file(p).get(name, "")
    if not value:
        raise MissingKeyError(
            f"{name} is not set; add a line {name}=... to {home() / '.env'} (see .env.example)"
        )
    return value


def make_provider(
    provider: str,
    model: str,
    env_path: Path | None = None,
    fallback: str = "",
    fallback_model: str = "",
):
    """`fallback` names a second provider used when a call to the first fails (ADR-030). It is
    skipped silently if its key isn't set."""
    first = _one(provider, model, env_path)
    if not fallback or fallback == provider:
        return first
    try:
        second = _one(fallback, fallback_model, env_path)
    except MissingKeyError:
        return first
    from ceteris.llm.groq import FallbackProvider

    return FallbackProvider([first, second])


def _one(provider: str, model: str, env_path: Path | None = None):
    if provider == "fake":
        return FakeProvider()
    if provider == "groq":
        from ceteris.llm.groq import GroqProvider

        return GroqProvider(model, load_api_key(KEY_NAMES["groq"], env_path))
    if provider == "gemini":
        from ceteris.llm.gemini import GeminiProvider

        return GeminiProvider(model, load_api_key(KEY_NAMES["gemini"], env_path))
    raise ValueError(f"provider '{provider}' is not implemented yet")
