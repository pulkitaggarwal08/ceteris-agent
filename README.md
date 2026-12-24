# Ceteris

**Did your launch work?** You shipped without an A/B test. Give Ceteris a spreadsheet and it works out how much the
launch really changed your numbers, or says plainly that your data can't tell and what would settle it.

**Try it in your browser, nothing to install:** https://ceteris.onrender.com/check. No account and no AI, and your
file is never saved. (It's a small free server: the first page can take a minute to wake up.)

There are two kinds of launch, with two kinds of answer:

| Who got it | What you bring | What you get |
|---|---|---|
| **Everybody, from one day on** | A number for each day, at least 12 weeks before and 2 after | Whether it moved more than it usually does. Not why |
| **Some customers, not others** | One row per customer: who got it, the result, what you knew beforehand | How much the launch changed, comparing customers who were alike |

The groups don't have to be random. Ceteris asks how people ended up with the change, because that decides which
comparison is fair. Then it tries to break its own answer, and if a check fails you get no number.

## Run it on your own computer
Nothing leaves it, and you don't need a key.
```bash
uv tool install git+https://github.com/pulkitaggarwal08/ceteris-agent
ceteris serve       # then open http://127.0.0.1:8765/check
```
You need [uv](https://docs.astral.sh/uv/). If something is off, `ceteris doctor` says what.

## For analysts: more than the page
```bash
ceteris ask "Did the new onboarding (got_onboarding) increase week-4 retention?" \
  --data users.csv --rollout launch-note.md   # name the change column in the question
```
Without a key, it asks you three short questions (which column is the change, how people got it, which traits to
compare on). With your own free Gemini key (https://aistudio.google.com/apikey, then `GEMINI_API_KEY=your-key` in
`~/.ceteris/.env`), it reads your launch note and drafts those answers for you to confirm. Your question, column
names, category labels, totals and notes then go to Google; your rows never do.

The other pages of `ceteris serve` ask questions of a whole workspace of exports and notes (needs a key), plan a
launch so it can be measured, and keep past results. → [Quickstart](https://github.com/pulkitaggarwal08/ceteris-agent/blob/main/docs/quickstart.md)

`ceteris agent` (the agent finds the launch and the data itself) is **experimental** and hidden from `--help`: it
was right in 11-14 of 20 runs on unfamiliar test companies.

### From source
```bash
git clone https://github.com/pulkitaggarwal08/ceteris-agent && cd ceteris-agent
uv sync && uv run ceteris doctor
```

## Read before trusting an answer
- If everybody got the launch, Ceteris can show that a number moved, never that the launch moved it. A sale in the
  same week looks the same. Give it a number the launch couldn't have touched, and it can rule out a shared rise.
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
