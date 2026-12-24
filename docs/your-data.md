# Your data

Ceteris works on CSV exports and launch notes you put into a **workspace**. A workspace lives in
`~/.ceteris/workspaces/` on your computer; rows never leave it (see [SECURITY.md](../SECURITY.md) for what does).

## What to export
- **One table with one row per customer (or account).** For example, a user list with plan, country and signup date.
- **Event tables:** orders, sessions, emails. One row per event, with the customer id and a date written YYYY-MM-DD.
- **An exposure log, if you have one:** one row per customer per feature they saw, with the customer id, the
  feature's name, the arm (for example "test" or "holdout") and the date first seen. A flag tool's exposure export
  is exactly this. With it, Ceteris checks who really got each change and finds other launches that reached the
  same people. Without it, those checks are skipped, and the answer says so.
- **Launch notes:** tickets, release notes, PR descriptions, Slack threads saved as `.md` or `.txt`. These say *how*
  people got the change, which decides the method.
- **Optional:** a GrowthBook flag export (`.json`). A flag's rule settles how people got a change better than any
  note does.

Column names can be anything, and nothing is renamed. Ids can be text ("A17").

## In the page (no terminal)
Footer → **Your data**:
1. **Add your data.** Name the workspace and choose the files. Each file is checked; names are reduced to plain
   ones. CSVs can be up to 500 MB each, notes up to 2 MB.
2. **What do these columns mean?** Write a short meaning per column. "Suggest meanings" sends table and column
   names and types only, never values. Each suggestion stays marked until you accept it. Columns left blank are
   listed in every answer under "Assumed, not checked".
3. **Which table logs who saw which feature?** Pick the table and its customer, feature, date and arm columns, and
   the labels that mean "didn't get it" (for example `holdout, control`).
4. **Ready** shows what Ceteris can check and suggests questions built from your tables.

Then ask. A switcher in Your data moves between your workspaces and the simulated company.

## From the terminal
```bash
ceteris init my-workspace --csv path/to/csvs --docs path/to/notes [--flags growthbook.json]
# fill in my-workspace/dictionary-to-fill.json (one meaning per column), then:
ceteris describe my-workspace --dictionary my-workspace/dictionary-to-fill.json
ceteris serve --workspace my-workspace
```

## The rule that matters most
If something decided who got the change (country, plan, how active people were), it must be in the data as a
column measured **before** the change, or be named in the notes. If it is neither, no method can see it, and
Ceteris can be confidently wrong. This is the main limit ([limits.md](limits.md)). Ceteris reads your notes to find
such factors; naming them there is the best protection.

## Analysing one prepared CSV (the step-by-step screen)
If you already have one table with one row per person (the change as 0/1, the outcome, traits measured before),
use **Analyse one CSV** in the footer, or `ceteris ask "..." --data file.csv --rollout notes.md`.
- Anything measured after the change (later spend, later sessions) should be left out unless it is the outcome.
- For a SQLite file: `ceteris ask ... --sqlite shop.db --query "select ..."`. It runs one read-only `SELECT`;
  results over 2 million rows are refused.

## When Ceteris can't help yet
- **The change went to everyone on one date.** The shop agent refuses, because a before-and-after comparison can't
  separate the launch from the season. `/check` does take these. It says whether the number moved more than usual,
  not why. Use **Before you launch** next time, to plan a holdout.
- **A proper A/B test you already analysed in an experimentation tool.** That tool's answer is fine.
- **Excel files** open on `/check` only. **Parquet files** aren't read. Save them as CSV.
