# How Ceteris works

**One sentence:** Ceteris reviews a product launch that wasn't run as a clean experiment. It tells you whether the
launch worked, with the evidence, or says it can't tell and what would settle it.

## What a person can do (the seven steps)
1. Install it with one command and open a local page ([quickstart.md](quickstart.md)).
2. Try it at once on a built-in simulated company, clearly labelled.
3. Bring their own data: CSV exports and launch notes, with a meaning for each column ([your-data.md](your-data.md)).
4. Ask "did X work?" and watch plain-language progress ("Step 2 of 4: settling how people got the change").
5. Read one page:
   - the verdict, or the refusal;
   - what it rests on;
   - every assumption, which can be edited and re-run without the AI;
   - other launches found;
   - where each part comes from;
   - what would settle it.
6. Before a launch, ask whether the planned rollout will be answerable and what holdout it needs (**Before you
   launch**).
7. Find every past review in **Past reviews**, and export one as a page to share.

## What happens when you ask
```mermaid
flowchart LR
  Q[Your question] --> F[Find the launch<br/>AI reads notes, flags, logs<br/>up to 8 steps]
  F --> R[How did people get it?<br/>AI quotes the evidence<br/>up to 4 steps]
  R --> S[Second reading<br/>a separate AI call checks the quote]
  S --> T[Describe the analysis table<br/>AI fills a form<br/>up to 6 steps]
  T --> C[Code writes the SQL,<br/>checks the table]
  C --> A[Code picks the method,<br/>estimates, tries to break it]
  A --> E[Explain<br/>AI writes the summary<br/>from code's facts]
  A -->|a check fails| X[Refusal + the holdout<br/>that would settle it]
```

- **The AI's part is reading and choosing; code does every number.** In each stage the AI may use only that stage's
  tools, and code enforces this.
- **The AI never writes SQL.** It fills in a form (which table has one row per customer, where exposure is logged,
  which event table and window measure the outcome), and code writes one read-only query from that form.
  - The query keeps one row per customer by construction.
  - Every name is checked against your tables.
  - Every value is a bound parameter.
  - A table that repeats customers, uses a trait measured after the launch, or has an outcome that never varies is
    refused.
- **How people got the change decides the method:**

  | How people got it | Comparison |
  |---|---|
  | **Random** (an A/B test) | Compare the two groups' averages directly. |
  | **Targeted or opted in** | Adjust for the traits that decided it. This holds only if those traits are in the data. |
  | **Launched to a group on a date** | Compare before and after against groups that didn't get it. Experimental ([limits.md](limits.md)). |
  | **Not known** | Refuse. |

  A flag's rule overrides the AI's reading.
- **Then code tries to break the answer:**
  - overlap (is there anyone comparable who didn't get it?);
  - balance after adjusting;
  - a placebo (an "effect" on something measured before the change);
  - a pre-trend or group placebo for dated launches;
  - how strong a hidden factor would need to be.

  Any failed check means **no number**: you get the reason and the smallest random holdout that would settle it.
- **A second, independent reading** of the evidence quote can disagree. That becomes an open doubt on the page; it
  never changes the verdict silently.

## Everything you can change
- **Assumptions:** change the outcome window, the traits or how people got it, and re-run. The re-run is code only,
  with no AI call.
- **Other metrics:** check up to three more on the same table. One line warns that with several metrics, one can
  look significant by chance; no verdict is drawn from them.
- **Before you launch:** pick a metric, who will get the change and the smallest change worth knowing. It answers
  from your past data: whether the result will be answerable, by which comparison, how big a holdout and how many
  weeks, what to log, and what would make it unanswerable.

## What leaves your computer
- **What the AI sees:**
  - table and column names;
  - your column meanings;
  - the documents it chooses to read;
  - the shape of query results.

  It never sees data rows.
- **What is masked first:** email addresses, phone numbers and long numbers. Names are not masked.
- Details are in [SECURITY.md](../SECURITY.md).
