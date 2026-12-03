# ruff: noqa: E501
"""Documents and group figures for the recorded examples (ADR-050), from the same made-up shop the runs used.
Run after changing the recordings: uv run python scripts/build_replay_extras.py"""

import json
import re
import tempfile
from pathlib import Path

from ceteris.agent.tools import Company
from ceteris.demo_company.enterprise import add_enterprise_sources
from ceteris.demo_company.generate import DEV, build
from ceteris.web import shop

SITE = Path(__file__).resolve().parents[1] / "src" / "ceteris" / "web" / "site"


def main() -> None:
    data = json.loads((SITE / "replay-data.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        build(DEV, Path(t))
        add_enterprise_sources(DEV, Path(t))
        co = Company(Path(t))
        ids = {r["source"] for r in data["runs"]}
        for r in data["runs"]:
            for s in r["steps"]:
                ids |= set(re.findall(r"^- (\S+): ", s["obs"], flags=re.M))
                ids |= set(re.findall(r'"(?:doc_id|source|evidence_source)": "([^"]+)"', s["args"]))
                ids |= {f"flag:{x}" for x in re.findall(r'"feature": "([^"]+)"', s["args"])}
        docs = {i: d for i in sorted(ids) if (d := shop.item(co, i))}
        with co.db._connect() as con:
            arms = con.execute(
                "select variation, count(*), avg(exists(select 1 from orders o where o.user_id = f.user_id and "
                "order_date >= '2026-05-04' and order_date < '2026-06-01')) from flag_exposures f "
                "where feature_key = 'checkout_redesign' group by 1 order by 1"
            ).fetchall()
        out = {
            "docs": docs,
            "searched": len(co.docs),
            "groups": {
                "random_ab": [{"arm": a, "n": n, "per100": round(m * 100, 1)} for a, n, m in arms]
            },
            "claims": {
                {
                    "smart_search": "targeted_overlap",
                    "winback": "hidden_driver",
                    "checkout": "random_ab",
                }[x["key"]]: x
                for x in shop.traps(co)
            },
        }
    (SITE / "replay-extras.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(docs)} documents", out["groups"])


if __name__ == "__main__":
    main()
