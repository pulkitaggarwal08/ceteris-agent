# Quickstart (about ten minutes)

Ceteris runs on your computer. You need Python 3.11–3.13 and [uv](https://docs.astral.sh/uv/).

## 1. Install
```bash
uv tool install git+https://github.com/pulkitaggarwal08/ceteris-agent
```
From a copy of the repository instead: `uv sync`, then prefix each command below with `uv run`.

**Only want to check one launch?** Run `ceteris serve` and open http://127.0.0.1:8765/check. Add a CSV and answer a
few questions. You can skip the rest of this page.

## 2. Add a key (optional)
`ceteris ask` works without a key: it asks you three short questions instead. With a key, it reads your question
and launch notes and drafts the answers for you to confirm. Ask in the browser needs a key.
- **Gemini:** put `GEMINI_API_KEY=your-key` in `~/.ceteris/.env`, or in `.env` in the repository.
- **Groq (optional):** a `GROQ_API_KEY` adds an open-weight fallback model.

Then check:
```bash
ceteris doctor
```
Each line says OK, PROBLEM or skipped. The doctor shows *where* a key is set, never the key.

## 3. Open the page
```bash
ceteris serve           # then open http://127.0.0.1:8765
```
The page starts on a **simulated company**: made-up data with known answers, clearly labelled. Try the three examples
under the question box, in order:
1. **The checkout redesign**: a random test, so the clearest answer.
2. **The win-back email**: sent on a score that isn't in the data. Ceteris should refuse, and say what would
   settle it.
3. **Smart search**: launched to two markets on a date. This method is experimental, and it often refuses.

Each answer shows:
- the verdict or the refusal;
- what it rests on;
- every assumption, which you can change and re-run without the AI;
- other launches found;
- what would settle it.

Answers are saved in **Past reviews**, and each can be exported as a page.

**Before you launch** (footer) plans a change: whether its result will be answerable, and how small a random holdout
can be. It runs in code; no AI is involved.

## 4. Your own data
Footer → **Your data** → add CSV exports and launch notes → describe the columns → say which table logs who saw which
feature → Ready. See [your-data.md](your-data.md).

To practise first, `ceteris example demo-exports` writes the simulated company as CSV files and notes, shaped like
real exports.

## If something goes wrong
- Run `ceteris doctor` first.
- The page names the AI model that answered; if the first one failed, it says so.
- [faq.md](faq.md) covers the common questions.
