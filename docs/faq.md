# FAQ

**Does my data leave my computer?**
- **Rows:** no. Ceteris runs locally on 127.0.0.1.
- **What the AI provider receives:**
  - your question;
  - table and column names, and your column meanings;
  - the documents the agent reads, with email addresses, phone numbers and long numbers masked first (names are
    not masked).
- See [SECURITY.md](../SECURITY.md).

**Can the AI make up a number?**
No. Every number is computed in code from your tables. The AI fills in a form describing the analysis table, and
code writes the SQL and refuses a table that repeats customers or uses data from after the launch.

**Why did it refuse?**
- **Common reasons:**
  - a check failed;
  - the notes name a deciding factor that the data lacks;
  - nothing says how people got the change.
- **What you get instead:** the reason, what can still be said, and the smallest random holdout that would settle
  it.

**Can I trust a "yes"?**
- **How much:** as far as what it rests on, which every answer states: random assignment; the named traits being
  the only deciding factors; or groups moving alike.
- **The risk:** if something unnamed decided who got the change, the answer can be wrong ([limits.md](limits.md)).

**I disagree with an assumption.**
Click "Change assumptions", edit it, and re-run. That runs in code only, with no AI call, and the saved review is
marked as edited.

**Do I need an API key?**
- **Only for Ask.** Plan mode ("Before you launch"), the step-by-step examples and Past reviews work without one.
- **To add one:** put `GEMINI_API_KEY=...` in `~/.ceteris/.env`, then run `ceteris doctor`.

**Which AI model?**
gemini-3.5-flash-lite by default, with an open-weight fallback on Groq, chosen by measurement
([models.md](models.md)). Running a model on your own computer isn't supported in this release.

**My data isn't CSV.**
Save it as CSV. Excel and Parquet aren't read yet. A SQLite file can be queried read-only from the terminal
([your-data.md](your-data.md)).

**Where are my workspaces and reviews?**
- Workspaces: `~/.ceteris/workspaces/<name>/`.
- Saved reviews: inside each workspace, in `reviews/`.
- The simulated company's reviews: `~/.cache/ceteris/demo_company/reviews/`.

**How do I share a result?**
Past reviews → open one → "Export as a page". That gives a single HTML file with no scripts, safe to send.

**It's slow.**
On the default model a question took 49 seconds on average in the 15 Nov measurement; the fallback model took about
three times as long. The page says which step it is on, and whether the model is slow.
