"""Per-run JSON trace (ADR-001, ADR-011): each step's inputs, outputs, model, tokens, cost, time.

Never stores data rows: a dataset appears as its SHA-256 and shape. Long texts (notes, prompts) are
stored as SHA-256 and length, so a trace can be shared without leaking a team's notes.
"""

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

LONG_TEXT = 2_000  # characters; longer strings are stored as a hash


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def dataset_fingerprint(df: pd.DataFrame) -> dict:
    digest = hashlib.sha256(
        pd.util.hash_pandas_object(df, index=False).values.tobytes()
    ).hexdigest()
    return {"sha256": digest, "rows": len(df), "columns": [str(c) for c in df.columns]}


def _safe(x: Any) -> Any:
    if isinstance(x, str):
        return x if len(x) <= LONG_TEXT else {"sha256": sha256_text(x), "chars": len(x)}
    if isinstance(x, dict):
        return {str(k): _safe(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_safe(v) for v in x]
    if isinstance(x, float | int | bool) or x is None:
        return x
    if hasattr(x, "model_dump"):
        return _safe(x.model_dump(mode="json"))
    if isinstance(x, pd.DataFrame):
        raise TypeError("a DataFrame must not go into a trace; use dataset_fingerprint")
    return str(x)


@dataclass
class Trace:
    price_in: float = 0.0  # USD per 1M input tokens
    price_out: float = 0.0  # USD per 1M output tokens (thinking included)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    started: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    steps: list[dict] = field(default_factory=list)
    _t0: float = field(default_factory=time.time)

    def step(
        self,
        name: str,
        inputs: dict | None = None,
        outputs: Any = None,
        *,
        seconds: float = 0.0,
        model: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        note: str = "",
    ) -> None:
        cost = (input_tokens * self.price_in + output_tokens * self.price_out) / 1e6
        self.steps.append(
            {
                "step": name,
                "inputs": _safe(inputs or {}),
                "outputs": _safe(outputs),
                "seconds": round(seconds, 2),
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": round(cost, 6),
                "note": note,
            }
        )

    @property
    def tokens(self) -> tuple[int, int]:
        return (
            sum(s["input_tokens"] for s in self.steps),
            sum(s["output_tokens"] for s in self.steps),
        )

    @property
    def cost_usd(self) -> float:
        return round(sum(s["cost_usd"] for s in self.steps), 6)

    @property
    def seconds(self) -> float:
        return round(time.time() - self._t0, 2)

    def to_dict(self) -> dict:
        tin, tout = self.tokens
        return {
            "run_id": self.run_id,
            "started": self.started,
            "seconds": self.seconds,
            "input_tokens": tin,
            "output_tokens": tout,
            "cost_usd": self.cost_usd,
            "prices_usd_per_mtok": {"input": self.price_in, "output": self.price_out},
            "steps": self.steps,
        }

    def write(self, folder: Path | str) -> Path:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = self.started.replace(":", "").replace("-", "")[:15]
        path = folder / f"{stamp}-{self.run_id}.json"
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n")
        return path
