"""Where Ceteris finds its settings, keys and run traces (launch roadmap P6.1, ADR-041).

The same code runs from a checkout of the repository and from an installed wheel, where there is no
repository root. In order of preference:
- settings (config.toml): $CETERIS_CONFIG; the repository's config.toml in a checkout;
  ~/.ceteris/config.toml; else the defaults shipped inside the package (default_config.toml, kept
  identical to the repository's file by a test);
- keys (.env): environment variables always win; then $CETERIS_ENV; the repository's .env in a
  checkout; ~/.ceteris/.env;
- run traces: the repository's ceteris-runs/ (checkout), else ~/.ceteris/runs.
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]  # src/ceteris -> the repository, when this is a checkout


def home() -> Path:
    return Path(os.environ.get("CETERIS_HOME") or Path.home() / ".ceteris")


def is_checkout() -> bool:
    return (REPO / "pyproject.toml").exists() and (REPO / "src" / "ceteris").is_dir()


def config_path() -> Path:
    if os.environ.get("CETERIS_CONFIG"):
        return Path(os.environ["CETERIS_CONFIG"])
    for p in ([REPO / "config.toml"] if is_checkout() else []) + [home() / "config.toml"]:
        if p.exists():
            return p
    return PACKAGE / "default_config.toml"


def env_paths() -> list[Path]:
    out = [Path(os.environ["CETERIS_ENV"])] if os.environ.get("CETERIS_ENV") else []
    if is_checkout():
        out.append(REPO / ".env")
    out.append(home() / ".env")
    return out


def runs_dir() -> Path:
    return REPO / "ceteris-runs" if is_checkout() else home() / "runs"


def tilde(p) -> str:
    """A path as people write it: ~/... under the home folder, so a shared screenshot or video
    doesn't show the account name (ADR-056)."""
    import os

    s, h = str(p), str(Path.home())
    return "~" + s[len(h) :] if s == h or s.startswith(h + os.sep) else s
