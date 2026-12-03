"""Download public eval datasets into a local cache and pin their SHA256.

The first download records the hash in checksums.json (committed). Every later load verifies it,
so a silently changed upstream file can't change eval results.
"""

import hashlib
import json
from pathlib import Path

import httpx

CACHE = Path.home() / ".cache" / "ceteris"
CHECKSUMS = Path(__file__).with_name("checksums.json")

SOURCES = {
    "nsw_dw.dta": "https://users.nber.org/~rdehejia/data/nsw_dw.dta",
    "cps_controls.dta": "https://users.nber.org/~rdehejia/data/cps_controls.dta",
    "psid_controls.dta": "https://users.nber.org/~rdehejia/data/psid_controls.dta",
    "hillstrom.csv": "http://www.minethatdata.com/"
    "Kevin_Hillstrom_MineThatData_E-MailAnalytics_DataMiningChallenge_2008.03.20.csv",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(name: str) -> Path:
    """Return the cached path for `name`, downloading it once. The hash must match the pinned
    value in checksums.json, checked BEFORE the file is cached (no trust-on-first-use, ADR-010).
    Hillstrom's host has no valid HTTPS certificate, so the pinned hash is what protects it."""
    sums = json.loads(CHECKSUMS.read_text())
    if name not in sums:
        raise RuntimeError(f"{name}: no pinned SHA256 in checksums.json; refusing to trust it")
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if not path.exists():
        # httpx bundles certifi, so TLS is verified even where the system Python has no CA store.
        resp = httpx.get(SOURCES[name], follow_redirects=True, timeout=60)
        resp.raise_for_status()
        if hashlib.sha256(resp.content).hexdigest() != sums[name]:
            raise RuntimeError(f"{name}: downloaded file doesn't match its pinned SHA256")
        tmp = path.with_suffix(".part")
        tmp.write_bytes(resp.content)
        tmp.rename(path)
    if _sha256(path) != sums[name]:
        raise RuntimeError(f"{name}: SHA256 mismatch; the cached file changed")
    return path


if __name__ == "__main__":
    for n in SOURCES:
        print(n, fetch(n))
