# Changelog

## 0.1.0 (not yet released)
**Check your own launch in the browser (24 Dec 2026, ADR-057)**
- `/check` on the web version: one CSV and three questions. No account, no AI, and the file is never saved.
- The install command now installs from GitHub; the PyPI package was never published.

**Before release (5 Dec 2026, ADR-056)**
- No AI key needed: `ceteris ask` asks three plain questions instead of reading your notes, and sends nothing.
  `ceteris doctor` treats the key as optional.
- Plain-words terminal: "Step n of 3", progress lines while the AI works, and a short end screen; the full report
  is always saved.
- Fixed a long joblib traceback on Macs whose PATH leaves out `/usr/sbin`.
- The plain-words paragraph can no longer write numbers in words (they slipped past the number check).

**Public release preparation (2 Dec 2026, ADR-052 to ADR-055)**
- Named `ceteris-agent` (the command stays `ceteris`).
- `ceteris agent` is experimental and hidden from `--help`.
- An opt-in or targeted launch where nothing says what decided who got it is refused with a request for the
  reason, instead of answered (ADR-053).
- A pre-registered benchmark against a dashboard difference, a regression and propensity strata
  (`evals/results/benchmark-2026-12-02.md`).
- The site leads with installing, and shows the benchmark.

The first release. Everything below runs on your computer; the evidence for each part is in
[docs/evals.md](docs/evals.md). "ADR-NNN" in code comments refers to the project's internal decision log.

**Answering "did it work?"**
- A staged agent (find the launch, settle how people got it, describe the analysis table) reads tickets, flags,
  notes and logs. Code writes the SQL, computes every number and tries to break the answer; a failed check means a
  refusal with the holdout that would settle it.
- A second, independent reading of the evidence quote; disagreement becomes an open doubt.
- Editable assumptions, re-run in code without the AI.
- Up to three other metrics on the same table, with a warning about checking several.
- The guided four-step flow for one prepared CSV, with five real experiments as worked examples.

**Around the answer**
- Before you launch: answerability and the smallest random holdout, from past data, in code.
- Past reviews: every answer and plan saved locally, exportable as a self-contained page.
- Your data: CSV exports and launch notes set up in the page; column meanings, with suggestions from names only;
  the exposure log mapped without renaming.

**Trust and privacy**
- Data rows never go to the AI. Emails, phone numbers and long numbers are masked before text does.
- Local only (127.0.0.1), with a Host check and a write header; uploads are capped while read.
- `ceteris doctor` checks the machine without printing keys.

**Known limits** are in [docs/limits.md](docs/limits.md): a hidden deciding factor can't be detected, the blind test
failed its pass rule, dated launches are experimental, and the agent has been tested on simulated companies.
