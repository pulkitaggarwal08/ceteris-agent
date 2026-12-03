#!/usr/bin/env bash
# "Fresh machine" check (launch roadmap P5.3): build the wheel, install it into a brand-new virtual
# environment outside the repository, and run the example from there. Nothing is imported from the
# source tree. No API key is needed.
#
# Usage: scripts/fresh_machine.sh            (uses uv's local cache only: --offline)
#        ONLINE=1 scripts/fresh_machine.sh   (lets uv download missing packages from PyPI)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
OFFLINE="--offline"
[ "${ONLINE:-0}" = "1" ] && OFFLINE=""

echo "== build the wheel"
uv build --wheel --out-dir "$TMP/dist" "$ROOT" >/dev/null
ls "$TMP"/dist/*.whl

echo "== new environment: the locked dependency versions, then the wheel (no source tree)"
PY_VERSION="$("$ROOT/.venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 3.12)"
uv venv "$TMP/venv" --python "$PY_VERSION" >/dev/null
uv export --project "$ROOT" --frozen --no-dev --no-hashes --no-emit-project --format requirements-txt > "$TMP/requirements.txt"
uv pip install --python "$TMP/venv/bin/python" $OFFLINE -r "$TMP/requirements.txt" >/dev/null
uv pip install --python "$TMP/venv/bin/python" $OFFLINE --no-deps "$TMP"/dist/*.whl >/dev/null
BIN="$TMP/venv/bin"

cd "$TMP"  # not the repository
export HOME="$TMP/home"  # a clean ~/.ceteris and ~/.cache
mkdir -p "$HOME"

echo "== ceteris version"
"$BIN/ceteris" version

echo "== ceteris doctor (no key on a fresh machine: it must say so plainly and exit 1)"
set +e
"$BIN/ceteris" doctor --no-model
[ $? -eq 1 ] || { echo "doctor should report the missing key"; exit 1; }
set -e

echo "== ceteris example, init"
"$BIN/ceteris" example ex >/dev/null
"$BIN/ceteris" init ws --csv ex/csv --docs ex/notes --flags ex/flags.json --dictionary ex/dictionary.json | tail -2

echo "== the web app serves its page, script and a plan, with no key"
"$BIN/python" - <<'PY'
from pathlib import Path
from fastapi.testclient import TestClient
import ceteris.web.app as web
web.ALLOWED_HOSTS.append("testserver")  # the test client's host, for this check only
c = TestClient(web.create_app(company_dir=Path("ws").resolve()), headers={"x-ceteris": "1"})
co = c.get("/api/agent/company").json()
assert co["key"]["ok"] is False, "no key here: Ask must explain how to add one"
assert c.get("/").status_code == 200, "index.html missing from the wheel"
assert "stepSentence" in c.get("/static/app.js").text, "app.js missing from the wheel"
opts = c.get("/api/plan/options").json()
m = next(o["metric"] for o in opts["metrics"] if o["metric"]["table"] == "orders")
r = c.post("/api/plan", json={"request": {"metric": m, "rollout": "share", "effect": 0.1, "weeks": 4}})
assert r.status_code == 200, r.text
print("plan:", r.json()["answerable"], "|", r.json()["holdout"][:80])
from ceteris.agent.loop import STAGES  # the prompts ship in the wheel
from importlib.resources import files
assert (files("ceteris") / "prompts" / "agent_table.md").is_file(), "prompts missing from the wheel"
print("prompts, static files and plan mode: OK")
PY
echo "== fresh machine check passed"
