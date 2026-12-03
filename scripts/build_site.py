# ruff: noqa: E501  (page text)
"""Build the launch site's pages (ADR-045, redesigned in ADR-047) into src/ceteris/web/site/.

    uv run python scripts/build_site.py                     # served by `ceteris serve --hosted` itself
    uv run python scripts/build_site.py --out DIR --app-url URL   # a copy for another host (Netlify)

Plain HTML with no inline scripts or styles and no third-party requests; `site.css` and `site.js` sit next to
the pages. The replay's data comes from `scripts/build_demo_page.py <run>.jsonl src/ceteris/web/site/replay-data.json`.
Results on the made-up shop are labelled as such wherever they appear.

Writing rules for every page: plain words a product manager uses; no statistics terms in the main text (they may
appear in a "for analysts" detail); say what happens, not how clever it is.
"""

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "ceteris" / "web" / "site"
REPLAY = "replay.html"

NAV = [
    ("how-to-use.html", "How it works"),
    ("replay.html", "Examples"),
    ("index.html#record", "Track record"),
    ("download.html", "Your own data"),
    ("faq.html", "Questions"),
]

# The mark: two bars of equal start, the lower one longer. "All else equal" (ceteris paribus), and the one
# difference that a launch made. Used in the nav, the footer and the favicon.
MARK = (
    '<svg class="mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">'
    '<rect width="32" height="32" rx="9" fill="currentColor"/>'
    '<rect x="7" y="10" width="13" height="4.2" rx="2.1" fill="var(--on-mark)"/>'
    '<rect x="7" y="17.8" width="18.5" height="4.2" rx="2.1" fill="var(--on-mark)"/></svg>'
)
WORDMARK = MARK + "<span>Ceteris</span>"
FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" fill="#000d10"/>'
    '<rect x="7" y="10" width="13" height="4.2" rx="2.1" fill="#ffffff"/>'
    '<rect x="7" y="17.8" width="18.5" height="4.2" rx="2.1" fill="#ffffff"/></svg>'
)


def head(title: str, description: str, current: str, try_label: str) -> str:
    here = ' aria-current="page"'
    links = "".join(
        f'<a href="{href}"{here if href == current else ""}>{text}</a>' for href, text in NAV
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<meta name="color-scheme" content="light">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="site.css">
<script src="site.js" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-head"><div class="wrap">
  <a class="logo" href="index.html">{WORDMARK}</a>
  <button class="menu" type="button" aria-expanded="false" aria-controls="site-nav">Menu</button>
  <nav id="site-nav" class="site-nav" aria-label="Main">{links}<a class="btn ink small" href="app">{try_label}</a></nav>
</div></header>
<main id="main">
"""


FOOT = """</main>
<footer class="site-foot"><div class="wrap">
  <div class="foot-cols">
    <nav aria-label="Product"><h2>Product</h2><a href="how-to-use.html">How it works</a><a href="replay.html">Examples</a><a href="app">{TRY}</a></nav>
    <nav aria-label="Use it"><h2>Use it</h2><a href="download.html">Your own data</a><a href="faq.html">Questions</a></nav>
    <nav aria-label="Trust"><h2>Trust</h2><a href="index.html#record">Track record</a><a href="privacy.html">Privacy</a></nav>
    <p class="foot-note">Ceteris is in testing. Results on the made-up shop are labelled as made up.</p>
  </div>
  <p class="foot-word" aria-hidden="true">Ceteris</p>
</div></footer>
</body>
</html>
"""

RULER = """
<figure class="ruler" aria-labelledby="ruler-cap"><div class="scale">
  <svg viewBox="0 0 1200 120" preserveAspectRatio="none" role="img" aria-label="A measuring scale from minus 4 to plus 6 points. The reading is plus 2.8, most likely between plus 1.4 and plus 4.1.">
    <g class="ticks">{TICKS}</g>
    <line class="zero" x1="480" y1="18" x2="480" y2="96"/>
  </svg>
  <span class="interval" aria-hidden="true"></span><span class="reading" aria-hidden="true"></span></div>
  <div class="ruler-labels" aria-hidden="true">{LABELS}</div>
  <figcaption id="ruler-cap"><span class="r-num">+2.8</span><span class="r-txt">more customers ordering, out of every 100, after the new checkout: 64.0 with the old one, 66.8 with the new.<br>Probably between +1.4 and +4.1. <em>Made-up shop.</em></span></figcaption>
</figure>
"""


def ruler() -> str:
    """The hero object: a measuring scale from -4 to +6 points, 120 px per point, ticks every 0.2."""
    ticks = []
    for i in range(0, 51):
        x = i * 24
        major = i % 5 == 0
        ticks.append(
            f'<line class="{"maj" if major else "min"}" x1="{x}" y1="{30 if major else 42}" x2="{x}" y2="{82 if major else 70}"/>'
        )
    labels = "".join(
        f'<span class="tl{" z" if v == 0 else ""}" data-x="{(v + 4) * 10}">{"+" if v > 0 else ""}{v}</span>'
        for v in range(-4, 7)
    )
    return RULER.replace("{TICKS}", "".join(ticks)).replace("{LABELS}", labels)


INDEX = """
<section class="hero">
  <div class="wrap hero-top">
    <h1>Did your<br>launch work.</h1>
    <div class="hero-side">
      <p>Ceteris reads your launch notes and data exports, measures what the launch changed, and says plainly when your data can't tell.</p>
      <div class="actions"><a class="btn ink" href="app">{TRY}</a><a class="btn ghost" href="how-to-use.html">How it works</a></div>
    </div>
  </div>
  <div class="wrap">{RULER}</div>
  <p class="side-label" aria-hidden="true">Ceteris paribus · all else equal</p>
  <p class="hero-word" aria-hidden="true">Ceteris</p>
</section>

<section class="band" aria-labelledby="two-title"><div class="wrap split">
  <h2 id="two-title">A dashboard can be right and still fool you.</h2>
  <div class="pair">
    <article class="block">
      <p class="eyebrow">The dashboard says</p>
      <h3>Orders +22% since smart search.</h3>
      <p>Split it by country: India +71%, Brazil +2%. India got free shipping on the same day.</p>
      <p>Ceteris looks for that. Here it answers "your data can't tell". That was too careful: in this made-up shop smart search did help a little.</p>
      <p class="fine">Made-up shop, so the truth is known.</p>
    </article>
    <article class="block featured">
      <p class="eyebrow">Did the win-back email bring customers back?</p>
      <h3>Your data can't tell.</h3>
      <p>Emailed customers ordered less than the rest. They were also picked because they were about to leave, by a score that isn't in the data. So no comparison is fair.</p>
      <p><strong>Next time:</strong> send it to a random half of the list, and compare the halves after four weeks.</p>
      <p class="fine">Made-up shop. The email did help; a quick count would have said it hurt.</p>
    </article>
    <article class="block">
      <p class="eyebrow">Did the new checkout work?</p>
      <h3>Yes: about 3 more of every 100 customers ordered.</h3>
      <p>64.0 of every 100 ordered within 28 days with the old checkout, 66.8 with the new one. Customers were split at random, so the groups were alike.</p>
      <p class="fine">Made-up shop. True answer: 3.5 more. An A/B tool can do this one too.</p>
    </article>
  </div>
</div></section>

<section class="band" aria-labelledby="how-title"><div class="wrap split">
  <h2 id="how-title">How it works.</h2>
  <ol class="grid4">
    <li><span class="n">01</span><h3>Finds the launch</h3><p>In your notes, tickets and feature flags, with its date.</p></li>
    <li><span class="n">02</span><h3>Learns who got it, and why</h3><p>A random test, chosen customers, or some markets first. It quotes the line that says so.</p></li>
    <li><span class="n">03</span><h3>Compares fairly</h3><p>Ordinary code builds the comparison and computes every number. The AI never sees your rows.</p></li>
    <li><span class="n">04</span><h3>Tries to break it</h3><p>Any failed check means no number, and a plan for measuring the next launch.</p></li>
  </ol>
</div></section>

<section class="band" aria-labelledby="where-title"><div class="wrap split">
  <h2 id="where-title">What you can use today.</h2>
  <div class="pair">
    <div class="block"><h3>On the web</h3><p>{WEB_FILES}</p><p>You can open every row, ticket and message it uses. Google's free AI sees column names, category labels, totals and the notes it reads, never rows.</p><p class="fine">Best for seeing how it works.</p></div>
    <div class="block"><h3>Your own data</h3><p>Files you export, on your own computer. Your rows stay there; names, totals and notes go to the AI company. There are no live connections to Jira, Slack or a warehouse.</p><p class="fine">For testers only, for now.</p></div>
  </div>
</div></section>

<section class="band dark" id="record" aria-labelledby="record-title"><div class="wrap split">
  <h2 id="record-title">Track record.</h2>
  <div>
    <p class="lede">Tested on real experiments where the true answer is known. The pass mark was written down before each test, and failures stay listed.</p>
    <table class="record">
      <thead><tr><th scope="col">Test</th><th scope="col">What happened</th><th scope="col">Result</th></tr></thead>
      <tbody>
        <tr><td>Email test, 64,000 real customers</td><td>Its range included the true effect</td><td>Right</td></tr>
        <tr><td>Email to chosen customers, reason in the data</td><td>Right in 19 of 20 samples</td><td>Right</td></tr>
        <tr><td>Reason missing from the data, written in the notes</td><td>Refused in 20 of 20</td><td>Right</td></tr>
        <tr><td>Reason missing from data and notes</td><td>Wrong in 20 of 20. The known limit</td><td class="bad">Wrong</td></tr>
        <tr><td>Job-training study, a classic trap</td><td>Refused, where a naive comparison is badly wrong</td><td>Right</td></tr>
        <tr><td>Blind test on three unseen datasets</td><td>Missed the pass mark set in advance: 19 of 21</td><td class="bad">Missed</td></tr>
        <tr><td>Launches to one market on a date</td><td>Right 3 of 3; new, and refuses often</td><td>Early</td></tr>
        <tr><td>Full runs on an unseen made-up company</td><td>1 confidently wrong answer in 20</td><td>Good</td></tr>
      </tbody>
    </table>
    <details class="analysts"><summary>Details for analysts</summary><p>Real-data tests use randomised experiments (Hillstrom email, LaLonde NSW against CPS and PSID controls) and samples drawn from them so that who got the change depends on known traits. Methods: difference in means for random tests, doubly robust (AIPW) estimates for targeted sends, adjusted difference-in-differences for dated launches. Checks: placebo outcomes, covariate balance, overlap, pre-trends, placebo groups and sensitivity. The made-up companies were written by the same author as Ceteris, so they test the workflow, not the statistics.</p></details>
  </div>
</div></section>

<section class="closing" aria-labelledby="cta-title"><div class="wrap">
  <h2 id="cta-title">Check a launch you already shipped.</h2>
  <div class="actions"><a class="btn ink" href="app">{TRY}</a><a class="btn ghost" href="download.html">Use your own data</a></div>
</div></section>
"""

HOWTO = """
<div class="wrap doc">
  <header class="page-head"><p class="kicker">How it works</p><h1>From a question to an answer you can defend</h1>
  <p class="lead">Ceteris answers one kind of question: did a change you made to your product move a number you care about? Here is what it does, and what you need.</p></header>

  <h2>What you give it</h2>
  <ul class="plain">
    <li><strong>A table of customers</strong> (or accounts), one row each, with things like plan, country and signup date.</li>
    <li><strong>What they did</strong>, such as orders or sessions: one row per event, with the customer and a date.</li>
    <li><strong>Who saw the feature</strong>, if you have it. An export from your feature-flag tool is exactly this.</li>
    <li><strong>Launch notes</strong>: tickets, release notes, Slack messages. These say how people got the change.</li>
  </ul>
  <p>Exports as CSV files are enough. It doesn't connect to your systems.</p>

  <h2>What it does</h2>
  <ol class="how">
    <li><span class="n">1</span><div><h3>Finds the launch</h3><p>It searches the notes for the feature and its launch date, then checks the date against the list of who saw it.</p></div></li>
    <li><span class="n">2</span><div><h3>Finds out who got it, and why</h3><p>A random test, a send to chosen customers, or a launch in some markets on a date. It quotes the sentence that says so. If nothing says, it stops and asks.</p></div></li>
    <li><span class="n">3</span><div><h3>Builds a fair comparison</h3><p>For a random test, it compares the two groups directly. When customers were chosen, it compares people who were alike before the launch. For a launch in some markets, it compares how each market changed.</p></div></li>
    <li><span class="n">4</span><div><h3>Checks itself</h3><p>Would it find an effect where there can't be one? Were the groups alike before? Is there anyone like the chosen customers in the other group? Any failed check means no number.</p></div></li>
    <li><span class="n">5</span><div><h3>Answers, or says it can't</h3><p>You get the effect with a likely range, or the reason it can't tell and the smallest random holdout that would settle it next time.</p></div></li>
  </ol>

  <h2>Reading an answer</h2>
  <dl class="defs">
    <div><dt>The answer</dt><dd>How much the launch changed the number, and the range it most likely falls in.</dd></div>
    <div><dt>This rests on</dt><dd>What has to be true for the answer to hold, in one sentence. If you know it isn't true, don't use the answer.</dd></div>
    <div><dt>Checks</dt><dd>Each one passed, failed, or couldn't run, in plain words.</dd></div>
    <div><dt>Other launches</dt><dd>Anything else that reached the same customers at the same time.</dd></div>
    <div><dt>Next time</dt><dd>How many customers to hold back at random, and for how long, to get a clear answer.</dd></div>
  </dl>

  <h2>Planning a launch</h2>
  <p>Before you ship, "Plan a launch" tells you whether the result will be measurable and how small a random holdout can be. It uses no AI.</p>

  <h2>Where to start</h2>
  <p>Try the made-up shop first. Three claims to check: a dashboard that misleads, an email sent to a chosen list, and a plain A/B test.</p>
  <p><a class="btn ink" href="app">{TRY}</a></p>
</div>
"""

DOWNLOAD = """
<div class="wrap doc">
  <header class="page-head"><p class="kicker">Your own data</p><h1>Trying Ceteris on one of your launches</h1>
  <p class="lead">You can't do this alone yet: Ceteris is in testing and the code isn't public. A tester with a copy runs it on a laptop.</p></header>
  <h2>What you would bring</h2>
  <ul class="plain">
    <li><strong>Customers:</strong> one row each, with a random code instead of a name or email.</li>
    <li><strong>What they did:</strong> one row per order or event, with the customer and the date.</li>
    <li><strong>Who got the change:</strong> customer, feature, yes or no, date.</li>
    <li><strong>The launch note:</strong> the ticket or message that says who got it and why.</li>
  </ul>
  <p>Start with a launch whose answer you already trust, such as an old A/B test, and compare.</p>
  <h2>What leaves the laptop</h2>
  <p>Rows stay. Column names, category labels, totals and the notes it reads go to the AI company (Google, or Groq as backup). On a free key they may use that text, so ask whoever looks after your company's data first.</p>
  <p class="callout">The steps below are for testers who have a copy.</p>

  <h2>1. What you need</h2>
  <ul class="plain">
    <li>Python 3.11, 3.12 or 3.13</li>
    <li><a href="https://docs.astral.sh/uv/">uv</a>, a free installer for Python tools</li>
    <li>A free Gemini key from Google AI Studio. It's only needed for asking questions; planning and the examples work without it.</li>
  </ul>
  <h2>2. Install</h2>
  <p>In the folder with your copy:</p>
  <pre><code>uv sync</code></pre>
  <h2>3. Add your key</h2>
  <p>Put this line in a file called <code>.env</code> in the folder <code>~/.ceteris</code>:</p>
  <pre><code>GEMINI_API_KEY=your-key</code></pre>
  <p>Then check that everything is in place. It tells you where the key was found, never the key itself.</p>
  <pre><code>uv run ceteris doctor</code></pre>
  <h2>4. Open it</h2>
  <pre><code>uv run ceteris serve</code></pre>
  <p>Then go to <code>http://127.0.0.1:8765</code> in your browser. It only answers on your own computer.</p>
  <h2>If something goes wrong</h2>
  <p>Run <code>uv run ceteris doctor</code> first: each line says OK or what's wrong. See also <a href="faq.html">Questions</a>.</p>
</div>
"""

FAQS = [
    (
        "data",
        "Does my data leave my computer?",
        "<p>Installed: your data rows never do. The AI receives your question, the names of your tables and columns, the meanings you write, and the notes it reads. Emails, phone numbers and long numbers in notes are masked first. Names and addresses aren't, so leave them out.</p><p>On the web: you can't add files, and the same rule applies to what the AI sees. <a href=\"privacy.html\">Details</a>.</p>",
    ),
    (
        "numbers",
        "Can the AI make up a number?",
        "<p>No. The AI describes which data to use; ordinary code builds the table, computes every number, and refuses a table that counts a customer twice or uses data from after the launch.</p>",
    ),
    (
        "refuse",
        "Why did it say my data can't tell?",
        "<p>Usually one of three reasons: a check failed, your notes say customers were chosen by something that isn't in your data, or nothing says how customers got the change. The answer says which, and how to set up the next launch so it can be measured.</p>",
    ),
    (
        "trust",
        "Can I trust a yes?",
        "<p>As far as what it rests on, which every answer states in one sentence. If something nobody wrote down decided who got the change, the answer can be wrong. The track record on the home page shows this limit.</p>",
    ),
    (
        "assumption",
        "I disagree with an assumption.",
        '<p>Click "Change assumptions", edit it, and run it again. This uses no AI, and the saved result is marked as edited.</p>',
    ),
    (
        "key",
        "Do I need an AI key?",
        "<p>Only to ask questions on an installed copy, and Google's free key works. The web version uses its own key, with a limit per visit.</p>",
    ),
    (
        "model",
        "Which AI does it use?",
        "<p>Google's Gemini (gemini-3.5-flash-lite), picked because it did best in our tests. The AI only reads; it never does the maths.</p>",
    ),
    (
        "csv",
        "My data isn't in CSV.",
        "<p>Save it as CSV from your spreadsheet or warehouse. Excel and other formats aren't read yet.</p>",
    ),
    (
        "slow",
        "Why does a question take a minute?",
        "<p>It reads your notes one at a time before it computes anything. The page shows what it is reading.</p>",
    ),
    (
        "share",
        "How do I share a result?",
        '<p>Open it under "Past results" and choose "Save as a page". You get one file that opens in any browser.</p>',
    ),
    (
        "limits-web",
        "What are the web version's limits?",
        "<p>6 questions per visit, about the made-up shop only. You can't add your own files. Everything is deleted within 3 hours.</p>",
    ),
    ("free", "What does it cost?", "<p>Nothing. It's in testing and there is no paid plan.</p>"),
]

PRIVACY = """
<div class="wrap doc">
  <header class="page-head"><p class="kicker">Privacy</p><h1>What the web version keeps, and for how long</h1>
  <p class="lead">The web version runs the same code as the installed one, on a server we rent for free.</p></header>
  {NOT_LIVE}
  <h2>While you use it</h2>
  <ul class="plain">
    <li>Pressing "Start" makes a private folder on the server for your visit. A cookie holds a random id that points to it, and nothing else.</li>
    <li>Your questions and results are kept in that folder. You can't add your own files. Other visitors can't reach it.</li>
    <li>The AI (Google's Gemini, free tier) receives your question, table and column names, category labels, totals and the notes it reads. Emails, phone numbers and long numbers are masked first. It never receives your data rows; code computes the numbers on the server.</li>
  </ul>
  <h2>When it's deleted</h2>
  <ul class="plain">
    <li>3 hours after you start, or 1 hour after you were last active, whichever comes first;</li>
    <li>at once, when you press "Delete my data";</li>
    <li>whenever the server restarts. There are no backups.</li>
  </ul>
  <h2>Before you type</h2>
  <ul class="plain">
    <li>On Google's free tier, Google may use what it receives to improve its products. Don't type anything confidential.</li>
    <li>For company data, see <a href="download.html">using your own data</a>.</li>
    <li>No accounts, no tracking, no analytics, no ads.</li>
  </ul>
</div>
"""

REPLAY_PAGE = """
<div class="wrap doc wide">
  <header class="page-head"><p class="kicker">Examples · made-up shop</p><h1>Watch it work</h1>
  <p class="lead">Three questions about Marigold Pantry, a made-up shop. Each was asked once and recorded. You see what it searched, the document it opened with the sentence it relied on marked, and the comparison it built. One it got wrong; it stays here on purpose.</p></header>
  <div class="runs" role="tablist" aria-label="Recorded examples" id="runs"></div>
  <section class="run" id="run" role="tabpanel" aria-live="polite"><p class="muted">Loading the recording…</p></section>
  <p class="small muted" id="meta"></p>
  <p class="small muted">The shop and its true effects were made up by the author of Ceteris, so these show how it works, not that it is right on your data. The <a href="index.html#record">track record</a> on real experiments is the evidence for that.</p>
  <noscript><p>The examples need JavaScript.</p></noscript>
</div>
<script src="replay.js" defer></script>
"""


def faq_body() -> str:
    items = "".join(
        f'<details class="faq" id="{key}"><summary>{q}</summary><div>{a}</div></details>'
        for key, q, a in FAQS
    )
    return f"""
<div class="wrap doc">
  <header class="page-head"><p class="kicker">Questions</p><h1>Questions people ask</h1></header>
  <div class="faqs">{items}</div>
</div>
"""


PAGES = {
    "index.html": (
        "Ceteris: did your launch work?",
        "Ceteris tells you how much a product launch changed your numbers, or that your data can't tell, and what to do next time.",
        INDEX,
    ),
    "how-to-use.html": (
        "How Ceteris works",
        "What Ceteris needs, what it does, and how to read an answer.",
        HOWTO,
    ),
    "download.html": (
        "Use your own data",
        "What it takes to try Ceteris on one of your own launches.",
        DOWNLOAD,
    ),
    "faq.html": (
        "Ceteris: questions",
        "Short answers about data, trust, refusals, keys and limits.",
        faq_body(),
    ),
    "privacy.html": (
        "Ceteris web version: privacy",
        "What the web version keeps, for how long, and what the AI sees.",
        PRIVACY,
    ),
    "replay.html": (
        "Ceteris examples",
        "Three recorded examples on a made-up shop, step by step.",
        REPLAY_PAGE,
    ),
}


def main(out: Path = OUT, app_url: str = "app") -> None:
    """Write the pages to `out`. `app_url` is where "Try it" points: "app" when the hosted server serves the
    site itself, a full address for a copy hosted elsewhere, or replay.html while no web version is live."""
    live = app_url != REPLAY
    fill = {
        "{TRY}": "Try it on the web" if live else "Watch an example",
        "{WEB_FILES}": "Ask questions about Marigold Pantry, a made-up grocery shop. You can't add your own files here."
        if live
        else "Not open yet. For now, watch the recorded examples.",
        "{NOT_LIVE}": ""
        if live
        else '<p class="callout">The web version isn\'t open yet. This page says what it will keep.</p>',
        "{RULER}": ruler(),
        "{WORDMARK}": WORDMARK,
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, (title, desc, body) in PAGES.items():
        page = head(title, desc, name, fill["{TRY}"]) + body + FOOT
        for k, v in fill.items():
            page = page.replace(k, v)
        (out / name).write_text(page.replace('href="app"', f'href="{app_url}"'))
    # the replay and app pages share the mark

    (out / "favicon.svg").write_text(FAVICON + "\n")
    print(f"wrote {len(PAGES)} pages to {out}")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--app-url", default="app")
    a = ap.parse_args()
    main(a.out, a.app_url)
