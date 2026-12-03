"""T12: GitHub connector against hand-built responses matching the real API shapes. No network.

The shapes (comments, pull_request, user.type, html_url, private) were checked live on
mastodon/mastodon PRs #40750 (bot-only comments) and #40690 (human comments) on 11 Nov 2026.
"""

import json

import httpx
import pandas as pd
import pytest

from ceteris.agents.rollout import RolloutAgentError, draft_rollout_docs
from ceteris.connectors.github import GitHubError, fetch_github, parse_ref, parse_refs
from ceteris.llm.fake import FakeProvider

REPO = {"full_name": "acme/app", "private": False}
PR = {
    "number": 12,
    "title": "Enable Smart Inbox for Pro",
    "html_url": "https://github.com/acme/app/pull/12",
    "body": "<!-- PR template: describe your change -->\r\nWe enable Smart Inbox for Pro "
    "workspaces only.\r\n\r\n\r\n\r\nFree stays on the old inbox.",
    "comments": 2,
    "user": {"login": "someone", "type": "User"},
}
COMMENTS = [
    {"body": "Pro accounts were picked because they have the most mail.", "user": {"type": "User"}},
    {"body": "Coverage report: 91%", "user": {"login": "ci-bot", "type": "Bot"}},
]
ISSUE_THAT_IS_PR = {**PR, "number": 12, "pull_request": {"url": "x"}}
ISSUE = {
    "number": 7,
    "title": "Roll out dark mode",
    "html_url": "https://github.com/acme/app/issues/7",
    "body": "Dark mode ships to everyone on 1 March.",
    "comments": 0,
}
RELEASE = {
    "tag_name": "v4.2",
    "name": "4.2",
    "html_url": "https://github.com/acme/app/releases/tag/v4.2",
    "body": "Smart Inbox is now available to all Pro customers.",
}


def routes(extra=None, calls=None):
    table = {
        "/repos/acme/app": REPO,
        "/repos/acme/app/pulls/12": PR,
        "/repos/acme/app/issues/12": ISSUE_THAT_IS_PR,
        "/repos/acme/app/issues/12/comments": COMMENTS,
        "/repos/acme/app/issues/7": ISSUE,
        "/repos/acme/app/releases/tags/v4.2": RELEASE,
        "/repos/acme/app/releases": [RELEASE],
        **(extra or {}),
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(req)
        assert req.url.host == "api.github.com"
        hit = table.get(req.url.path)
        if isinstance(hit, httpx.Response):
            return hit
        return httpx.Response(404, json={}) if hit is None else httpx.Response(200, json=hit)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "raw,kind,key",
    [
        ("https://github.com/acme/app/pull/12/files", "pull", "12"),
        ("https://github.com/acme/app/issues/7", "item", "7"),
        ("acme/app#7", "item", "7"),
        ("https://github.com/acme/app/releases/tag/v4.2", "release", "v4.2"),
        ("acme/app", "latest", ""),
        ("https://github.com/acme/app/releases/", "latest", ""),
    ],
)
def test_parses_supported_links(raw, kind, key):
    ref = parse_ref(raw)
    assert (ref.owner, ref.repo, ref.kind, ref.key) == ("acme", "app", kind, key)


@pytest.mark.parametrize(
    "raw",
    [
        "https://evil.example.com/acme/app/pull/1",
        "https://github.com/acme/app/blob/main/x.py",
        "../../etc/passwd",
        "acme/app/../../users",
        "acme/..",
        "https://github.com/acme/../pull/1",
        "https://github.com/acme/app/pull/abc",
    ],
)
def test_bad_links_are_rejected_before_any_request(raw):
    calls = []
    with pytest.raises(GitHubError):
        fetch_github(raw, http=routes(calls=calls))
    assert calls == []


def test_too_many_links():
    with pytest.raises(GitHubError, match="at most 5"):
        parse_refs(" ".join(f"acme/app#{i}" for i in range(6)))


def test_pull_request_with_comments_cleaned():
    calls = []
    [doc] = fetch_github("https://github.com/acme/app/pull/12", http=routes(calls=calls))
    assert doc.source == "github" and doc.kind == "pull"
    assert doc.url == "https://github.com/acme/app/pull/12"
    assert "PR template" not in doc.text  # HTML comment stripped
    assert "\n\n\n" not in doc.text and "\r" not in doc.text
    assert "most mail" in doc.text
    assert "Coverage report" not in doc.text  # bot comment dropped
    assert "someone" not in doc.text  # no logins kept
    assert all("token" not in r.headers.get("authorization", "") for r in calls)
    assert calls[0].headers["user-agent"].startswith("ceteris")
    assert "@" not in calls[0].headers["user-agent"]


def test_issue_link_that_is_really_a_pr_is_labelled_a_pr():
    [doc] = fetch_github("acme/app#12", http=routes())
    assert doc.kind == "pull" and doc.title.startswith("Pull request #12")


def test_issue_without_comments_makes_no_comment_call():
    calls = []
    [doc] = fetch_github("acme/app#7", http=routes(calls=calls))
    assert doc.kind == "issue"
    assert not any(r.url.path.endswith("/comments") for r in calls)


def test_release_and_latest_and_dedup():
    docs = fetch_github("https://github.com/acme/app/releases/tag/v4.2 acme/app", http=routes())
    assert [d.kind for d in docs] == ["release"]  # the latest list repeats v4.2
    assert docs[0].text.startswith("4.2\n\nSmart Inbox")


def test_repo_metadata_fetched_once_per_repo():
    calls = []
    fetch_github("acme/app#7 acme/app#12", http=routes(calls=calls))
    assert sum(r.url.path == "/repos/acme/app" for r in calls) == 1


def test_private_repo_refused_even_with_token():
    calls = []
    http = routes({"/repos/acme/app": {"private": True}}, calls=calls)
    with pytest.raises(GitHubError, match="private"):
        fetch_github("acme/app#7", token="t0k", http=http)
    assert len(calls) == 1


def test_token_sent_but_never_in_errors():
    calls = []
    http = routes({"/repos/acme/app": httpx.Response(401, json={})}, calls=calls)
    with pytest.raises(GitHubError) as e:
        fetch_github("acme/app#7", token="secret-value", http=http)
    assert calls[0].headers["authorization"] == "Bearer secret-value"
    assert "secret-value" not in str(e.value)


def test_not_found_message():
    with pytest.raises(GitHubError, match="only reads public"):
        fetch_github("acme/app#99", http=routes())


def test_rate_limit_message():
    limited = httpx.Response(
        403, json={}, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "0"}
    )
    with pytest.raises(GitHubError, match="hourly limit.*GITHUB_TOKEN"):
        fetch_github("acme/app#7", http=routes({"/repos/acme/app": limited}))


def test_timeout_message():
    def boom(req):
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(GitHubError, match="didn't respond"):
        fetch_github("acme/app#7", http=httpx.Client(transport=httpx.MockTransport(boom)))


def test_long_documents_share_the_budget_and_are_flagged():
    long_pr = {**PR, "body": ("A sentence about rollout. " * 400), "comments": 0}
    docs = fetch_github(
        "acme/app#12 acme/app#7",
        http=routes({"/repos/acme/app/issues/12": {**long_pr, "pull_request": {}}}),
        max_chars=2000,
    )
    assert docs[0].truncated and len(docs[0].text) <= 1000
    assert docs[0].text.endswith(".")
    assert not docs[1].truncated


# ---------- the agent cites each quote to the document that contains it ----------

DF = pd.DataFrame({"plan": ["free", "pro"], "got_inbox": [0, 1], "retained": [0, 1]})


def reply(quotes, kind="targeted", drivers=("plan",)):
    return json.dumps(
        {
            "assignment_type": kind,
            "quotes": list(quotes),
            "selection_on": list(drivers),
            "explanation": "e",
            "ambiguities": [],
        }
    )


def docs():
    return fetch_github("acme/app#12 https://github.com/acme/app/issues/7", http=routes())


def test_each_quote_is_cited_to_its_own_item():
    fake = FakeProvider(
        [
            reply(
                [
                    "We enable Smart Inbox for Pro workspaces only.",
                    "Dark mode ships to everyone on 1 March.",
                ]
            )
        ]
    )
    d = draft_rollout_docs(fake, docs(), DF, treatment="got_inbox")
    urls = [e.url_or_path for e in d.story.evidence]
    assert urls == ["https://github.com/acme/app/pull/12", "https://github.com/acme/app/issues/7"]
    assert {e.source for e in d.story.evidence} == {"github"}
    assert "[Document 2: Issue #7" in fake.calls[0]["prompt"]


def test_quote_spanning_two_documents_is_rejected():
    span = "Pro accounts were picked because they have the most mail. Roll out dark mode"
    fake = FakeProvider([reply([span]), reply([span])])
    with pytest.raises(RolloutAgentError, match="not found"):
        draft_rollout_docs(fake, docs(), DF, treatment="got_inbox")
    assert "each from a single document" in fake.calls[1]["prompt"]


def test_quote_matching_only_a_header_is_rejected():
    header = "[Document 2: Issue #7: Roll out dark mode"
    fake = FakeProvider([reply([header]), reply([header])])
    with pytest.raises(RolloutAgentError):
        draft_rollout_docs(fake, docs(), DF, treatment="got_inbox")


def test_combined_text_over_limit_is_refused():
    from ceteris.connectors import SourceDoc

    big = [SourceDoc("github", "issue", f"u{i}", "t", "x" * 7000) for i in range(2)]
    with pytest.raises(RolloutAgentError, match="characters"):
        draft_rollout_docs(FakeProvider([]), big, DF, treatment="got_inbox")
