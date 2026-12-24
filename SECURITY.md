# Security policy

## Reporting a vulnerability
Please don't put the details in a public issue. Use GitHub's **Security → Report a vulnerability** on this
repository. If you don't see that button, open an issue that says only that you found a security problem, and you'll
get a private place to send it. Include what you did, what happened, and what you expected. You'll get an acknowledgement within 7
days. Fixes for confirmed issues are released as soon as they are ready, with credit if you want it.

## What Ceteris does with your data
- It runs on your computer. The web app listens on `127.0.0.1` only, checks the `Host` header, and requires a
  custom header on every write, so other websites can't drive it.
- **Data rows are never sent to a model.** Query results stay in the local process. The model sees: your question,
  table and column names, the column descriptions you wrote, the documents the agent chooses to read, and category
  labels of text columns that have at most 12 distinct values, each shared by at least 20 rows.
- **Documents are sent as text, with some details masked first** (ADR-040). Email addresses, phone numbers and
  runs of 9 or more digits (card, account and ID numbers) are replaced with `[email]`, `[phone]` and `[number]`
  in documents, flag readings, log samples, pasted notes and fetched GitHub text, and again in every prompt.
  The page shows how many were masked. **Names, street addresses, short ids, a card or phone
  number written in groups with spaces, and anything else are not masked**:
  if your notes contain such details, the model provider receives them. Masking can be switched off in
  `config.toml` (`[privacy] redact = false`); the page then says it is off.
- Log search returns daily counts and three sample lines with `user_id=`, `customer_id=` and `email=` values
  masked. Other identifiers in log lines are not masked.
- SQL written by the agent is limited to a single `SELECT`, runs on a read-only connection, stops after 30
  seconds and is shown in the report.
- Keys live in `.env`, which is git-ignored. They are never logged, printed or placed in error messages. Each run's
  trace (`ceteris-runs/`) holds decisions and results, not rows and not keys.

## The website (ceteris.onrender.com)
- **`/check`:** the uploaded CSV is checked in memory and never written to disk or sent to a model. The log records
  that a check ran, how people got the launch, the kind of answer or problem, a rough file size and "Was this
  useful?", never a file name, column, value or address. If a check crashes, only the type of error is logged, because
  its text could quote the data. What someone types in the feedback box is logged with emails and long numbers masked.
- **Limits:** 5 MB, 50,000 rows and 60 columns a file, 60 requests an hour from one address (for IPv6, one
  /64 network). Eight uploads can arrive and four checks can run or wait at once, two of each from one address. An
  upload has 90 seconds to arrive. A check still running after five minutes makes the server restart itself.
- **The made-up shop** gives each visitor a private folder, deleted after 3 hours. Visitors can't upload their own
  files there.
- Pages allow only the site's own scripts, can't be framed, and accept a write only from the site itself.

## Known limits
- No authentication: anyone with access to your computer account can open the local page.
- A document can contain instructions aimed at the model. The model can't produce reported numbers and can't
  write to anything, so the worst case is a wrong account of how a launch was rolled out; the evidence quote, the
  second reading and the editable assumptions exist to catch that. One planted instruction was ignored in 20 of 20
  test runs on simulated data; two more were added in November 2026. None of this is a guarantee.
- Uploads are capped while they are read (500 MB per workspace CSV, 2 MB per note, 50 MB in the step-by-step
  screen).
- The keyword filter on SQL is a second line of defence, not the first. The read-only connection is the first.

## Supported versions
The latest release only.
