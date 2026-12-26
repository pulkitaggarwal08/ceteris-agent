# ruff: noqa: E501
"""Check your own launch (ADR-057): one CSV, no AI, nothing stored, and the same answer as the terminal's."""

import json
import re
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.templates import synthetic_onboarding
from ceteris.web import check
from ceteris.web.check_api import MAX_BYTES, SITE
from ceteris.web.hosted import Hosted, HostedSettings
from ceteris.web.limits import CheckError
from ceteris.web.reading import read_table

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
    return c.post("/check/run", content=body, headers=W)


def _files(h):
    return [p for p in h.s.root.rglob("*") if p.is_file()]


def test_a_targeted_launch_is_answered_near_the_truth_and_nothing_is_kept(site, onboarding, capsys):
    h, c = site
    _, csv, truth = onboarding
    cols = c.post("/check/columns", content=csv, headers=W).json()
    assert cols["rows"] == 6000
    assert next(x for x in cols["columns"] if x["name"] == "user_id")["usable"] is False
    out = _run(c, csv).json()
    assert (
        out["kind"] == "answer"
        and out["headline"] == "The launch raised retained d30 by 4.1 points."
    )
    assert abs(float(out["effect"].split()[0]) / 100 - truth) < 0.02
    assert "3,240 users who got it" in out["who"]
    df = onboarding[0]
    naive = df.groupby("new_onboarding").retained_d30.mean().diff().iloc[-1] * 100
    assert out["plain_comparison"] == f"{naive:+.1f} points"
    assert "add a number from before the launch" in out["doubts"]
    assert "no check would notice" in out["rests_on"]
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
    r = site[1].post("/check/columns", content=body, headers=W)
    assert r.status_code == 400 and says in r.json()["detail"], r.text


def test_excel_style_text_encoding_is_read(site):
    r = site[1].post("/check/columns", content="café,b\n1,2\n".encode("cp1252"), headers=W)
    assert r.json()["columns"][0]["name"] == "café"


def test_limits_and_who_may_call(site):
    h, c = site
    assert c.post("/check/columns", content=b"a,b\n1,2\n").status_code == 403
    assert c.post("/check/columns", content=b"a,b\n1,2\n",
                  headers=W | {"origin": "https://evil.test"}).status_code == 403  # fmt: skip
    big = b"a,b\n" + b"1" * (MAX_BYTES + 1)
    assert c.post("/check/columns", content=big, headers=W).status_code == 413
    assert c.post("/check/run", content=b'{"x":1}\na,b\n1,2\n', headers=W).status_code == 400
    h.checker.inside.update("wxyz")
    r = c.post("/check/columns", content=b"a,b\n1,2\n", headers=W)
    assert r.status_code == 503 and r.headers["retry-after"]
    h.checker.inside.clear()
    assert c.post("/check/columns", content=b"a,b\n1,2\n", headers=W).status_code == 200
    assert not h.checker.inside and not h.checker.arriving
    codes = [c.post("/check/useful?yes=true", headers=W).status_code for _ in range(70)]
    assert codes[0] == 200 and codes[-1] == 429


def test_too_many_traits_for_the_server_is_refused_before_computing(monkeypatch, onboarding):
    monkeypatch.setattr(check, "MAX_CELLS", 1000)
    with pytest.raises(CheckError, match="fewer traits"):
        check.run(onboarding[0], check.Answers(**GOOD))


def test_the_made_up_examples_are_ready_and_counted_apart(site, capsys):
    h, c = site
    h.checker.warm().result()
    for name, e in h.checker.examples.items():
        csv = h.checker.example_files[name]
        head = json.dumps(e["answers"] | {"drop_rows": False, "compare": ""}).encode()
        assert h.checker._ready_answer(name, head)
        got = c.post("/check/run", content=head + b"\n" + csv, headers=W).json()
        fresh = check.answer(head, csv)
        assert got.pop("example") is True and got == json.loads(json.dumps(fresh))
        other = c.post("/check/run", content=head + b"\n" + csv + b"\n", headers=W).json()
        assert other["example"] is False
    log = capsys.readouterr().out
    assert log.count('"example": true') == 2 and log.count('"example": false') == 2


# What the page sends when somebody opens an example and presses the button, copied from a browser.
PAGE_SENDS = {
    "picked": {
        "change": "got_reminders", "result": "renewal", "how": "targeted", "got_it": "yes", "didnt": "", "result_yes": "",
        "decided_by": ["plan"], "decided_by_other": "", "traits": ["visits_before", "signup_month"], "known_before": True,
        "before": "", "before_that": "", "group": "", "test_on": "", "drop_rows": False, "each": "own", "blank_result": "",
    },
    "everybody": {
        "how": "everybody", "when": "day", "number": "orders", "launched": "2026-08-10", "compare": "", "happened": "",
        "finished": True,
    },
}  # fmt: skip


def test_the_page_gets_the_ready_answer_for_each_example(site):
    """On the free server an example worked out afresh takes 18 seconds, and it is most people's first click."""
    h, _ = site
    h.checker.warm().result()
    assert set(PAGE_SENDS) == set(h.checker.examples)
    for name, answers in PAGE_SENDS.items():
        assert h.checker._ready_answer(name, json.dumps(answers).encode()), name
    # A question added to the page has to be added here too, or the example may quietly become slow again.
    script = (SITE / "check.js").read_text()
    body = script[script.index("  function answers(") :]
    body = body[: body.index("\n  }\n")]
    asked = set(re.findall(r"(?:[{,]|^)\s*(\w+)(?=:)", body, re.M))
    assert asked == {k for a in PAGE_SENDS.values() for k in a}


def test_the_home_page_quotes_what_the_example_really_says(site):
    e = site[0].checker.examples["picked"]
    out = check.answer(json.dumps(e["answers"]).encode(), site[0].checker.example_files["picked"])
    home = (SITE / "index.html").read_text()
    lo, hi = re.findall(r"[+-][\d.]+\d", out["range"])
    for number in (out["effect"].split()[0], out["plain_comparison"].split()[0], lo, hi):
        assert number in home, number
    assert out["differed_on"] == "plan"


def test_a_chosen_change_to_the_example_is_worked_out_afresh(site):
    h, c = site
    h.checker.warm().result()
    e = h.checker.examples["picked"]
    head = json.dumps(e["answers"] | {"how": "unknown"}).encode()
    out = c.post("/check/run", content=head + b"\n" + h.checker.example_files["picked"], headers=W)
    assert out.json()["kind"] == "refused"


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


# ----- files as people really export them (ADR-059) -----
def _table(text):
    return read_table(text if isinstance(text, bytes) else text.encode(), check.SHAPE)


@pytest.mark.parametrize(
    "text, first, note",
    [
        ("a;b\n1.200,50;x\n3,5;y\n", [1200.5, "x"], "'a' as numbers"),
        ("a\tb\n1\t2\n", [1, 2], ""),
        ("a,b\n1,2\n".encode("utf-16"), [1, 2], ""),
        ('a,b\n"$1,200",12%\n$3,5%\n', [1200, 12], "'b' as numbers"),
        ('a,b\n"Rs. 1,20,000",1\n', [120000, 1], "numbers"),
        ("a,b\n(300),NA\n200,5\n", [-300, None], ""),
        ("My report,,\n\nid,b,c\n1,2,3\nTotal,2,3\n", [1, 2, 3], "which is a total"),
        ("a,b\n1,2,\n3,4,\n", [1, 2], ""),
        ("plan,b\nNone,1\npro,2\n", ["None", 1], ""),
        ("phone,b\n555-1234,1\n", ["555-1234", 1], ""),
    ],
)
def test_real_exports_are_read_and_every_change_is_told(text, first, note):
    t = _table(text)
    got = [None if pd.isna(v) else v for v in t.df.iloc[0]]
    assert got == first and note in " ".join(t.notes)


def test_a_loose_comma_never_shifts_values_silently():
    with pytest.raises(CheckError, match="more values than there are column names"):
        _table("a,b\nRs. 1,200,1\n")
    with pytest.raises(CheckError, match="more values than there are column names"):
        _table("a,b\n1,2\n1,2\n1,200,3\n")


@pytest.mark.parametrize("body", [b"", b" \n\n", b"\xef\xbb\xbf", b"\xef\xbb\xbf\n"])
def test_an_empty_file_is_called_empty(body):
    with pytest.raises(CheckError, match="empty"):
        _table(body)


def test_repeated_customers_are_refused_because_the_range_would_be_too_narrow(site, onboarding):
    df = pd.concat([onboarding[0].head(1500)] * 4)
    r = _run(site[1], df.to_csv(index=False).encode())
    assert r.status_code == 400 and "more than once" in r.json()["detail"]
    # a company column that repeats is fine when something else identifies the row
    df = onboarding[0].head(3000).assign(company=np.arange(3000) % 200)
    assert _run(site[1], df.to_csv(index=False).encode()).status_code == 200


def test_where_people_get_stuck_is_counted_without_their_words(site, capsys):
    _run(site[1], b"secret_column,b\n1,2\n")
    log = capsys.readouterr().out
    assert '"stopped"' in log and '"wrong_file"' in log and "secret" not in log


def test_feedback_is_masked_and_limited(site, capsys):
    c = site[1]
    assert c.post("/check/feedback", content=b"It broke.\nMail me: jo@example.com", headers=W).json()["thanks"]  # fmt: skip
    log = capsys.readouterr().out
    assert "It broke. Mail me:" in log and "jo@example.com" not in log and log.count("\n") == 1
    assert c.post("/check/feedback", content=b"x" * 5000, headers=W).status_code == 413
    assert c.post("/check/feedback", content=b"hi").status_code == 403


def test_pages_answer_while_a_check_runs_and_extra_uploads_are_turned_away(site, monkeypatch):
    import threading

    h, c = site
    going, free = threading.Event(), threading.Event()

    def slow(*_):
        going.set()
        free.wait(20)
        return {"rows": 1, "columns": [], "notes": [], "dates": []}

    monkeypatch.setattr(check, "open_file", slow)
    codes = []
    ts = [threading.Thread(target=lambda: codes.append(c.post("/check/columns", content=b"a,b\n1,2\n", headers=W).status_code)) for _ in range(2)]  # fmt: skip
    [t.start() for t in ts]
    assert going.wait(10)
    while h.checker.inside.total() < 2:
        pass
    assert c.get("/healthz").status_code == 200 and c.get("/check").status_code == 200
    assert c.post("/check/columns", content=b"a,b\n1,2\n", headers=W).status_code == 503
    free.set()
    [t.join() for t in ts]
    assert codes == [200, 200] and not h.checker.inside


def test_a_refused_upload_is_read_to_the_end_so_the_reply_arrives(site):
    """Hanging up mid-upload shows in a browser as a broken connection, not as "busy"."""
    import asyncio

    h, c = site
    h.checker.arriving.update(ab=8)
    parts, sent = [b"x" * 1000] * 5, []

    async def receive():
        if parts:
            return {"type": "http.request", "body": parts.pop(), "more_body": bool(parts)}
        return {"type": "http.disconnect"}

    async def send(m):
        sent.append((m.get("status"), len(parts)))

    host = [(b"host", str(c.base_url.host).encode()), (b"x-ceteris", b"1")]
    scope = {"type": "http", "method": "POST", "path": "/check/run", "raw_path": b"/check/run", "query_string": b"",
             "headers": host, "client": ("1.2.3.4", 1), "server": ("x", 80), "scheme": "http",
             "http_version": "1.1", "root_path": ""}  # fmt: skip
    asyncio.run(c.app(scope, receive, send))
    assert sent[0] == (503, 0)


def test_the_server_starts_without_the_heavy_libraries():
    code = "import ceteris.web.hosted, sys; print([m for m in ('pandas', 'sklearn', 'statsmodels') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"  # fmt: skip


# ----- the site around it -----
def test_pages_share_one_header_and_every_link_leads_somewhere(site):
    root = SITE.parents[3]
    done = subprocess.run([sys.executable, "scripts/site_shell.py", "--check"], cwd=root, capture_output=True, text=True)  # fmt: skip
    assert done.returncode == 0, done.stdout
    c = site[1]
    for page in SITE.glob("*.html"):
        text = page.read_text()
        for url in set(re.findall(r'(?:href|src)="([^"]+)"', text)):
            if url.startswith(("http", "#")):
                continue
            path, _, anchor = url.partition("#")
            r = c.get("/" + path.lstrip("/"))
            assert r.status_code == 200, (page.name, url)
            assert not anchor or f'id="{anchor}"' in r.text, (page.name, url)


def test_unknown_pages_get_a_page_and_share_files_exist(site):
    c = site[1]
    r = c.get("/no/such/page")
    assert r.status_code == 404 and "doesn't exist" in r.text and 'href="/site.css"' in r.text
    for f in ("robots.txt", "sitemap.xml", "share.png"):
        assert c.get("/" + f).status_code == 200


def test_the_installed_copy_has_the_same_page_with_words_true_there(tmp_path, capsys):
    from ceteris.web.app import create_app

    c = TestClient(create_app(home=tmp_path, trace_dir=None), base_url="http://127.0.0.1")
    page = c.get("/check").text
    assert (
        "stays on this computer" in page
        and "sent to our server" not in page
        and "data-local" in page
    )
    for url in set(re.findall(r'(?:href|src)="([^"#?]+)"', page)):
        if not url.startswith("http"):
            assert c.get("/" + url.lstrip("/")).status_code == 200, url
    examples = c.get("/examples.json").json()
    for e in examples.values():
        body = json.dumps(e["answers"]).encode() + b"\n" + c.get("/" + e["file"]).content
        assert c.post("/check/run", content=body, headers=W).json()["kind"] == "answer"
        assert c.post("/check/run", content=body).status_code == 403
    assert capsys.readouterr().out == ""


def test_wording_a_visitor_would_trip_over(site):
    """Found by clicking through every kind of launch on 24 December."""
    r = np.random.default_rng(3)
    n = 3000
    df = pd.DataFrame({"id": np.arange(n), "group": r.choice(["test", "control"], n), "spend": 30 + r.normal(0, 6, n).round(2),
                       "renewed": r.choice(["yes", "no"], n), "plan": r.choice(["pro", "free"], n)})  # fmt: skip
    a = check.Answers(change="group", got_it="test", result="spend", how="opt_in", decided_by=["plan"], known_before=True)  # fmt: skip
    o = check.run(df, a)
    assert o["differed_on"] == ""  # not "the change" when the groups were alike
    numbers = re.findall(r"[+-]\d+\.(\d+)", o["range"] + o["effect"])
    assert len(numbers) == 3 and len({len(x) for x in numbers}) == 1  # the same number of digits
    o = check.run(df, a.model_copy(update={"result": "renewed"}))
    assert o["smallest"].endswith("points")
    o = check.run(df, a.model_copy(update={"how": "unknown"}))
    text = " ".join([o["why"], *o["can_say"], *o["settle"]])
    assert (
        "Nobody has said how" in o["why"]
        and "random half" in text
        and "whoever launched it" in text
    )
    for jargon in (
        "units",
        "assigned",
        "justified",
        "holdout",
        "power",
        "PR,",
        "detectable",
        "eligible",
    ):
        assert jargon not in text, jargon


def test_a_dated_launch_says_its_condition_once_and_in_whole_sentences():
    r = np.random.default_rng(1)
    n = 2000
    c = np.arange(n) % 20
    b = 30 + r.normal(0, 5, n)
    df = pd.DataFrame({"id": np.arange(n), "city": [f"c{x}" for x in c], "got": (c < 6) * 1, "y": b + r.normal(0, 2, n) + 6 * (c < 6),
                       "y1": b + r.normal(0, 2, n), "y2": b + r.normal(0, 2, n), "plan": r.choice(["a", "b"], n)})  # fmt: skip
    a = check.Answers(change="got", result="y", how="staggered", before="y1", before_that="y2", traits=["plan"], known_before=True)  # fmt: skip
    named = check.run(df, a.model_copy(update={"group": "city"}))
    with pytest.raises(check.CheckError, match="group"):
        check.run(df, a)
    assert "nobody can test that" in named["rests_on"] and named["doubts"] == ""
