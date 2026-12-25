# Changelog

## 0.1.0 (not yet released)
**Check your own launch in the browser (24 Dec 2026, ADR-057 to ADR-063)**
- `/check`, on the website and in `ceteris serve`: one file and a few questions. No account, no AI, and the file is
  never saved.
- **Launches everybody got:** compares the weeks after with the weeks before, and that change with the same measure
  at every earlier date. It says whether the number moved more than usual, never why. Its pass marks were set before
  the held-out test, which it passed (`evals/before_after/`).
- **Reads files as people export them:** semicolons, tabs, currency signs, percentages, a title above the header, a
  total at the bottom, day-first and month-first dates. Every change it makes is listed. A file where the same
  customer appears twice, or where a loose comma shifts the columns, is refused with the reason.
- **Holds up on a small server:** pages are served while a check runs, extra uploads wait their turn, and the server
  starts without loading the statistics libraries. The examples' answers are worked out when the image is built.
- **Excel files** open too. The browser turns the first sheet into CSV, so the server never unpacks one. Files can be
  dropped on the page.
- **Any column can say who got it:** a word or a blank, a date or a blank, or one variant out of several. A result in
  words, such as Active or Cancelled, asks which one counts.
- **Two silent wrong answers fixed before release.** An export of orders passed as one row per customer when each
  order had its own number. And `1.030`, as much of Europe writes 1,030, was read as a little over one.
- **Three small files could stop the site, fixed before release:** a date such as 9999-12-31, a very wide row of names,
  and a long run of spaces after "total". They are now refused at once or read normally. A check that still hangs makes
  the server restart itself after five minutes.
- **Fairer limits:** slow uploads no longer hold a place in the queue, an IPv6 network counts as one visitor, one
  visitor can't use up the shop's AI allowance for everybody, and requests to the shop have a size limit.
- **Masking says what it does:** every long number in a message to us is masked, however it is spaced. For the AI, a
  card or phone number written with spaces can be missed, and the privacy page now says so.
- **Confident answers that were wrong, fixed before release (ADR-062).** An independent tester ran thousands of made-up
  launches with a known effect and found several. Each is now a right answer, a question or a refusal:
  - a small group that got the launch, or spending where a few customers spend most of it, no longer looks like a
    clear change by luck;
  - customers picked at both ends of a scale, or by a region stored as a number, are now compared fairly, and a second
    kind of model that disagrees stops the answer;
  - the page asks what a blank result means, whether the last day or week was over, and which value means they got it;
  - launches on a date need the column that names the groups, and the range allows for groups drifting by themselves;
  - whole branches have to be compared as branches;
  - the headline for a launch everybody got says what the number did against its trend.
  The test that shows it is `evals/wrong_answers/`.
- **A second round of the same, fixed before release (ADR-063):**
  - a launch picked on two things together, such as pro customers in one country, used to get a false clear answer in 19 to
    58% of made-up files. Ceteris now learns the rule people were picked by and compares like with like: 2 to 5% on the same launches;
  - one customer in several rows, or whole stores that got it together, is noticed from the rows themselves, whatever
    the column is called and even with a few exceptions. The page also asks;
  - store numbers up to 20 and customers who never spent anything are compared as what they are;
  - an answer that leaves blanks out says so in its first line;
  - a trait that can't be used gets a message. It used to crash when sent straight to the server.
- **Weekly numbers:** the week of a midweek launch is left out, because it is partly before and partly after.
- The downloaded report is a page that says what the answer says, with the raw figures at the end.
- The website is rewritten around the check, with share previews, a page for wrong addresses, and small print.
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
