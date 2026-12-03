# ruff: noqa: E501
"""Hosted mode (ADR-045): each visitor is isolated, uploads are capped, AI spending is capped, and data is deleted
on time. The local app's own guards are checked to be unchanged."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from ceteris import redact
from ceteris.llm.fake import FakeProvider
from ceteris.llm.provider import RawCompletion
from ceteris.web.app import create_app
from ceteris.web.hosted import (
    HOSTED_LIMITS,
    Budget,
    CappedProvider,
    Hosted,
    HostedSettings,
    Session,
    TrialLimitReached,
    hosted_index,
)

HOST = "ceteris.test"
W = {"x-ceteris": "1"}


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    from ceteris.demo_company.generate import DEV, build

    folder = tmp_path_factory.mktemp("demo") / "co"
    build(DEV, folder)
    return folder


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def _hosted(tmp_path, template, provider=None, **over):
    s = HostedSettings(
        root=tmp_path / "root", public_hosts=(HOST,), https=False, demo_template=template, **over
    )
    clock = Clock()
    return Hosted(s, provider_factory=provider or (lambda: FakeProvider([])), clock=clock), clock


def _visitor(h, ip="203.0.113.5"):
    c = TestClient(h, base_url=f"http://{HOST}", client=(ip, 5000))
    r = c.post("/api/hosted/session", headers=W)
    assert r.status_code == 200, r.text
    return c


def _csv(rows=5, cols=3):
    head = ",".join(f"c{i}" for i in range(cols))
    return (
        head
        + "\n"
        + "\n".join(",".join(str(r + i) for i in range(cols)) for r in range(rows))
        + "\n"
    ).encode()


# ----- the local app is unchanged -----
def test_local_app_still_refuses_other_hosts_and_unmarked_writes(tmp_path):
    c = TestClient(create_app(provider_factory=lambda: FakeProvider([]), home=tmp_path / "h"))
    assert c.get("/api/demos", headers={"host": "evil.example"}).status_code == 403
    assert c.post("/api/datasets/demo/x").status_code == 403  # no X-Ceteris header


# ----- who can reach it -----
def test_unknown_host_no_session_and_cross_site_writes_are_refused(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    other = TestClient(h, base_url="http://evil.example")
    assert other.get("/").status_code == 403
    c = TestClient(h, base_url=f"http://{HOST}")
    assert c.get("/api/demos").status_code == 401  # no session yet
    assert c.post("/api/hosted/session").status_code == 403  # no X-Ceteris header
    assert (
        c.post("/api/hosted/session", headers={**W, "origin": "https://evil.example"}).status_code
        == 403
    )
    assert not h.sessions  # nothing was created by any of these
    c.post("/api/hosted/session", headers=W)
    assert (
        c.post(
            "/api/datasets/upload", content=_csv(), headers={**W, "origin": "https://evil.example"}
        ).status_code
        == 403
    )


def test_landing_site_app_page_and_security_headers(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    c = TestClient(h, base_url=f"http://{HOST}")
    home = c.get("/")
    assert home.status_code == 200 and "Ceteris" in home.text
    assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
    assert home.headers["x-content-type-options"] == "nosniff"
    page = c.get("/app")
    assert page.status_code == 200 and "/hosted/hosted.js" in page.text
    assert "/static/app.js" not in page.text  # loaded by hosted.js only once a session exists
    assert "127.0.0.1" not in page.text and "deleted 3 hours after you start" in page.text
    assert not h.sessions  # looking at pages never creates a session


def test_page_text_for_the_web_matches_the_app_page():
    assert "This is the web version" in hosted_index()


# ----- isolation -----
def test_visitors_cannot_see_each_others_data_workspaces_or_reviews(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    a, b = _visitor(h, "203.0.113.1"), _visitor(h, "203.0.113.2")
    up = a.post("/api/datasets/upload?filename=mine.csv", content=_csv(), headers=W).json()
    assert (
        a.post(
            "/api/roles",
            json={"dataset_id": up["dataset_id"], "treatment": "c0", "outcome": "c1"},
            headers=W,
        ).status_code
        != 404
    )
    assert (
        b.post(
            "/api/roles",
            json={"dataset_id": up["dataset_id"], "treatment": "c0", "outcome": "c1"},
            headers=W,
        ).status_code
        == 404
    )

    slug = a.post("/api/workspace", json={"name": "Shop"}, headers=W).json()["slug"]
    assert (
        b.post(
            f"/api/workspace/{slug}/file?kind=csv&filename=x.csv", content=_csv(), headers=W
        ).status_code
        == 404
    )
    assert b.get("/api/workspaces").json()["workspaces"] == []

    # A saves a plan on the simulated company; only A sees it, and the shared template is untouched.
    opts = a.get("/api/plan/options").json()
    metric = opts["metrics"][0]["metric"]
    r = a.post(
        "/api/plan",
        json={
            "request": {
                "metric": metric,
                "rollout": "share",
                "share": 0.5,
                "effect": 0.2,
                "weeks": 4,
            },
            "title": "A's plan",
        },
        headers=W,
    )
    assert r.status_code == 200, r.text
    assert len(a.get("/api/reviews").json()["reviews"]) == 1
    assert b.get("/api/reviews").json()["reviews"] == []
    assert not (template / "reviews").exists() or not any((template / "reviews").iterdir())


def test_github_reader_is_off_and_masking_is_forced_on(tmp_path, template, monkeypatch):
    monkeypatch.setattr(redact, "ENABLED", False)
    h, _ = _hosted(tmp_path, template)
    a = _visitor(h)
    assert redact.ENABLED is True
    assert a.post("/api/github", json={"refs": "owner/repo#1"}, headers=W).status_code == 404
    co = a.get("/api/agent/company").json()
    assert co["masking"] is True and "env" not in co["key"]


# ----- upload limits -----
def test_upload_limits_bytes_rows_and_workspace_build(tmp_path, template):
    small = replace(HOSTED_LIMITS, upload_bytes=1000, csv_bytes=1000, max_rows=10)
    h, _ = _hosted(tmp_path, template, limits=small)
    a = _visitor(h)
    assert (
        a.post(
            "/api/datasets/upload?filename=big.csv", content=b"a,b\n" + b"1,2\n" * 400, headers=W
        ).status_code
        == 413
    )
    r = a.post("/api/datasets/upload?filename=long.csv", content=_csv(rows=11), headers=W)
    assert r.status_code == 413 and "at most 10" in r.json()["detail"]
    assert (
        a.post("/api/datasets/upload?filename=ok.csv", content=_csv(rows=10), headers=W).status_code
        == 200
    )

    slug = a.post("/api/workspace", json={"name": "Big"}, headers=W).json()["slug"]
    assert (
        a.post(
            f"/api/workspace/{slug}/file?kind=csv&filename=t.csv",
            content=b"a,b\n" + b"1,2\n" * 400,
            headers=W,
        ).status_code
        == 413
    )
    assert (
        a.post(
            f"/api/workspace/{slug}/file?kind=csv&filename=t.csv", content=_csv(rows=11), headers=W
        ).status_code
        == 200
    )
    built = a.post(f"/api/workspace/{slug}/build", headers=W)
    assert built.status_code == 413
    assert not (h.sessions[next(iter(h.sessions))].folder / "home" / "workspaces" / slug).exists()


def test_disk_quota_per_visitor(tmp_path, template):
    h, _ = _hosted(tmp_path, template, disk_mb_per_session=0)
    a = _visitor(h)
    sess = next(iter(h.sessions.values()))
    (sess.folder / "home" / "filler").write_bytes(b"x" * 10)
    r = a.post("/api/datasets/upload?filename=x.csv", content=_csv(), headers=W)
    assert r.status_code == 413 and "limit" in r.json()["detail"]


def test_workspace_count_is_capped(tmp_path, template):
    h, _ = _hosted(tmp_path, template, limits=replace(HOSTED_LIMITS, max_workspaces=1))
    a = _visitor(h)
    assert a.post("/api/workspace", json={"name": "One"}, headers=W).status_code == 200
    assert a.post("/api/workspace", json={"name": "Two"}, headers=W).status_code == 400


# ----- sessions and AI caps -----
def test_session_caps_per_network_and_overall(tmp_path, template):
    h, _ = _hosted(tmp_path, template, sessions_per_ip_per_hour=2, max_sessions=3)
    _visitor(h, "198.51.100.1"), _visitor(h, "198.51.100.1")
    third = TestClient(h, base_url=f"http://{HOST}", client=("198.51.100.1", 1)).post(
        "/api/hosted/session", headers=W
    )
    assert third.status_code == 429
    _visitor(h, "198.51.100.2")
    full = TestClient(h, base_url=f"http://{HOST}", client=("198.51.100.3", 1)).post(
        "/api/hosted/session", headers=W
    )
    assert full.status_code == 503 and len(h.sessions) == 3


def test_questions_per_visit_are_capped(tmp_path, template):
    h, _ = _hosted(tmp_path, template, questions_per_session=2)
    a = _visitor(h)
    sess = next(iter(h.sessions.values()))
    job = a.post("/api/agent", json={"question": "Did the checkout redesign work?"}, headers=W)
    assert job.status_code == 200, job.text
    assert sess.questions == 1 and sess.running == 1 and h.budget.running == 1
    busy = a.post("/api/agent", json={"question": "Did the checkout redesign work?"}, headers=W)
    assert busy.status_code == 429 and "question at a time" in busy.json()["detail"].lower()
    a.post(f"/api/agent/{job.json()['job']}/cancel", headers=W)
    sess.running, h.budget.running, sess.questions = (
        0,
        0,
        2,
    )  # as if the run had finished; both used
    again = a.post("/api/agent", json={"question": "Did the checkout redesign work?"}, headers=W)
    assert again.status_code == 429 and "2 questions" in again.json()["detail"]


def test_runs_at_once_and_one_at_a_time(tmp_path, template):
    h, _ = _hosted(tmp_path, template, runs_at_once=1)
    from ceteris.web.hosted import RunGate

    s1, s2 = (Session(str(i), tmp_path, "ip", 0, 0) for i in range(2))
    g1, g2 = RunGate(s1, h), RunGate(s2, h)
    assert g1.enter() == ""
    assert "question at a time" in g1.enter().lower()
    assert "busy" in g2.enter()
    g1.leave()
    assert g2.enter() == ""


def test_money_caps_per_visitor_and_per_day(tmp_path):
    s = HostedSettings(
        root=tmp_path,
        public_hosts=(HOST,),
        usd_per_session=0.01,
        usd_per_day=0.015,
        input_usd_per_mtok=1.0,
        output_usd_per_mtok=1.0,
    )
    budget = Budget(s, Clock())
    a, b = Session("a", tmp_path, "", 0, 0), Session("b", tmp_path, "", 0, 0)
    pa = CappedProvider(FakeProvider(["{}"] * 5, tokens=(10_000, 0)), a, budget)
    pa.complete("s", "p", {})  # $0.01: A's allowance is now used
    with pytest.raises(TrialLimitReached, match="This visit"):
        pa.complete("s", "p", {})
    pb = CappedProvider(FakeProvider(["{}"] * 5, tokens=(10_000, 0)), b, budget)
    pb.complete("s", "p", {})  # the site has now spent $0.02 of $0.015
    with pytest.raises(TrialLimitReached, match="today"):
        pb.complete("s", "p", {})


def test_capped_provider_keeps_native_tool_calls_only_when_the_real_one_has_them(tmp_path):
    budget = Budget(HostedSettings(root=tmp_path, public_hosts=(HOST,)), Clock())
    sess = Session("a", tmp_path, "", 0, 0)
    plain = CappedProvider(FakeProvider([]), sess, budget)
    assert getattr(plain, "complete_step", None) is None and plain.model == "fake"

    class Native(FakeProvider):
        def complete_step(self, system, prompt, tools):
            return RawCompletion("x", 7, 3)

    native = CappedProvider(Native([]), sess, budget)
    native.complete_step("s", "p", [])
    assert sess.calls == 1


# ----- deletion -----
def test_sessions_are_deleted_when_they_expire_and_on_request(tmp_path, template):
    h, clock = _hosted(tmp_path, template, session_hours=3, idle_minutes=60)
    a = _visitor(h, "192.0.2.1")
    a.post("/api/datasets/upload?filename=x.csv", content=_csv(), headers=W)
    folder = next(iter(h.sessions.values())).folder
    assert folder.exists()

    clock.t += 59 * 60  # seen recently enough
    assert h.sweep() == 0 and folder.exists()
    clock.t += 2 * 60  # idle for 61 minutes
    assert h.sweep() == 1 and not folder.exists()
    assert a.get("/api/demos").status_code == 401

    b = _visitor(h, "192.0.2.2")
    for _ in range(4):  # active every 50 minutes: still deleted 3 hours after the start
        clock.t += 50 * 60
        b.get("/api/hosted/session")
        h.sweep()
    assert not h.sessions

    c = _visitor(h, "192.0.2.3")
    folder = next(iter(h.sessions.values())).folder
    assert c.delete("/api/hosted/session", headers=W).json() == {"deleted": True}
    assert not folder.exists() and not h.sessions


def test_orphan_folders_and_earlier_runs_are_swept(tmp_path, template):
    stale = tmp_path / "root" / "sessions" / "left-from-before"
    stale.mkdir(parents=True)
    h, _ = _hosted(tmp_path, template)
    assert not stale.exists()  # wiped at start: sessions live in memory only
    orphan = h.sessions_dir / "recreated-by-a-late-run"
    (orphan / "demo_company" / "reviews").mkdir(parents=True)
    h.sweep()
    assert not orphan.exists()


def test_ending_a_session_cancels_its_runs(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    _visitor(h)
    sess = next(iter(h.sessions.values()))
    sess.app.state.jobs["j"] = {"cancel": False}
    h.end(sess)
    assert sess.app.state.jobs["j"]["cancel"] is True and sess.ended
    assert "ended" in h.budget.refusal(sess)


def test_settings_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CETERIS_HOSTED_HOSTS", "a.example, B.example")
    monkeypatch.setenv("CETERIS_HOSTED_USD_PER_DAY", "2.5")
    s = HostedSettings.from_env(root=tmp_path)
    assert s.public_hosts == ("a.example", "b.example") and s.usd_per_day == 2.5 and s.https
    monkeypatch.delenv("CETERIS_HOSTED_HOSTS")
    with pytest.raises(ValueError):
        HostedSettings.from_env(root=tmp_path)


def test_session_status_says_what_is_left_and_writes_need_the_header(tmp_path, template):
    h, clock = _hosted(tmp_path, template)
    c = TestClient(h, base_url=f"http://{HOST}")
    assert c.get("/api/hosted/session").json()["active"] is False
    c.post("/api/hosted/session", headers=W)
    clock.t += 30 * 60
    st = c.get("/api/hosted/session").json()
    assert st["active"] and st["questions_left"] == 6 and st["at_the_latest_minutes"] == 150
    assert (
        c.delete("/api/hosted/session").status_code == 403
    )  # no X-Ceteris header: nothing deleted
    assert h.sessions


def test_review_exports_keep_their_own_stricter_policy(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    a = _visitor(h)
    opts = a.get("/api/plan/options").json()
    plan = a.post(
        "/api/plan",
        json={
            "request": {
                "metric": opts["metrics"][0]["metric"],
                "rollout": "everyone",
                "effect": 0.2,
                "weeks": 4,
            }
        },
        headers=W,
    ).json()
    ex = a.get(f"/api/reviews/{plan['review']}/export")
    assert ex.status_code == 200 and ex.headers["content-security-policy"].startswith(
        "default-src 'none'"
    )


def test_network_address_comes_from_the_proxy_only_when_trusted(tmp_path, template):
    h, _ = _hosted(tmp_path, template, trust_proxy=True, sessions_per_ip_per_hour=1)
    scope = {"client": ("10.0.0.1", 1), "headers": [(b"x-forwarded-for", b"1.2.3.4, 198.51.100.7")]}
    assert h._ip(scope) == "198.51.100.7"
    h2, _ = _hosted(tmp_path / "b", template)
    assert h2._ip(scope) == "10.0.0.1"


# ----- the $0 deployment: simulated company and examples only (ADR-046) -----
def test_uploads_off_refuses_every_way_of_adding_data_but_keeps_the_demo(tmp_path, template):
    h, _ = _hosted(tmp_path, template, uploads=False)
    c = _visitor(h)
    st = c.get("/api/hosted/session").json()
    assert st["uploads"] is False
    refused = [
        c.post(
            "/api/datasets/upload?filename=a.csv",
            content=_csv(),
            headers=W | {"content-type": "text/csv"},
        ),
        c.post("/api/workspace", json={"name": "x"}, headers=W),
        c.post("/api/workspace/x/file?kind=csv&filename=a.csv", content=_csv(), headers=W),
        c.post("/api/workspace/x/build", json={}, headers=W),
        c.put("/api/workspace/dictionary", json={"meanings": {}}, headers=W),
        c.put("/api/workspace/exposure-log", json={}, headers=W),
    ]
    for r in refused:
        assert r.status_code == 403 and "your own files is off" in r.json()["detail"], r.text
    demos = c.get("/api/demos").json()
    first = demos[0]["id"] if isinstance(demos, list) else demos["demos"][0]["id"]
    assert c.post(f"/api/datasets/demo/{first}", headers=W).status_code == 200
    assert c.get("/api/workspaces").status_code == 200


def test_uploads_stay_on_by_default_and_from_environment(monkeypatch, tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    assert _visitor(h).get("/api/hosted/session").json()["uploads"] is True
    monkeypatch.setenv("CETERIS_HOSTED_UPLOADS", "false")
    assert HostedSettings.from_env(root=tmp_path, hosts="a.test").uploads is False


# ----- the free Render deployment (ADR-049) -----
def test_behind_render_each_visitor_keeps_their_own_address(tmp_path, template):
    # Render's X-Forwarded-For ends in its own internal address, which every visitor would share.
    h, _ = _hosted(tmp_path, template, trust_proxy=True, client_ip_header="true-client-ip")
    xff = b"81.97.145.24, 172.71.195.123, 10.226.90.65"
    scope = {"client": ("10.226.0.1", 1),
             "headers": [(b"x-forwarded-for", xff), (b"true-client-ip", b"81.97.145.24")]}  # fmt: skip
    assert h._ip(scope) == "81.97.145.24"
    # Without the header, it falls back to the old rule; untrusted, the header is ignored.
    assert h._ip({**scope, "headers": [(b"x-forwarded-for", xff)]}) == "10.226.90.65"
    h2, _ = _hosted(tmp_path / "b", template, client_ip_header="true-client-ip")
    assert h2._ip(scope) == "10.226.0.1"


def test_free_tier_caps_come_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CETERIS_HOSTED_RUNS_AT_ONCE", "1")
    monkeypatch.setenv("CETERIS_HOSTED_CALLS_PER_DAY", "400")
    monkeypatch.setenv("CETERIS_HOSTED_CLIENT_IP_HEADER", "True-Client-IP")
    monkeypatch.setenv("CETERIS_HOSTED_DEMO_TEMPLATE", str(tmp_path / "shop"))
    s = HostedSettings.from_env(root=tmp_path, hosts="x.onrender.com")
    assert (s.runs_at_once, s.calls_per_day, s.client_ip_header) == (1, 400, "true-client-ip")
    assert s.demo_template == tmp_path / "shop"


def test_health_check_answers_on_any_host_but_nothing_else_does(tmp_path, template):
    h, _ = _hosted(tmp_path, template)
    c = TestClient(h, base_url="http://10.0.0.9:10000")
    assert c.get("/healthz").json()["ok"] is True
    assert c.get("/app").status_code == 403
