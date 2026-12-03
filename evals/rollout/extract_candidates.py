"""Turn saved page scrapes (Firecrawl JSON with a `markdown` field) into candidate rollout
paragraphs for the T11 eval set.

Cleaning is deterministic and only removes markup: images, link targets, emphasis marks, edit
links and footnote markers. The words are the source's own. Usage:

    uv run python -m evals.rollout.extract_candidates OUT.jsonl SCRAPE.json [SCRAPE.json ...]
"""

import json
import re
import sys

KEYWORDS = re.compile(
    r"\b(random(ly)?|A/B|control group|test group|treatment group|opt(ed)?[- ]?(in|out)|"
    r"preference|beta feature|by default|pilot|early adopter|deploy(ed|ing|ment)?|"
    r"roll(ed|ing)? ?out|"
    r"percent|%|first|gradual(ly)?|available (to|for|at)|enabled? (for|on)|newcomers|logged-in|"
    r"logged-out|anonymous)\b",
    re.I,
)


def clean(md: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)  # images
    s = re.sub(r"\\\[ ?\[edit\]\([^)]*\)\\\]", "", s)  # [edit] links
    for _ in range(2):  # links, including nested image-in-link leftovers
        s = re.sub(r"\[([^\]]*)\]\((?:[^()]|\([^)]*\))*\)", r"\1", s)
    s = re.sub(r"\[\d+\]|\\\[\d+\\\]", "", s)  # footnote markers
    s = s.replace("**", "").replace("\\_", "_").replace("\\", "")
    s = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", s)
    return s


def paragraphs(md: str) -> list[str]:
    out = []
    for block in re.split(r"\n\s*\n", clean(md)):
        text = re.sub(r"^\s*[-*]\s+", "", block.strip())
        text = re.sub(r"\s+", " ", text).strip()
        if 120 <= len(text) <= 900 and not text.startswith(("|", "#")) and text.count(" ") > 15:
            out.append(text)
    return out


def main(out_path: str, files: list[str]) -> None:
    n = 0
    with open(out_path, "w") as out:
        for f in files:
            with open(f) as fh:
                d = json.load(fh)
            url = d["metadata"].get("sourceURL") or d["metadata"].get("url")
            for i, p in enumerate(paragraphs(d.get("markdown", ""))):
                if KEYWORDS.search(p):
                    out.write(json.dumps({"url": url, "para": i, "text": p}) + "\n")
                    n += 1
    print(f"{n} candidate paragraphs from {len(files)} pages -> {out_path}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
