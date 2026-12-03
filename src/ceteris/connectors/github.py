"""GitHub connector (T12, ADR-008): public PRs, issues and releases -> SourceDoc items.

- Only https://api.github.com is called, and only after owner/repo pass a strict pattern.
- Public repositories only, even with a token.
- Logins and bot comments are dropped; HTML comments (PR templates) are stripped.
- GITHUB_TOKEN is optional; it is never logged, returned, or put in an error message.
"""

import re
import time
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import quote

import httpx

from ceteris.connectors import SourceDoc

API = "https://api.github.com"
MAX_REFS = 5
LATEST_RELEASES = 3
MAX_COMMENTS = 30
TIMEOUT_S = 20.0

_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_REPO = r"(?!\.+(?:$|[/#]))[A-Za-z0-9._-]{1,100}"  # not "." or ".."
_URL = re.compile(
    rf"^https?://(?:www\.)?github\.com/(?P<owner>{_NAME})/(?P<repo>{_REPO})"
    r"(?:/(?P<rest>[^?#]*))?(?:[?#].*)?$"
)
_SHORT = re.compile(rf"^(?P<owner>{_NAME})/(?P<repo>{_REPO})(?:#(?P<num>\d{{1,9}}))?$")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


class GitHubError(RuntimeError):
    """A plain-English problem the person can act on."""


@dataclass(frozen=True)
class Ref:
    owner: str
    repo: str
    kind: str  # "pull", "issue", "item" (issue or PR), "release", "latest"
    key: str = ""  # number or tag


def _user_agent() -> str:
    try:
        return f"ceteris/{version('ceteris')}"
    except PackageNotFoundError:
        return "ceteris"


def parse_ref(raw: str) -> Ref:
    s = raw.strip().rstrip("/")
    m = _SHORT.match(s)
    if m:
        owner, repo, num = m["owner"], m["repo"], m["num"]
        return Ref(owner, repo, "item", num) if num else Ref(owner, repo, "latest")
    m = _URL.match(s)
    if not m:
        raise GitHubError(
            f"'{raw[:80]}' isn't a GitHub link. Use a PR, issue or release link, or owner/repo."
        )
    owner, repo = m["owner"], m["repo"].removesuffix(".git")
    parts = [p for p in (m["rest"] or "").split("/") if p]
    if not parts or parts == ["releases"]:
        return Ref(owner, repo, "latest")
    if len(parts) >= 2 and parts[0] in ("pull", "issues") and parts[1].isdigit():
        return Ref(owner, repo, "pull" if parts[0] == "pull" else "item", parts[1])
    if len(parts) >= 3 and parts[:2] == ["releases", "tag"]:
        return Ref(owner, repo, "release", "/".join(parts[2:]))
    raise GitHubError(
        f"'{raw[:80]}' isn't a PR, issue or release link. "
        "Example: https://github.com/owner/repo/pull/123"
    )


def parse_refs(text: str) -> list[Ref]:
    raws = [r for r in re.split(r"[\s,]+", text) if r]
    if not raws:
        raise GitHubError("Paste at least one GitHub link.")
    if len(raws) > MAX_REFS:
        raise GitHubError(f"Paste at most {MAX_REFS} GitHub links at a time.")
    refs: list[Ref] = []
    for r in raws:
        ref = parse_ref(r)
        if ref not in refs:
            refs.append(ref)
    return refs


def _clean(body: str | None) -> str:
    text = _HTML_COMMENT.sub("", body or "").replace("\r\n", "\n")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class _Client:
    def __init__(self, http: httpx.Client, token: str | None) -> None:
        self.http = http
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": _user_agent(),
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.checked: set[tuple[str, str]] = set()

    def get(self, path: str, what: str, params: dict | None = None):
        try:
            r = self.http.get(API + path, headers=self.headers, params=params, timeout=TIMEOUT_S)
        except httpx.TimeoutException as e:
            raise GitHubError(f"GitHub didn't respond within {TIMEOUT_S:.0f} seconds.") from e
        except httpx.HTTPError as e:
            raise GitHubError(f"Couldn't reach GitHub ({type(e).__name__}).") from e
        if r.status_code == 200:
            return r.json()
        if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
            reset = r.headers.get("x-ratelimit-reset", "")
            wait = ""
            if reset.isdigit():
                wait = (
                    f" Try again in about {max(1, (int(reset) - int(time.time())) // 60 + 1)} min,"
                )
            raise GitHubError(
                "GitHub's hourly limit for this computer is used up."
                f"{wait or ' Try again later,'} or add a GITHUB_TOKEN to .env for a higher limit."
            )
        if r.status_code == 401:
            raise GitHubError("GitHub rejected the GITHUB_TOKEN in .env. Fix or remove it.")
        if r.status_code == 404:
            raise GitHubError(
                f"Couldn't find {what}. Check the link; Ceteris only reads public repositories."
            )
        raise GitHubError(f"GitHub returned an error ({r.status_code}) for {what}.")

    def ensure_public(self, owner: str, repo: str) -> None:
        if (owner, repo) in self.checked:
            return
        meta = self.get(f"/repos/{owner}/{repo}", f"the repository {owner}/{repo}")
        if meta.get("private", True):
            raise GitHubError(
                f"{owner}/{repo} is private. Ceteris only reads public repositories; "
                "paste the relevant text instead."
            )
        self.checked.add((owner, repo))

    def comments(self, owner: str, repo: str, num: str) -> list[str]:
        items = self.get(
            f"/repos/{owner}/{repo}/issues/{num}/comments",
            f"the comments on #{num}",
            {"per_page": MAX_COMMENTS},
        )
        out = []
        for c in items:
            if (c.get("user") or {}).get("type") == "Bot":
                continue
            body = _clean(c.get("body"))
            if body:
                out.append(body)
        return out


def _compose(title: str, body: str, comments: list[str], budget: int) -> tuple[str, bool]:
    parts = [title.strip()]
    if body:
        parts.append(body)
    parts += [f"Comment:\n{c}" for c in comments]
    text = "\n\n".join(parts)
    if len(text) <= budget:
        return text, False
    cut = text[:budget]
    # End on a paragraph or sentence boundary so a cut never creates half-sentences to quote.
    for sep in ("\n\n", "\n", ". "):
        i = cut.rfind(sep)
        if i > budget // 2:
            cut = cut[: i + (1 if sep == ". " else 0)]
            break
    return cut.rstrip(), True


def _item(c: _Client, ref: Ref, budget: int) -> SourceDoc:
    o, r, n = ref.owner, ref.repo, ref.key
    if ref.kind == "pull":
        data = c.get(f"/repos/{o}/{r}/pulls/{n}", f"pull request #{n} in {o}/{r}")
        kind = "pull"
    else:
        data = c.get(f"/repos/{o}/{r}/issues/{n}", f"issue #{n} in {o}/{r}")
        kind = "pull" if "pull_request" in data else "issue"
    comments = c.comments(o, r, n) if data.get("comments", 0) else []
    text, cut = _compose(data.get("title") or f"#{n}", _clean(data.get("body")), comments, budget)
    label = "Pull request" if kind == "pull" else "Issue"
    return SourceDoc(
        "github", kind, data["html_url"], f"{label} #{n}: {data.get('title', '')}", text, cut
    )


def _release(data: dict, budget: int) -> SourceDoc:
    title = data.get("name") or data.get("tag_name") or "release"
    text, cut = _compose(title, _clean(data.get("body")), [], budget)
    return SourceDoc("github", "release", data["html_url"], f"Release {title}", text, cut)


def fetch_github(
    refs_text: str,
    token: str | None = None,
    http: httpx.Client | None = None,
    max_chars: int = 11_000,
) -> list[SourceDoc]:
    """Fetch the items named in `refs_text`. Each document gets an equal share of `max_chars`."""
    refs = parse_refs(refs_text)
    n_docs = sum(LATEST_RELEASES if r.kind == "latest" else 1 for r in refs)
    budget = max_chars // n_docs
    owned = http is None
    http = http or httpx.Client(follow_redirects=False)
    try:
        c = _Client(http, token)
        docs: list[SourceDoc] = []
        for ref in refs:
            c.ensure_public(ref.owner, ref.repo)
            if ref.kind == "release":
                data = c.get(
                    f"/repos/{ref.owner}/{ref.repo}/releases/tags/{quote(ref.key, safe='')}",
                    f"the release '{ref.key}' in {ref.owner}/{ref.repo}",
                )
                docs.append(_release(data, budget))
            elif ref.kind == "latest":
                items = c.get(
                    f"/repos/{ref.owner}/{ref.repo}/releases",
                    f"releases in {ref.owner}/{ref.repo}",
                    {"per_page": LATEST_RELEASES},
                )
                if not items:
                    raise GitHubError(
                        f"{ref.owner}/{ref.repo} has no releases. Link a PR or issue instead."
                    )
                docs += [_release(d, budget) for d in items]
            else:
                docs.append(_item(c, ref, budget))
        seen: set[str] = set()
        return [d for d in docs if not (d.url in seen or seen.add(d.url))]
    finally:
        if owned:
            http.close()
