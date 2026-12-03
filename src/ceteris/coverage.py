# ruff: noqa: E501
"""What Ceteris could and couldn't see on a run (usage spec, section 4).

Every readout ends with this list, so a reader knows what the answer rests on and what to connect or
export next. It reports facts only: what was read, which named drivers have no column, and which
kinds of source weren't available. It never guesses where missing data lives.
"""

import re
from dataclasses import dataclass, field

# Source kinds a team might hold rollout or outcome data in, and whether this version can read them.
SOURCES = {
    "github": "GitHub (public PRs, issues, releases): available, not linked on this run",
    "warehouse": (
        "A database or warehouse: SQLite can be queried read-only from the command line "
        "(--sqlite); BigQuery and Snowflake aren't connected yet, so export a CSV"
    ),
    "flags": (
        "A feature-flag tool's targeting rules: GrowthBook exports can be read from the command "
        "line (--flags); for other tools, paste the rule as notes"
    ),
    "tickets": "Tickets (Jira, Linear): not supported yet; paste the relevant ticket as notes",
    "chat": "Chat (Slack): not supported yet; paste the relevant thread as notes",
}


@dataclass
class Coverage:
    read: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    not_connected: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """Markdown section body."""
        out = ["**Read on this run:**"] + [f"- {x}" for x in self.read]
        if self.missing:
            out += ["", "**Looked for and not found:**"] + [f"- {x}" for x in self.missing]
        out += ["", "**Not connected:**"] + [f"- {x}" for x in self.not_connected]
        return out

    def as_dict(self) -> dict:
        return {"read": self.read, "missing": self.missing, "not_connected": self.not_connected}


def build_coverage(
    columns: list[str],
    n_rows: int,
    drivers: list[str],
    assignment_type: str,
    documents: list[tuple[str, str, str]] = (),  # (source, title, url)
    data_name: str = "the uploaded table",
) -> Coverage:
    """`drivers` are the factors the rollout story says decided who got the change, as named
    there (before any column matching), so a driver with no column is reported, not hidden."""
    cov = Coverage()
    cov.read.append(f"Data: {data_name}, {n_rows:,} rows and {len(columns)} columns.")
    seen = set()
    for source, title, url in documents:
        if url in seen:
            continue
        seen.add(url)
        names = {"text": "your notes", "flags": "the feature flag", "github": "GitHub"}
        where = names.get(source, source)
        link = f" ({url})" if url and url != title else ""
        cov.read.append(f"Rollout evidence from {where}: {title or url}{link}")
    if not documents:
        cov.read.append(
            "Rollout evidence: none read from a document; the rollout type was stated by a person."
        )

    by_lower = {c.lower(): c for c in columns}
    for d in (
        drivers if assignment_type != "randomized" else []
    ):  # chance decided: no column to find
        if d.lower() not in by_lower:
            cov.missing.append(
                f"'{d}' decided who got the change, but no column in the data measures it. "
                "Export it from the system that records it, or Ceteris can't give a number."
            )
    if assignment_type == "unknown":
        cov.missing.append(
            "How people were chosen for the change: nothing read says. Link the launch PR, ticket "
            "or flag rule."
        )

    used = {s for s, _, _ in documents}
    for (
        _,
        title,
        _,
    ) in documents:  # files exported from these tools were read, so don't call them missing
        used |= {"chat"} if title.startswith("slack-") else set()
        used |= {"tickets"} if re.match(r"(ENG-\d+|ticket-)", title) else set()
    cov.not_connected = [text for kind, text in SOURCES.items() if kind not in used]
    return cov
