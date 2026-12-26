# ruff: noqa: E501  (rows of the made-up file)
"""Check a running copy of the website from outside: python deploy/render/check_site.py https://ceteris.onrender.com

Opens the pages, runs both examples and one made-up file near the size limit, and times each. Standard library only.
The big file counts as one person's own file in the site's log. Exits with 1 if anything is wrong.
"""

import json
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parents[2] / "src/ceteris/web/site"
PAGES = ["/", "/check", "/how-to-use.html", "/faq.html", "/download.html", "/privacy.html", "/app"]


def ask(url: str, body: bytes | None = None) -> tuple[int, bytes, float]:
    req = urllib.request.Request(url, body, {"X-Ceteris": "1"})
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, r.read(), time.time() - start
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.time() - start


def big_file(rows: int = 49_000) -> bytes:
    """Close to 5 MB. Bigger customers got it more often and spend more anyway; the launch adds 4."""
    r = random.Random(4)
    out = [
        "customer_id,got_it,spend,spend_before,plan,country,seats,visits,tickets,signup,channel,note"
    ]
    for i in range(rows):
        seats = r.randint(1, 40)
        got = r.random() < 0.2 + seats / 80
        before = 20 + seats + r.gauss(0, 8)
        out.append(
            f"c{i:07},{int(got)},{before + 4 * got + r.gauss(0, 6):.2f},{before:.2f},{r.choice(['free', 'pro', 'team'])},"
            f"{r.choice(['IN', 'US', 'DE', 'BR', 'FR'])},{seats},{r.randint(0, 90)},{r.randint(0, 9)},"
            f"202{r.randint(1, 5)}-0{r.randint(1, 9)}-1{r.randint(0, 9)},{r.choice(['ads', 'search', 'friend'])},{'x' * 20}"
        )
    return "\n".join(out).encode()


def main(base: str) -> int:
    base, bad = base.rstrip("/"), 0

    def say(ok: bool, what: str, seconds: float) -> None:
        nonlocal bad
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {seconds:6.2f} s  {what}", flush=True)

    status, _, t = ask(base + "/healthz")
    say(status == 200, f"first reply, including any wake-up: {status}", t)

    def run(name: str, answers: dict, csv: bytes, expect: str, within: float = 180) -> None:
        status, body, t = ask(base + "/check/columns", csv)
        say(status == 200, f"{name}: file opened: {status}", t)
        status, body, t = ask(base + "/check/run", json.dumps(answers).encode() + b"\n" + csv)
        got = json.loads(body) if body[:1] == b"{" else {}
        words = got.get("headline") or got.get("detail") or str(body[:80])
        say(status == 200 and expect in words and t < within, f"{name}: {status} {words}", t)

    examples = json.loads((SITE / "examples.json").read_text())
    for name, expect in (("picked", "5.7 points"), ("everybody", "about 10%")):
        e = examples[name]
        run(f"example {name}", e["answers"], (SITE / e["file"]).read_bytes(), expect, within=5)
    big = big_file()
    traits = ["seats", "spend_before", "plan", "country", "channel"]
    answers = {"how": "targeted", "change": "got_it", "got_it": "1", "result": "spend", "decided_by": ["seats"],
               "traits": traits, "known_before": True}  # fmt: skip
    run(f"big file, {len(big) / 1048576:.1f} MB", answers, big, "raised spend by")
    for p in PAGES:
        status, _, t = ask(base + p)
        say(status == 200, f"{p}: {status}", t)
    status, _, t = ask(base + "/no-such-page")
    say(status == 404, f"a wrong address: {status}", t)
    print("Everything works." if not bad else f"{bad} problem(s).")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:10000"))
