# ruff: noqa: E501
"""Check your own launch (ADR-057): one CSV, no AI, nothing stored, and the same answer as the terminal's."""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.templates import synthetic_onboarding
from ceteris.web import check
from ceteris.web.hosted import Hosted, HostedSettings

HOST = "ceteris.test"
W = {"x-ceteris": "1"}
GOOD = {
    "change": "new_onboarding", "result": "retained_d30", "how": "targeted",
    "decided_by": ["platform", "acquisition_channel"], "traits": ["signup_week", "pre_signup_visits"],
    "known_before": True,
}  # fmt: skip


@pytest.fixture(scope="module")
def onboarding():
    df, truth = synthetic_onboarding()
    return df, df.to_csv(index=False).encode(), truth


@pytest.fixture()
def site(tmp_path):
    def no_ai():
        raise AssertionError("the AI must never be used here")

    (tmp_path / "demo").mkdir()
    s = HostedSettings(root=tmp_path / "root", public_hosts=(HOST,), https=False,
                       demo_template=tmp_path / "demo", uploads=False)  # fmt: skip
    h = Hosted(s, provider_factory=no_ai)
    return h, TestClient(h, base_url=f"http://{HOST}")


def _run(c, csv, **answers):
    body = json.dumps(GOOD | answers).encode() + b"\n" + csv
    return c.post("/api/hosted/check/run", content=body, headers=W)


def _files(h):
    return [p for p in h.s.root.rglob("*") if p.is_file()]


def test_a_targeted_launch_is_answered_near_the_truth_and_nothing_is_kept(site, onboarding, capsys):
    h, c = site
    _, csv, truth = onboarding
    cols = c.post("/api/hosted/check/columns", content=csv, headers=W).json()
    assert cols["rows"] == 6000
    assert next(x for x in cols["columns"] if x["name"] == "user_id")["usable"] is False
    out = _run(c, csv).json()
    assert (
        out["kind"] == "answer"
        and out["headline"] == "The launch raised retained d30 by 4.3 points."
    )
    assert abs(float(out["effect"].split()[0]) / 100 - truth) < 0.02
    assert "3,240 users who got it" in out["who"]
    df = onboarding[0]
    naive = df.groupby("new_onboarding").retained_d30.mean().diff().iloc[-1] * 100
    assert out["plain_comparison"] == f"{naive:+.1f} points"
    assert "add a number from before the launch" in out["doubts"]
    assert "no check would notice" in out["doubts"]
    assert _files(h) == [] and h.sessions == {}
    log = capsys.readouterr().out
    assert '"result": "answer"' in log
    for private in ("retained", "platform", "onboarding", "ios"):
        assert private not in log


def test_a_reason_outside_the_file_is_refused_without_leaking_an_estimate(site, onboarding):
    _, c = site
    out = _run(c, onboarding[1], decided_by_other="sales team's favourites").json()
    assert out["kind"] == "refused" and "sales team" in out["why"]
    assert "effect" not in out and "range" not in out and out["settle"]


def test_no_reason_or_unknown_is_refused(site, onboarding):
    _, c = site
    assert _run(c, onboarding[1], decided_by=[]).json()["kind"] == "refused"
    out = _run(c, onboarding[1], how="unknown", known_before=False).json()
    assert out["kind"] == "refused"


def test_traits_must_be_confirmed_as_known_before(site, onboarding):
    r = _run(site[1], onboarding[1], known_before=False)
    assert r.status_code == 400 and "before the launch" in r.json()["detail"]


def test_no_effect_says_so_instead_of_a_number_in_the_headline(site):
    rng = np.random.default_rng(3)
    df = pd.DataFrame({"got": rng.integers(0, 2, 800), "spend": rng.normal(50, 10, 800).round(2)})
    out = _run(site[1], df.to_csv(index=False).encode(), change="got", result="spend", how="randomized",
               decided_by=[], traits=[]).json()  # fmt: skip
    assert out["kind"] == "unclear" and out["headline"].startswith("No clear effect")


def test_a_dated_launch_uses_the_two_earlier_measurements(site):
    rng = np.random.default_rng(4)
    n = 4000
    city = rng.integers(0, 12, n)
    got = (city < 4).astype(int)
    age = rng.normal(35, 8, n).round()
    base = 20 + 0.1 * age + rng.normal(0, 2, n)
    df = pd.DataFrame({"city": [f"c{i}" for i in city], "got": got, "age": age,
                       "before2": base + rng.normal(0, 1, n), "before1": base + rng.normal(0, 1, n),
                       "after": base + 3 * got + rng.normal(0, 1, n)})  # fmt: skip
    csv = df.to_csv(index=False).encode()
    a = dict(change="got", result="after", how="staggered", decided_by=[], traits=["age"])
    assert "twice before" in _run(site[1], csv, **a).json()["detail"]
    out = _run(site[1], csv, **a, before="before1", before_that="before2", group="city").json()
    assert out["kind"] == "answer", out
    assert abs(float(out["effect"]) - 3) < 0.3


def test_empty_cells_offer_to_drop_the_rows(site, onboarding):
    df = onboarding[0].copy()
    df["platform"] = df["platform"].astype(object)
    df.loc[:9, "platform"] = None
    csv = df.to_csv(index=False).encode()
    r = _run(site[1], csv)
    assert r.status_code == 400 and r.json()["can_drop_rows"] is True
    assert _run(site[1], csv, drop_rows=True).json()["kind"] == "answer"


@pytest.mark.parametrize(
    "body, says",
    [
        (b"", "empty"),
        (b"PK\x03\x04\x00\x00\x00", "isn't a CSV"),
        (b"a\n1\n", "at least 2 columns"),
        (b"," * 2_000_000 + b"\n1", "too many columns"),
        (b"a,b\n" + b"1,2\n" * 50_001, "more than 50,000 rows"),
        (b'a,b\n"1,2\n', "Couldn't read"),
    ],
)
def test_bad_files_get_a_plain_sentence(site, body, says):
    r = site[1].post("/api/hosted/check/columns", content=body, headers=W)
    assert r.status_code == 400 and says in r.json()["detail"], r.text


def test_excel_style_text_encoding_is_read(site):
    r = site[1].post(
        "/api/hosted/check/columns", content="café,b\n1,2\n".encode("cp1252"), headers=W
    )
    assert r.json()["columns"][0]["name"] == "café"


def test_limits_and_who_may_call(site, monkeypatch):
    h, c = site
    assert c.post("/api/hosted/check/columns", content=b"a,b\n1,2\n").status_code == 403
    assert c.post("/api/hosted/check/columns", content=b"a,b\n1,2\n",
                  headers=W | {"origin": "https://evil.test"}).status_code == 403  # fmt: skip
    big = b"a,b\n" + b"1" * (check.MAX_BYTES + 1)
    assert c.post("/api/hosted/check/columns", content=big, headers=W).status_code == 413
    assert (
        c.post("/api/hosted/check/run", content=b'{"x":1}\na,b\n1,2\n', headers=W).status_code
        == 400
    )
    monkeypatch.setattr(check, "WAIT_SECONDS", 0.01)
    with h.checker.gate:
        assert (
            c.post("/api/hosted/check/columns", content=b"a,b\n1,2\n", headers=W).status_code == 503
        )
    codes = [c.post("/api/hosted/check/useful?yes=true", headers=W).status_code for _ in range(70)]
    assert codes[0] == 200 and codes[-1] == 429


def test_too_many_traits_for_the_server_is_refused_before_computing(monkeypatch, onboarding):
    monkeypatch.setattr(check, "MAX_CELLS", 1000)
    with pytest.raises(check.CheckError, match="fewer traits"):
        check.run(onboarding[0], check.Answers(**GOOD))


def test_the_made_up_example_is_counted_apart_from_a_visitors_own_file(site, onboarding, capsys):
    _, c = site
    assert _run(c, check.EXAMPLE.read_bytes()).json()["example"] is True
    assert '"example": true' in capsys.readouterr().out
    _, csv, _ = onboarding
    assert _run(c, csv + b"\n").json()["example"] is False
    assert '"example": false' in capsys.readouterr().out


def test_a_crash_never_puts_the_visitors_data_in_the_log_or_the_reply(
    site, onboarding, capsys, monkeypatch
):
    def boom(*_):
        raise ValueError("SECRET CELL")

    monkeypatch.setattr(check, "run", boom)
    r = _run(site[1], onboarding[1])
    seen = capsys.readouterr()
    assert r.status_code == 500 and "SECRET" not in r.text + seen.out + seen.err
    assert '"error": "ValueError"' in seen.out
