# Ceteris

**Did the launch actually work?** Ceteris reviews a product launch that wasn't run as a clean experiment. It works
out *how people got the change*: random, targeted, opted in, or launched to a group on a date. That decides the
fair comparison. Code, not the AI, computes every number and tries to break its own answer. When it can't give an
honest answer, it refuses, and tells you the holdout that would settle the question.

Runs on your computer. Your data rows never go to the AI.

Website and live demo: https://ceteris.onrender.com

## Install
```bash
uv tool install ceteris-agent      # or: pipx install ceteris-agent
```
The package is `ceteris-agent` on PyPI (the name `ceteris` belongs to an unrelated project); the command it adds is
`ceteris`. Installing it as a tool keeps it in its own environment, so the two never clash.

**No key needed to start.** Without an AI key, `ceteris ask` asks you three short questions (which column is the
change, how people got it, which traits to compare on), and nothing leaves your computer. With a free Gemini key
(https://aistudio.google.com/apikey, then `GEMINI_API_KEY=your-key` in `~/.ceteris/.env`), it reads your question
and launch notes and drafts those answers for you to confirm. Each person uses their own key: a key shipped inside
a public package would be public, and anyone could use it up.

```bash
ceteris doctor      # checks Python, settings, the optional key (never printed), write access
ceteris ask "Did the new onboarding (got_onboarding) increase week-4 retention?" \
  --data users.csv --rollout launch-note.md   # name the change column in the question
ceteris serve       # the same, in your browser at http://127.0.0.1:8765
ceteris example ex  # made-up exports to try the in-browser workspace (ceteris serve > Your data)
```
In the browser, Ask needs a key; Plan mode, Past reviews and the examples don't. → [Quickstart](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/quickstart.md)

`ceteris agent` (the agent finds the launch and the data itself) is **experimental** and hidden from `--help`: it
was right in 11-14 of 20 runs on unfamiliar test companies.

### From source
```bash
git clone https://github.com/pulkitaggarwal08/ceteris-agent && cd ceteris-agent
uv sync && uv run ceteris doctor
```

## What you get
- **Ask** "did X work?" and watch plain-language progress. You get a one-page answer:
  - the verdict, or a refusal with what would settle it;
  - what it rests on;
  - every assumption, which you can change and re-run without the AI;
  - other launches that reached the same people;
  - up to three other metrics.
- **Before you launch:** whether a planned rollout will be answerable, and the smallest random holdout. Code only.
- **Past reviews:** every answer and plan, saved locally, and exportable as a page to share.
- **Your data:** CSV exports and launch notes, set up in the page. → [Your data](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/your-data.md)

## Read before trusting an answer
- If nobody says what decided who got the change, Ceteris asks instead of answering (since 2 Dec, ADR-053).
- If the notes give a reason that isn't the real one, Ceteris can be confidently wrong with every check passing,
  like any method.
- The blind test on unseen real data **failed its pre-registered pass rule** (19 of 21).
- Launches to a group on a date use an experimental method.
- The agent has been tested on simulated companies.

→ [Limits](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/limits.md) · [Evaluations, including failures](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/evals.md)

## More
- [How it works](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/how-it-works.md)
- [Which AI model, and why](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/models.md)
- [FAQ](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/faq.md)
- [Architecture, for contributors](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/architecture.md)
- [Security and what leaves your computer](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/SECURITY.md)
- [Contributing](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/CONTRIBUTING.md)
- [Changelog](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/CHANGELOG.md)

Licence: Apache 2.0 ([LICENSE](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/LICENSE)).
