# ruff: noqa: E501  (plain-words lines)
"""`ceteris doctor` (launch roadmap P6.1, ADR-041): is this machine ready? Plain lines, never a key.

Checks: the Python version; which settings file is used; whether each key the settings need is present
(and where, never its value); one tiny model call; and write access to ~/.ceteris.
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass

from ceteris.paths import config_path, env_paths, home, tilde

PYTHONS = ((3, 11), (3, 13))  # pyproject: >=3.11,<3.14


@dataclass
class Check:
    name: str
    ok: bool | None  # None: skipped or optional
    text: str


def _where_settings(path) -> str:
    from ceteris.paths import PACKAGE  # noqa: PLC0415

    if path == PACKAGE / "default_config.toml":
        return "built-in defaults (default_config.toml); add ~/.ceteris/config.toml to change them"
    return tilde(path)


def _key_source(name: str) -> str:
    """Where a key is set: 'the environment' or a file path. Never the value."""
    from ceteris.llm.settings import _read_env_file  # noqa: PLC0415

    if os.environ.get(name, "").strip():
        return "the environment"
    for p in env_paths():
        if _read_env_file(p).get(name):
            return tilde(p)
    return ""


def run_checks(model_call: bool = True) -> list[Check]:
    from ceteris.config import load_config  # noqa: PLC0415
    from ceteris.llm.settings import KEY_NAMES  # noqa: PLC0415

    out: list[Check] = []
    v = sys.version_info[:2]
    ok = PYTHONS[0] <= v <= PYTHONS[1]
    out.append(
        Check("Python", ok, f"{v[0]}.{v[1]}" + ("" if ok else "; Ceteris needs 3.11 to 3.13"))
    )

    path = config_path()
    try:
        cfg = load_config(path)
        out.append(Check("Settings", True, _where_settings(path)))
    except (OSError, ValueError) as e:
        out.append(Check("Settings", False, f"{tilde(path)} can't be read ({type(e).__name__})"))
        return out

    needed = [(cfg.llm.provider, True), (cfg.llm.fallback, False)]
    has_main_key = False
    for provider, required in needed:
        if not provider or provider == "fake":
            continue
        key = KEY_NAMES.get(provider, "")
        where = _key_source(key)
        if required:
            has_main_key = bool(where)
        # ADR-056: no key is a working setup, not a problem. Ceteris asks instead of reading notes.
        out.append(Check(
            f"{key}", True if where else None,
            f"set in {where}" if where else (
                f"not set (optional). Ceteris will ask you 3 short questions instead of reading your "
                f"notes. To let it read them, add {key}=... to {tilde(home() / '.env')}" if required
                else "not set (optional: no backup model)"),
        ))  # fmt: skip

    if not model_call:
        out.append(Check("Model call", None, "skipped (--no-model)"))
    elif not has_main_key and cfg.llm.provider != "fake":
        out.append(
            Check(
                "Model call",
                None,
                "skipped: no key. Everything still works; you answer the drafting questions yourself.",
            )
        )
    else:
        out.append(_model_call(cfg))

    try:
        home().mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=home(), prefix=".doctor-") as f:
            f.write(b"ok")
        out.append(Check("Write access", True, tilde(home())))
    except OSError as e:
        out.append(
            Check("Write access", False, f"{tilde(home())} isn't writable ({type(e).__name__})")
        )
    return out


def _model_call(cfg) -> Check:
    from pydantic import BaseModel  # noqa: PLC0415

    from ceteris.llm.provider import complete_json  # noqa: PLC0415
    from ceteris.llm.settings import make_provider  # noqa: PLC0415

    class _Probe(BaseModel):
        ok: bool

    try:
        prov = make_provider(
            cfg.llm.provider,
            cfg.llm.model,
            fallback=cfg.llm.fallback,
            fallback_model=cfg.llm.fallback_model,
        )
        res = complete_json(prov, "Answer with JSON.", 'Reply {"ok": true}.', _Probe)
        return Check("Model call", True, f"{res.model} answered")
    except Exception as e:  # noqa: BLE001 - the type only: messages can carry account details
        return Check("Model call", False, f"{cfg.llm.model} didn't answer ({type(e).__name__})")


def report(checks: list[Check]) -> tuple[str, bool]:
    mark = {True: "OK     ", False: "PROBLEM", None: "-      "}
    lines = [f"{mark[c.ok]} {c.name}: {c.text}" for c in checks]
    ok = all(c.ok is not False for c in checks)
    lines.append("Ready." if ok else "Not ready: fix the PROBLEM lines above.")
    if ok and any(
        c.name.endswith("_API_KEY") and c.ok is None and "optional)." in c.text for c in checks
    ):
        lines[-1] = "Ready (without the AI: you'll answer 3 questions yourself)."
    return "\n".join(lines), ok
