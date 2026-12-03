# Effect of treated on outcome

**No answer**

## In plain words

You asked whether the win-back email brought customers back. We cannot answer this question because the email rollout was driven by churn_risk_score, which is not in the data, so no adjustment can remove that bias. We used all 20,000 rows as they were; nothing was changed. To settle this and make the answer strong, you would need to run a randomised rollout by giving treated to a random 50% of eligible customers, holding out the rest, and comparing outcome over the same window.

## Most likely explanations

- The rollout story says 'churn_risk_score' decided who got the change, and the data doesn't measure it, so the two groups may differ in it in ways no adjustment can see.
- The rollout notes say: "Campaign winback_may was sent on 18 May 2026 to the customers our data science team's churn-risk score ranked as most likely to stop ordering. The score lives in the data science team's notebook and isn't in the warehouse." (ticket-140).

## What can still be said

- The data has 5,123 people who got the change and 14,877 who didn't. If they had been split at random, a difference of about 0.04427 or more in 'outcome' would have been detectable. Smaller effects can't be ruled in or out from 20,000 people even with a perfect design.

## What would settle it

- Export 'churn_risk_score', measured before the change, as a column and rerun.
- Run a randomised 50/50 holdout among customers eligible for the change: about 10,000 per group (20,000 in total) for 4 weeks would detect an effect of 0.03865 on 'outcome' (the smallest effect a 50/50 split of these people could detect; 80% power, 5% level).

## What Ceteris did to your data

- Used all 20,000 rows as they were; nothing was changed.

## How the rollout was established

- "Campaign winback_may was sent on 18 May 2026 to the customers our data science team's churn-risk score ranked as most likely to stop ordering. The score lives in the data science team's notebook and isn't in the warehouse." (from your notes (ticket-140))
- What decided who got it: churn_risk_score

## Read this before acting

- The question, rollout and adjusted-for columns were accepted automatically, not checked by a person. Check them before acting on this answer.

## Is the data ready?

- **OK: Group sizes and smallest detectable effect.** 5,123 got the change and 14,877 didn't. With groups this size, even a fair random split would only reliably detect (80% of the time) an effect of about 0.04427 or more on 'outcome'. Adjusted comparisons of non-random rollouts usually need more.
- **Problem: What decided who got it.** Named as deciding who got it, but not a column: 'churn_risk_score'. Without it the answer will be a refusal.
- **Not needed: Before-launch measurement.** Only needed for a launch on a date.
- **OK: Missing values.** No empty cells in the columns the analysis uses.
- **Not needed: Overlap risk.** Only assessed for targeted or opt-in rollouts with traits.

## What Ceteris could see

**Read on this run:**
- Data: agent query 'winback_analysis', 20,000 rows and 3 columns.
- Rollout evidence from your notes: ticket-140

**Looked for and not found:**
- 'churn_risk_score' decided who got the change, but no column in the data measures it. Export it from the system that records it, or the answer stays a refusal.

**Not connected:**
- GitHub (public PRs, issues, releases): available, not linked on this run
- A database or warehouse: SQLite can be queried read-only from the command line (--sqlite); BigQuery and Snowflake aren't connected yet, so export a CSV
- A feature-flag tool's targeting rules: GrowthBook exports can be read from the command line (--flags); for other tools, paste the rule as notes
- Tickets (Jira, Linear): not supported yet; paste the relevant ticket as notes
- Chat (Slack): not supported yet; paste the relevant thread as notes

## How the agent got here

**Question:** Did the win-back email bring customers back?

**Agent's summary:** The analysis could not be run because the win-back email campaign was targeted using an unobserved churn-risk score stored only in a data science notebook. Without this score in the database, we cannot control for selection bias.

**Assumptions it made (check these):**
- Change analysed: treated
- Column for who got it: treated
- Outcome column: outcome
- How people got it: targeted
- Evidence from: ticket-140
- Quote: Campaign winback_may was sent on 18 May 2026 to the customers our data science team's churn-risk score ranked as most likely to stop ordering. The score lives in the data science team's notebook and isn't in the warehouse.
- What decided who got it: ['churn_risk_score']
- Launch date: 2026-05-18

**Queries it ran (read-only):**
- `winback_analysis`:

```sql
select u.user_id, case when e.user_id is not null then 1 else 0 end as treated, (select count(*) from orders o where o.user_id = u.user_id and o.order_date >= '2026-05-18' and o.order_date <= '2026-06-01') as outcome from users u left join (select distinct user_id from email_events where campaign = 'winback_may' and event = 'sent') e on u.user_id = e.user_id
```

**Steps:**
1. `search_docs`: Search for documents related to the win-back email campaign to understand the launch date, rollout details, and how success is measured.
2. `read_doc`: Read ticket-140 to get the exact details of the win-back email campaign launch.
3. `run_query`: Read ticket-140 and found the campaign details. Now running query to build the analysis table.
4. `analyze`: Run the causal pipeline for the targeted win-back email campaign where the targeting driver (churn-risk score) is not available in the database, expecting a formal refusal.
5. `finish`: The pipeline correctly refused the analysis because the targeting driver (churn_risk_score) is not present in the warehouse data, making causal identification impossible under targeted rollout.
