# ruff: noqa: E501
"""Files and requests that once froze the site, filled its memory or slipped past a limit (ADR-061)."""

import asyncio
import json
import subprocess
import sys
import threading
import time
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris import redact
from ceteris.web import check, check_api, dated
from ceteris.web.hosted import Budget, CappedProvider, Hosted, HostedSettings, Session
from ceteris.web.limits import CheckError, TrialLimitReached

HOST = "ceteris.test"
W = {"x-ceteris": "1"}
DAYS = "".join(f"{date(2026, 1, 1) + timedelta(i)},{100 + i % 9}\n" for i in range(200))


@pytest.fixture()
def site(tmp_path):
    (tmp_path / "demo").mkdir()
    s = HostedSettings(root=tmp_path / "root", public_hosts=(HOST,), https=False, trust_proxy=True,
                       demo_template=tmp_path / "demo", uploads=False)  # fmt: skip
    h = Hosted(s, provider_factory=lambda: None)
    return h, TestClient(h, base_url=f"http://{HOST}")


def _quick(work, seconds=2.0):
    t = time.process_time()
    try:
        return work()
    finally:
        assert time.process_time() - t < seconds


# ----- files -----
@pytest.mark.parametrize(
    "head",
    [
        "x" * 200_001 + "," * 200_000,  # the commas start late
        "a,b\x0b" * 31 + "," * 250_000,  # line breaks that aren't line breaks to pandas
        '"a' + "\n" * 40 + '"' + "," * 250_000,  # a name that runs over 40 lines
        '"a'
        + "\n," * 100_000
        + '"'
        + "," * 1_500
        + "\n"
        + "," * 1_500,  # wide, but under the first limit
    ],
)
def test_a_very_wide_header_is_refused_before_it_costs_anything(head):
    with pytest.raises(CheckError, match="too many columns"):
        _quick(lambda: check.open_file((head + "\n1,2\n").encode()))


def test_one_date_far_in_the_future_is_named_and_not_filled_up_to():
    head = json.dumps(
        {
            "how": "everybody",
            "when": "day",
            "number": "n",
            "launched": "2026-05-01",
            "finished": True,
        }
    )
    with pytest.raises(CheckError, match="9999-12-31"):
        _quick(lambda: check.answer(head.encode(), f"day,n\n{DAYS}9999-12-31,5\n".encode()))


def test_a_long_run_of_spaces_after_total_does_not_hang():
    out = _quick(lambda: check.open_file(b"a,b\n1,2\n3,total" + b" " * 1_000_000 + b"x\n"))
    assert out["rows"] == 2


def test_only_the_first_cell_can_mark_a_row_of_totals():
    kept = check.open_file(b"id,size\n1,small\n2,large\n3,Average\n")
    assert kept["rows"] == 3 and not kept["notes"]
    assert check.open_file(b"day,n\n2026-01-01,1\n2026-01-02,2\nGrand Total:,3\n")["rows"] == 2


def test_dates_written_in_words_are_each_read_once(monkeypatch):
    seen = []
    real = pd.to_datetime
    monkeypatch.setattr(dated.pd, "to_datetime", lambda v, **k: seen.append(len(v)) or real(v, **k))
    s = pd.Series([f"{d:%b} {d.day} {d.year} 10:{m:02d}" for d in (date(2026, 1, 1) + timedelta(i) for i in range(90)) for m in range(60)])  # fmt: skip
    out = dated.parse_dates(s)
    assert out.iloc[0] == pd.Timestamp("2026-01-01") and out.iloc[-1] == pd.Timestamp("2026-03-31")
    assert max(seen) <= 90


def test_numbers_too_large_to_be_real_are_refused():
    head = json.dumps(
        {
            "how": "everybody",
            "when": "day",
            "number": "n",
            "launched": "2026-05-01",
            "finished": True,
        }
    )
    with pytest.raises(CheckError, match="too large"):
        check.answer(head.encode(), ("day,n\n" + DAYS + "2026-07-20,1e300\n").encode())


# ----- places in the queue -----
def _upload(who: str, parts: list):
    """An upload whose parts are given one by one; a None never comes."""

    async def receive():
        if parts and parts[0] is None:
            await asyncio.sleep(3600)
        if parts:
            return {"type": "http.request", "body": parts.pop(0), "more_body": bool(parts)}
        return {"type": "http.disconnect"}

    scope = {"type": "http", "method": "POST", "path": "/check/columns", "raw_path": b"/check/columns", "query_string": b"",
             "headers": [(b"host", HOST.encode()), (b"x-ceteris", b"1"), (b"x-forwarded-for", who.encode())],
             "client": ("1.2.3.4", 1), "server": ("x", 80), "scheme": "http", "http_version": "1.1", "root_path": ""}  # fmt: skip
    return scope, receive


def test_unfinished_uploads_do_not_keep_others_out_and_are_dropped_when_silent(site, monkeypatch):
    monkeypatch.setattr(check_api, "QUIET_SECONDS", 1)
    h, _ = site
    codes: dict[str, int] = {}

    async def one(name, who, parts):
        async def send(m):
            if "status" in m:
                codes[name] = m["status"]

        await h(*_upload(who, parts), send)

    async def main():
        idle = [asyncio.create_task(one(f"idle{i}", f"9.9.9.{i // 2}", [b"a,", None])) for i in range(4)]  # fmt: skip
        await asyncio.sleep(0.2)
        await one("good", "8.8.8.8", [b"a,b\n1,2\n3,4\n"])
        assert codes == {"good": 200}  # answered while the four were still open
        await asyncio.gather(*idle)

    asyncio.run(main())
    assert [codes[f"idle{i}"] for i in range(4)] == [408] * 4
    assert not h.checker.arriving and not h.checker.inside


def test_an_example_is_answered_even_when_every_place_is_taken(site):
    h, c = site
    h.checker._warm()
    h.checker.inside.update({"a": 2, "b": 2})
    e = h.checker.examples["picked"]
    body = json.dumps(e["answers"]).encode() + b"\n" + h.checker.example_files["picked"]
    assert c.post("/check/run", content=body, headers=W).status_code == 200
    assert c.post("/check/columns", content=b"a,b\n1,2\n", headers=W).status_code == 503


def test_somebody_who_closes_the_page_is_not_logged_as_a_crash(site, capsys):
    h, _ = site
    scope, _ = _upload("7.7.7.7", [])

    async def gone():
        return {"type": "http.disconnect"}

    async def send(m):
        pass

    asyncio.run(h(scope, gone, send))
    assert "check_failed" not in capsys.readouterr().out and not h.checker.arriving


def test_a_check_that_hangs_ends_the_server_instead_of_blocking_everybody():
    code = (
        "import time; from ceteris.web import check_api as c; c.STUCK_SECONDS = 1; k = c.Checker(quiet=True); k.watched = True\n"
        "assert k._watch(lambda: {}) == {}; time.sleep(1.5); print('still here', flush=True); k._watch(time.sleep, 30)"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=25)
    assert r.returncode == 1 and "still here" in r.stdout and "Timeout" in r.stderr


# ----- who is asking -----
def test_one_ipv6_network_counts_as_one_visitor(site):
    h, c = site
    codes = [c.post("/check/useful?yes=true", headers=W | {"x-forwarded-for": f"2001:db8:1:2::{i:x}"}).status_code for i in range(1, 63)]  # fmt: skip
    assert codes == [200] * 60 + [429] * 2
    assert c.post("/check/useful?yes=true", headers=W | {"x-forwarded-for": "2001:db8:1:3::1"}).status_code == 200  # fmt: skip
    assert set(h.check_log) == {"2001:db8:1:2::/64", "2001:db8:1:3::/64"}


def test_an_origin_that_is_not_an_address_is_refused(site):
    _, c = site
    assert (
        c.post("/check/useful?yes=true", headers=W | {"origin": "https://[bad"}).status_code == 403
    )


def test_answers_nested_too_deep_are_a_mistake_and_not_a_crash(site):
    h, c = site
    body = b'{"how":' + b"[" * 15_000 + b"]" * 15_000 + b"}\n" + h.checker.example_files["picked"]
    assert c.post("/check/run", content=body, headers=W).status_code == 400


# ----- the made-up shop -----
def test_a_large_request_to_the_shop_is_refused_even_without_a_length(site):
    _, c = site
    assert c.post("/api/hosted/session", headers=W).status_code == 200
    big = b'{"question": "' + b"x" * 400_000 + b'"}'
    assert c.post("/api/agent", content=big, headers=W).status_code == 413
    assert c.post("/api/plan", content=iter([big[:200_000], big[200_000:]]), headers=W).status_code == 413  # fmt: skip


def test_heavy_requests_take_turns(site, monkeypatch):
    from ceteris.web import hosted

    monkeypatch.setattr(hosted, "WAIT_FOR_TURN", 0)
    h, c = site
    c.post("/api/hosted/session", headers=W)
    with h.turn:
        assert c.post("/api/analyze", json={}, headers=W).status_code == 503
    assert (
        c.post("/api/analyze", json={}, headers=W).status_code == 422
    )  # its turn, but an empty request
    assert not h.turn.locked()


def test_visitors_share_one_copy_of_an_example_and_using_it_changes_nothing():
    from ceteris.web.app import _shared_example, create_app

    df, _ = _shared_example("onboarding_synthetic") if "onboarding_synthetic" in _ids() else _shared_example(_ids()[0])  # fmt: skip
    before = pd.util.hash_pandas_object(df).sum()
    app = create_app(provider_factory=lambda: None, hosted=True)
    c = TestClient(app, headers=W)
    for i in _ids():
        ds = c.post(f"/api/datasets/demo/{i}").json()
        demo = next(d for d in c.get("/api/demos").json() if d["id"] == i)
        names = [x["name"] for x in ds["columns"]]
        assert len(names) >= 2 and demo["id"] == i
        c.post("/api/analyze", json={"dataset_id": ds["dataset_id"], "treatment": names[0], "outcome": names[1],
               "covariates": names[2:4], "assignment_type": "targeted", "selection_on": names[2:3], "evidence_quote": "x"})  # fmt: skip
    assert pd.util.hash_pandas_object(df).sum() == before


def _ids():
    from ceteris.web.demos import DEMOS

    return [d.id for d in DEMOS]


class _Slow:
    model = "fake"

    def __init__(self, fail=False):
        self.made, self.fail = 0, fail

    def complete(self, system, prompt, schema):
        from ceteris.llm.provider import RawCompletion

        self.made += 1
        time.sleep(0.05)
        if self.fail:
            raise ConnectionError("down")
        return RawCompletion("{}", 1, 1)


def _budget(tmp_path, **caps):
    return Budget(HostedSettings(root=tmp_path, public_hosts=(HOST,), **caps), time.time)


def test_calls_made_at_once_cannot_pass_the_cap(tmp_path):
    inner, sess = _Slow(), Session("a", tmp_path, "ip", 0, 0)
    p = CappedProvider(inner, sess, _budget(tmp_path, calls_per_session=10))
    refused = []

    def call():
        try:
            p.complete("s", "p", {})
        except TrialLimitReached as e:
            refused.append(str(e))

    ts = [threading.Thread(target=call) for _ in range(30)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert inner.made == 10 and len(refused) == 20


def test_failed_calls_count_and_one_network_cannot_use_up_the_day(tmp_path):
    budget = _budget(tmp_path, calls_per_ip_per_day=3)
    for i in range(3):
        with pytest.raises(ConnectionError):
            CappedProvider(_Slow(fail=True), Session(str(i), tmp_path, "one", 0, 0), budget).complete("s", "p", {})  # fmt: skip
    with pytest.raises(TrialLimitReached, match="Your network"):
        CappedProvider(_Slow(), Session("x", tmp_path, "one", 0, 0), budget).complete("s", "p", {})
    CappedProvider(_Slow(), Session("y", tmp_path, "two", 0, 0), budget).complete("s", "p", {})
    budget.clock = lambda: time.time() + 86_400
    budget.refresh()
    assert not budget.by_ip


# ----- masking -----
@pytest.mark.parametrize("number", ["4111 1111 1111 1111", "4111-1111-1111-1111", "2345 6789 0123", "98765 43210", "555 123 4567", "+44 20 7946 0958"])  # fmt: skip
def test_every_long_number_in_a_message_to_us_is_masked(number):
    out = redact.mask_numbers(redact.mask_text(f"Call me on {number} on 2026-05-04"))
    assert number[-4:] not in out and number[:4] not in out and "2026-05-04" in out


def test_a_card_number_with_dashes_is_masked_before_the_ai_and_counts_are_not():
    assert redact.mask_text("card 4111-1111-1111-1111.") == "card [number]."
    assert redact.mask_text("weekly: 4120 4380 4510") == "weekly: 4120 4380 4510"
