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

## Some clear answers are false by chance
- **What to expect:** in simulations where nothing had happened, `/check` still gave a clear answer in 0 to 7% of files
  for 73 of 75 made-up kinds. That is about what a 95% range allows.
- **Where it is worse:** two kinds went over the limit of 8% that was set in advance.
  - Customers were picked and a few of them spend most of the money: 10%.
  - The odds of being picked go up, down and up again as a number rises: 9.7%.
- **Rules it can follow:** a launch picked by a rule on one or two traits, such as pro customers in one country, or
  people who joined one to four months ago and pay. An earlier version got these badly wrong, so the method was changed
  and tested again on rules that weren't used to build it ([results](../evals/results/wrong-answers-2026-12-25.md)).
- **What it needs from you:** the traits that decided it. If one of them isn't named, or isn't in the file, the answer
  can be wrong and no check will notice. Three traits acting together were tried in only one made-up case.
- **When nearly all the top spenders got it and hardly anybody else did:** it refuses, even if the launch worked, because
  there is almost nobody to compare them with.
- **Leaving blanks out:** the answer is then only about customers with a value. If people have a blank because of the
  launch, that answer is misleading.

## When everybody got the launch, it can't say why the number moved
- **What it says:** whether the number moved more than it usually does. Nobody went without the launch, so nothing in
  the data separates the launch from a sale, a holiday or a price change in the same weeks.
- **A shared shock fools it:** in simulations where a sale lifts sales by 40% from launch day, it called a change in
  all 300 files. With a second number the sale also touched, in 2 of 300 (`evals/wrong_answers/`).
- **One freak day can carry it:** a single day at 8 times the usual number was called a rise in 48 to 100% of made-up
  files, and the page doesn't say that one day did it. Look at the chart.
- **It believes you about the last day:** if a half-finished week is called finished, it looks like a fall.
- **Small changes are missed:** on real public daily numbers, half of the series needed a change of about 54% or more
  to stand out. Steadier numbers need much less. The answer says how big a change would have shown.

## The blind test failed its pre-registered pass rule
On three unseen real datasets (ads, grocery SMS, voter turnout), the rule was missed: 19 of the 21
predictions written down in advance held, over 363 runs. The rule needed all 21. The details are in
[evals.md](evals.md). The rule was not loosened afterwards.

## Launches to a group on a date are experimental
- **How it was chosen:** the method was picked after an earlier version failed a real-data test, so its evidence is
  weak: the range held the true effect in 3 of 3 versions of one real job-training study. It has not been tested on
  real markets.
- **Its range is wide:** it allows for groups drifting apart by themselves, so with few groups a real effect can
  come back as "no clear effect". It needs at least 5 groups that hadn't got the launch.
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
- **Inputs:** CSV. `/check` also opens Excel files. No Parquet.
- **Privacy of the page:** there is no login. Anyone using your computer account can open the local page.
