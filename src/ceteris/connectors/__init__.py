"""Sources of rollout text. Each returns SourceDoc items the rollout agent can cite one by one."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SourceDoc:
    source: Literal["text", "github", "flags"]
    kind: str  # "notes", "pull", "issue", "release"
    url: str  # what a citation points at
    title: str
    text: str  # what quotes are checked against (title included)
    truncated: bool = False
