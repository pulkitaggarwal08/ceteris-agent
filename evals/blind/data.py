"""Download, verify and prepare the three blind-test datasets (see PREREGISTRATION.md).

Files are cached in ~/.cache/ceteris/blind/<key>/ (outside git). Verification, per dataset:
- criteo: the SHA-256 the publisher's Hugging Face repo lists (Git LFS oid), checked first.
- lenta: scikit-uplift's published MD5, checked first; the SHA-256 is then pinned on that download.
- social_pressure: nothing published; the SHA-256 is pinned on first download (trust on first use).
Pinned values live in evals/blind/checksums.json (committed). Every load re-checks the SHA-256.
"""

import gzip
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

CACHE = Path.home() / ".cache" / "ceteris" / "blind"
PINS = Path(__file__).with_name("checksums.json")


@dataclass(frozen=True)
class Source:
    url: str
    filename: str
    published_sha256: str = ""
    published_md5: str = ""


SOURCES = {
    "criteo": Source(
        "https://huggingface.co/datasets/criteo/criteo-uplift/resolve/main/"
        "criteo-research-uplift-v2.1.csv.gz",
        "criteo-research-uplift-v2.1.csv.gz",
        published_sha256="2716e1bf0fd157a93b5bf86924d9088419dfbac2022c6cd90030220634f616dc",
    ),
    "lenta": Source(
        "https://sklift.s3.eu-west-2.amazonaws.com/lenta_dataset.csv.gz",
        "lenta_dataset.csv.gz",
        published_md5="6ab28ff0989ed8b8647f530e2e86452f",
    ),
    "social_pressure": Source(
        "https://raw.githubusercontent.com/kosukeimai/qss/"
        "152fe132d337b667887dc3d90d6826b2dd1209c6/CAUSALITY/social.csv",
        "social.csv",
    ),
}


def _hash(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(key: str) -> Path:
    import httpx  # local import: tests that only use prepare() don't need the network stack

    src = SOURCES[key]
    pins = json.loads(PINS.read_text()) if PINS.exists() else {}
    folder = CACHE / key
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / src.filename
    if not path.exists():
        part = path.with_suffix(path.suffix + ".part")
        with httpx.stream("GET", src.url, follow_redirects=True, timeout=600) as r:
            r.raise_for_status()
            with part.open("wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        sha = _hash(part, "sha256")
        expected = src.published_sha256 or pins.get(key, "")
        if expected and sha != expected:
            part.unlink()
            raise RuntimeError(f"{key}: SHA-256 {sha} doesn't match the pinned/published value")
        if src.published_md5 and _hash(part, "md5") != src.published_md5:
            part.unlink()
            raise RuntimeError(f"{key}: MD5 doesn't match scikit-uplift's published value")
        part.rename(path)
        if key not in pins:
            pins[key] = sha  # pinned on first download; the ADR says so
            PINS.write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n")
    sha = _hash(path, "sha256")
    expected = SOURCES[key].published_sha256 or pins.get(key)
    if sha != expected:
        raise RuntimeError(f"{key}: cached file's SHA-256 changed")
    return path


@dataclass
class Prepared:
    key: str
    frame: pd.DataFrame  # 25k treated + 25k control, columns: pool + "treatment" + "outcome"
    pool: list[str]
    truth: float  # difference in means on the full randomised file
    n_full: int
    n_full_treated: int
    n_complete: int
    truth_complete: float  # same, after dropping rows with missing pool values (for reference)


def seed_for(name: str) -> int:
    return int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)


def draw_driver(name: str, pool: list[str]) -> str:
    pool = sorted(pool)
    return pool[np.random.default_rng(seed_for(name)).integers(len(pool))]


PER_ARM = 25_000


def _dim(t: pd.Series, y: pd.Series) -> float:
    return float(y[t == 1].mean() - y[t == 0].mean())


def _sample_frame(key: str, df: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.default_rng(seed_for(key))
    idx = []
    for arm in (1, 0):
        rows = np.flatnonzero(df["treatment"].to_numpy() == arm)
        idx.append(rng.choice(rows, size=PER_ARM, replace=False))
    return df.iloc[np.sort(np.concatenate(idx))].reset_index(drop=True)


def prepare(key: str, raw: pd.DataFrame) -> Prepared:
    """Apply the pre-registered arm filter, pool rule, truth and frame sampling to a raw table."""
    if key == "criteo":
        df = raw.rename(columns={"visit": "outcome"})
        pool = [f"f{i}" for i in range(12)]
    elif key == "social_pressure":
        df = raw.loc[raw["messages"].isin(["Neighbors", "Control"])].copy()
        df["treatment"] = (df["messages"] == "Neighbors").astype(int)
        df = df.rename(columns={"primary2006": "outcome"})
        pool = ["hhsize", "primary2004", "sex", "yearofbirth"]
    elif key == "lenta":
        df = raw.copy()
        df["treatment"] = (df["group"] == "test").astype(int)
        df = df.rename(columns={"response_att": "outcome"})
        cand = [c for c in raw.columns if c not in ("group", "response_att", "CardHolder")]
        pool = [c for c in cand if df[c].isna().mean() <= 0.05 and df[c].nunique() >= 2]
    else:
        raise KeyError(key)
    df = df.loc[:, [*pool, "treatment", "outcome"]]
    truth = _dim(df["treatment"], df["outcome"])
    complete = df.dropna()
    frame = _sample_frame(key, complete)
    return Prepared(
        key=key,
        frame=frame,
        pool=sorted(pool),
        truth=truth,
        n_full=len(df),
        n_full_treated=int(df["treatment"].sum()),
        n_complete=len(complete),
        truth_complete=_dim(complete["treatment"], complete["outcome"]),
    )


def load_raw(key: str) -> pd.DataFrame:
    path = fetch(key)
    if key == "criteo":
        # 14M rows: float32 features keep memory under ~1 GB; exposure and conversion not read.
        cols = [f"f{i}" for i in range(12)] + ["treatment", "visit"]
        dtypes = {c: "float32" for c in cols[:12]} | {"treatment": "int8", "visit": "int8"}
        with gzip.open(path, "rt") as f:
            return pd.read_csv(f, usecols=cols, dtype=dtypes)
    return pd.read_csv(path)


def load(key: str) -> Prepared:
    return prepare(key, load_raw(key))
