# ruff: noqa: E501  (HTML)
"""Stamps the shared parts (head tags, header, footer, sitemap) into every page of the site, so they never drift.

    uv run python scripts/site_shell.py          # write
    uv run python scripts/site_shell.py --check  # say which pages are out of date (a test runs this)

The pages stay plain HTML files that can be opened and edited by hand; only these parts are written by this script.
"""

import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "src" / "ceteris" / "web" / "site"
URL = "https://ceteris.onrender.com"
CODE = "https://github.com/pulkitaggarwal08/ceteris-agent"

PAGES = {  # file: (address, title, description)
    "index.html": ("/", "Ceteris: did your launch work?", "You shipped without an A/B test. Add a spreadsheet and see whether the launch changed your numbers, and by about how much, or be told plainly that your data can't tell. Free, no account."),
    "check.html": ("/check", "Check your launch: Ceteris", "Add one file, answer a few questions, and see whether your launch changed your numbers, even if everybody got it. Free, no account, nothing stored."),
    "how-to-use.html": ("/how-to-use.html", "How Ceteris works", "Which file to bring, how the comparison is made, how to read the answer, and what it can't tell you."),
    "faq.html": ("/faq.html", "Questions about Ceteris", "Short answers about your data, trust, limits and how the numbers are worked out."),
    "download.html": ("/download.html", "Run Ceteris on your own computer", "Install Ceteris with one command and check launches without sending your file anywhere."),
    "privacy.html": ("/privacy.html", "Privacy and small print: Ceteris", "What the website does with your file, what is counted, and for how long anything is kept."),
    "replay.html": ("/replay.html", "Recorded examples: Ceteris", "Three recorded examples on a made-up shop, step by step, including one it got wrong."),
    "404.html": ("", "Page not found: Ceteris", "That page doesn't exist."),
}  # fmt: skip

MARK = '<svg class="mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false"><rect width="32" height="32" rx="9" fill="currentColor"/><rect x="7" y="10" width="13" height="4.2" rx="2.1" fill="var(--on-mark)"/><rect x="7" y="17.8" width="18.5" height="4.2" rx="2.1" fill="var(--on-mark)"/></svg>'
NAV = [("how-to-use.html", "How it works"), ("index.html#record", "Track record"), ("faq.html", "Questions"), ("download.html", "Install")]  # fmt: skip


def head(name: str) -> str:
    path, title, text = PAGES[name]
    share = (
        f'''<link rel="canonical" href="{URL}{path}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Ceteris">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{text}">
<meta property="og:url" content="{URL}{path}">
<meta property="og:image" content="{URL}/share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Did your launch work? Just comparing says +13.7 points. Ceteris says +5.7. Made-up example.">
<meta name="twitter:card" content="summary_large_image">
'''
        if path
        else '<meta name="robots" content="noindex">\n'
    )
    script = '<script src="check.js" defer></script>\n' if name == "check.html" else ""
    return f'''<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{text}">
<meta name="color-scheme" content="light">
{share}<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="site.css">
<script src="site.js" defer></script>
{script}</head>'''


def header(name: str) -> str:
    here = lambda href: ' aria-current="page"' if href == name else ""  # noqa: E731
    links = "".join(f'<a href="{h}"{here(h)}>{t}</a>' for h, t in NAV)
    now = ' aria-current="page"' if name == "check.html" else ""
    return f'''<header class="site-head"><div class="wrap">
  <a class="logo" href="index.html">{MARK}<span>Ceteris</span></a>
  <button class="menu" type="button" aria-expanded="false" aria-controls="site-nav">Menu</button>
  <nav id="site-nav" class="site-nav" aria-label="Main">{links}<a class="btn ink small" href="check"{now}>Check your launch</a></nav>
</div></header>'''


FOOTER = f'''<footer class="site-foot"><div class="wrap">
  <div class="foot-cols">
    <nav aria-label="Use it"><h2>Use it</h2><a href="check">Check your launch</a><a href="download.html">Install</a><a href="how-to-use.html">How it works</a></nav>
    <nav aria-label="Look closer"><h2>Look closer</h2><a href="index.html#record">Track record</a><a href="replay.html">Recorded examples</a><a href="app">Made-up shop</a></nav>
    <nav aria-label="Fine print"><h2>Fine print</h2><a href="faq.html">Questions</a><a href="privacy.html">Privacy</a><a href="privacy.html#small-print">Small print</a></nav>
    <p class="foot-note">Free and open source (Apache-2.0), on <a href="{CODE}">GitHub</a>. Built by one person, and early: expect rough edges. Every made-up example is labelled as made up.</p>
  </div>
  <p class="foot-word" aria-hidden="true">Ceteris</p>
</div></footer>'''


def stamp(name: str, page: str) -> str:
    page = re.sub(r"<head>.*?</head>", lambda _: head(name), page, count=1, flags=re.S)
    for part, new in (("header", header(name)), ("footer", FOOTER)):
        old = rf'<{part} class="site-{"head" if part == "header" else "foot"}">.*?</{part}>'
        page = re.sub(old, lambda _, new=new: new, page, count=1, flags=re.S)
    if name == "404.html":  # shown at any address, so its links must start at the root
        page = re.sub(r'(href|src)="(?!https?:|/|#)', r'\1="/', page)
    return page


def outputs() -> dict[Path, str]:
    out = {SITE / n: stamp(n, (SITE / n).read_text()) for n in PAGES}
    urls = "\n".join(f"  <url><loc>{URL}{p}</loc></url>" for p, *_ in PAGES.values() if p)
    out[SITE / "sitemap.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n'
    )
    out[SITE / "robots.txt"] = (
        f"User-agent: *\nDisallow: /app\nDisallow: /api/\nSitemap: {URL}/sitemap.xml\n"
    )
    return out


def main() -> int:
    old = [p for p, text in outputs().items() if not p.exists() or p.read_text() != text]
    if "--check" in sys.argv:
        print("\n".join(f"out of date: {p.name}" for p in old) or "all pages match")
        return bool(old)
    for p in old:
        p.write_text(outputs()[p])
        print("wrote", p.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
