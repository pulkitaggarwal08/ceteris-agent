# Limits (read these before trusting an answer)

## A hidden deciding factor can't be detected
- **The problem:** if what decided who got the change is missing from the data, no method that isn't a random
  experiment can remove its effect.
- **When nobody names it** (since 2 Dec, ADR-053): Ceteris asks what decided who got the change instead of
  answering. Before that rule it was wrong in 20 of 20 such runs on real data, and about half of them in the blind
  test on three unseen datasets.
- **When the notes name a reason that isn't the real one:** Ceteris adjusts for the named reason and can be
  confidently wrong with every check passing. No check can see this from the data.
- **What Ceteris does about it:** it reads tickets, flags and notes to find out how a launch happened, refuses when
  they name a factor the data lacks, and asks when they name none.

## When everybody got the launch, it can't say why the number moved
- **What it says:** whether the number moved more than it usually does. Nobody went without the launch, so nothing in
  the data separates the launch from a sale, a holiday or a price change in the same weeks.
- **A shared shock fools it:** in simulations with a big sale near the launch, it called a change 91% of the time.
  With a second number the launch couldn't have touched, 0.5%.
- **Small changes are missed:** on real public daily numbers, half of the series needed a change of about 54% or more
  to stand out. Steadier numbers need much less. The answer says how big a change would have shown.

## The blind test failed its pre-registered pass rule
On three unseen real datasets (ads, grocery SMS, voter turnout), the rule was missed: 19 of 21 cases passed. The
details are in [evals.md](evals.md). The rule was not loosened afterwards.

## Launches to a group on a date are experimental
- **How it was chosen:** the method was picked after an earlier version failed a real-data test, so its evidence is
  weak (3 of 3 on real data).
- **It refuses often:** a group-level check refuses when ordinary differences between markets could explain the
  result. With few groups that drift apart, it refuses even when the launch worked.
- **It can still be wrong with every check passing:** in the third held-out agent test it said +0.51 orders against
  a true +0.32, on a correctly built table.

## The agent's tests are on simulated companies
- **What they show:** the agent works and has a track record. In the third held-out company, 1 of 20 answers was
  confidently wrong, and 90.5% of analysis fields were specified right.
- **The catch:** those companies, and the agent, were made by the same author, so they show the workflow works, not
  that the statistics are right on your data. The real-data results are the evidence for the statistics.

## Answers depend on the AI model
- **Defaults:** gemini-3.5-flash-lite, with gpt-oss-120b on Groq as fallback, chosen by measurement
  ([models.md](models.md)).
- **Other models do worse:** they specified fewer analysis fields right, or didn't finish.
- **The default isn't perfect:**
  - on 19 Nov the default model ran out of steps on the first example (the random test) once;
  - how well any model reads real launch notes is still being measured.

## Other limits
- **Planted instructions in documents:** Ceteris ignored them in every test so far, but in the newest check the
  agent never opened the new planted documents, so that check is weak.
- **Masking:** only emails, phone numbers and long digit strings are masked; names and addresses are not.
- **Connections:** none to live warehouses, Slack, Jira or dashboards. SQLite is read-only; BigQuery code exists but
  is untested.
- **Inputs:** CSV only (no Excel or Parquet).
- **Privacy of the page:** there is no login. Anyone using your computer account can open the local page.
