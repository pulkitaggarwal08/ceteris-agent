"""The real start command, set up as in the image: the server has a tenth of a CPU (ADR-059)."""

import json
import os
import subprocess
import sys

from ceteris.web.check_api import Checker
from ceteris.web.hosted import build_demo_template

CODE = """
import sys, uvicorn
from ceteris.web.check_api import Checker
Checker.warm = lambda self: None  # it loads them later, on its own thread
def run(app, **kw):
    print("heavy:", sorted(m for m in ("pandas", "scipy", "sklearn") if m in sys.modules))
uvicorn.run = run
sys.argv = ["ceteris", "serve", "--hosted"]
from ceteris.cli import app
app()
"""


def test_the_hosted_site_answers_before_loading_the_statistics_packages(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CETERIS_")}
    build_demo_template(tmp_path / "shop")  # the image builds it ahead of time
    env |= {
        "CETERIS_HOSTED_HOSTS": "example.test",
        "CETERIS_HOSTED_ROOT": str(tmp_path / "root"),
        "CETERIS_HOSTED_DEMO_TEMPLATE": str(tmp_path / "shop"),
    }
    out = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True, text=True)
    assert "heavy: []" in out.stdout, out.stdout + out.stderr


def test_examples_worked_out_beforehand_are_the_same_answers(tmp_path):
    fresh = Checker(quiet=True)
    fresh.prepare(tmp_path / "examples.json")
    loaded = Checker(quiet=True, prepared=tmp_path / "examples.json")
    assert set(loaded.ready) == {f"{k} {n}" for k in ("columns", "run") for n in fresh.examples}
    assert json.dumps(loaded.ready) == json.dumps(fresh.ready)
    for name, e in loaded.examples.items():
        head = json.dumps(e["answers"]).encode()
        assert (
            loaded._ready_answer(name, head)["headline"] == fresh.ready[f"run {name}"]["headline"]
        )
