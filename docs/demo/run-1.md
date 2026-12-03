# Effect of smart_search on orders

**No answer**

## In plain words

Ceteris refused because checks failed: group_placebo (pretending each of 5 untreated groups launched gives estimates whose middle 90% runs from -0.04522 to 0.5131; the real estimate 0.1851 is inside that band). What would settle it: Run a randomised rollout: give 'smart_search' to a random 50% of eligible customers, hold out the rest, and compare 'orders' over the same window.

## Most likely explanations

- The rollout notes say: "Smart search goes live on 06 April 2026 for android customers in IN and BR only (flag `smart_search`)." (ticket-118).

## What can still be said

- How strong a hidden factor would need to be: one explaining at least 3.9% of the remaining differences in both who got the change and 'orders' would be enough to erase the estimate Ceteris held back. No measured trait is that strong, so it would have to matter more than anything in the data. This is about hidden factors only; it doesn't undo the failed check.
- Checks that did pass: overlap, balance, pre trend, sensitivity.
- The data has 3,001 people who got the change and 16,999 who didn't. If they had been split at random, a difference of about 0.07715 or more in 'orders' would have been detectable. Smaller effects can't be ruled in or out from 20,000 people even with a perfect design.

## What would settle it

- Run a randomised 50/50 holdout among customers eligible for the change: about 10,000 per group (20,000 in total) for 4 weeks would detect an effect of 0.0551 on 'orders' (the smallest effect a 50/50 split of these people could detect; 80% power, 5% level).

## How Ceteris tried to break its own answer

- **Is like compared with like?** Passed. Yes. Almost everyone has comparable people in the other group. `0.0% of treated units have propensity > 0.95; effective number of comparison controls is 7846`
- **Do the groups look alike after adjusting?** Passed. Yes. After adjusting, the groups match on every measured trait. `largest weighted |SMD| is 0.000 (free_shipping_in)`
- **Were the groups moving alike before the launch?** Passed. No clear change in the gap between the two earlier measurements. This test can miss small shifts. `before the launch, after adjusting, the gap moved by -0.0005091 from 'pre_baseline' to 'baseline' (95% range -0.0613 to 0.06029); should be 0`
- **Could a hidden factor erase the result?** Passed. Unlikely. A hidden factor would need to matter more than anything measured. `robustness value 0.039; strongest observed covariate 'free_shipping_in' has strength 0.011 (could not explain the effect away)`
- **Does the effect stand out from ordinary differences between groups?** Failed. No. Groups that never got the change differ from each other by as much as this, so normal group-to-group drift could explain the result. `pretending each of 5 untreated groups launched gives estimates whose middle 90% runs from -0.04522 to 0.5131; the real estimate 0.1851 is inside that band`
- **Would they have kept moving alike without the launch?** Not run. Can't be tested. The answer rests on it. `whether both groups would have changed alike after the launch can't be tested`

## What Ceteris did to your data

- Used all 20,000 rows as they were; nothing was changed.

## How the rollout was established

- "Smart search goes live on 06 April 2026 for android customers in IN and BR only (flag `smart_search`)." (from your notes (ticket-118))

## Read this before acting

- The question, rollout and adjusted-for columns were accepted automatically, not checked by a person. Check them before acting on this answer.

## Is the data ready?

- **OK: Group sizes and smallest detectable effect.** 3,001 got the change and 16,999 didn't. With groups this size, even a fair random split would only reliably detect (80% of the time) an effect of about 0.07715 or more on 'orders'. Adjusted comparisons of non-random rollouts usually need more.
- **Not needed: What decided who got it.** Not needed for this kind of rollout.
- **OK: Before-launch measurement.** 'baseline' and the earlier 'pre_baseline' measure the outcome before the launch.
- **OK: Missing values.** No empty cells in the columns the analysis uses.
- **Not needed: Overlap risk.** Only assessed for targeted or opt-in rollouts with traits.

## What Ceteris could see

**Read on this run:**
- Data: agent query 'analysis_data', 20,000 rows and 10 columns.
- Rollout evidence from your notes: ticket-118
- Rollout evidence from your notes: slack-launches-2
- Rollout evidence from the feature flag: flag:smart_search
- Rollout evidence from the feature flag: flag:free_shipping_in
- Rollout evidence from your notes: ticket-121

**Not connected:**
- GitHub (public PRs, issues, releases): available, not linked on this run
- A database or warehouse: SQLite can be queried read-only from the command line (--sqlite); BigQuery and Snowflake aren't connected yet, so export a CSV
- Tickets (Jira, Linear): not supported yet; paste the relevant ticket as notes
- Chat (Slack): not supported yet; paste the relevant thread as notes

## How the agent got here

**Question:** Did smart search increase orders per customer?

**Agent's summary:** The analysis of the smart search feature rollout for Android customers in IN and BR indicates that the observed change in orders per customer cannot be reliably distinguished from normal group-to-group variation across countries. We accounted for the overlapping free shipping promotion in IN, but placebo tests across countries show that differences of this magnitude commonly occur without the feature. Therefore, we cannot conclude that smart search caused an increase in orders per customer.

**Assumptions it made (check these):**
- Change analysed: smart_search
- Column for who got it: smart_search
- Outcome column: orders
- How people got it: staggered
- Evidence from: ticket-118
- Quote: Smart search goes live on 06 April 2026 for android customers in IN and BR only (flag `smart_search`).
- The launch group was defined by (not adjusted for): ['platform', 'country']
- Traits adjusted for: ['free_shipping_in']
- Column naming the launch groups: country
- Outcome before the launch: baseline
- Earlier 'before' measurement: pre_baseline
- Launch date: 2026-04-06

**Assumed, not checked:**
- 'free_shipping_in': couldn't show from the SQL that it only uses data from before 2026-04-06

**Other launches that reached the same people:**
- 'free_shipping_in' started 0 days apart and reached 32% of the units exposed to 'smart_search'

**Queries it ran (read-only):**
- `analysis_data`:

```sql
select u.user_id, case when f.feature_key is not null and f.variation in ('on', 'treatment') then 1 else 0 end as smart_search, coalesce(o.orders_count, 0) as orders, case when fs.feature_key is not null and fs.variation in ('on', 'treatment') then 1 else 0 end as free_shipping_in, u.country, u.platform, u.plan, u.acquisition_channel from users u left join (select user_id, feature_key, variation from flag_exposures where feature_key = 'smart_search') f on u.user_id = f.user_id left join (select user_id, count(order_id) as orders_count from orders where order_date >= '2026-04-06' and order_date <= '2026-05-04' group by user_id) o on u.user_id = o.user_id left join (select user_id, feature_key, variation from flag_exposures where feature_key = 'free_shipping_in') fs on u.user_id = fs.user_id where u.signup_date < '2026-04-06'
```
- `analysis_data`:

```sql
select u.user_id, case when f.feature_key is not null and f.variation in ('on', 'treatment') then 1 else 0 end as smart_search, coalesce(o.orders_count, 0) as orders, coalesce(o_base.orders_count, 0) as baseline, coalesce(o_pre.orders_count, 0) as pre_baseline, case when fs.feature_key is not null and fs.variation in ('on', 'treatment') then 1 else 0 end as free_shipping_in, u.country, u.platform, u.plan, u.acquisition_channel from users u left join (select user_id, feature_key, variation from flag_exposures where feature_key = 'smart_search') f on u.user_id = f.user_id left join (select user_id, count(order_id) as orders_count from orders where order_date between '2026-04-06' and '2026-05-03' group by user_id) o on u.user_id = o.user_id left join (select user_id, count(order_id) as orders_count from orders where order_date between '2026-03-09' and '2026-04-05' group by user_id) o_base on u.user_id = o_base.user_id left join (select user_id, count(order_id) as orders_count from orders where order_date between '2026-02-09' and '2026-03-08' group by user_id) o_pre on u.user_id = o_pre.user_id left join (select user_id, feature_key, variation from flag_exposures where feature_key = 'free_shipping_in') fs on u.user_id = fs.user_id
```

**Steps:**
1. `search_docs`: Search for documentation regarding smart search launch and rollout.
2. `read_doc`: Read the feature flag details and ticket-118 to confirm the rollout date, rules, and variation details.
3. `read_doc`: Read the Slack launch message to confirm the rollout details and quote the exact evidence.
4. `read_flag`: Read the flag configuration for smart_search to verify its rollout mechanism and rules.
5. `search_logs`: Search the logs for any incidents or errors around the smart search launch date (2026-04-06) to check if any outages affect our analysis window.
6. `overlap`: Check for overlapping feature exposures around the launch date using the overlap tool.
7. `read_flag`: Check free_shipping_in flag rules to see if it overlaps with smart search exposure.
8. `read_doc`: Read the flag rules for free_shipping_in to confirm it is an independent targeted rollout, making it a required covariate to avoid confounding the smart search effect in India.
9. `run_query`: Run query to build the analysis table including treatment, outcome, traits, group, and the overlapping launch covariate for the staggered smart search launch.
10. `analyze`: Run the causal pipeline for the smart search staggered launch, including free_shipping_in as a covariate.
11. `run_query`: Run query with baseline and pre_baseline metrics for the staggered rollout analysis.
12. `analyze`: Run the causal pipeline for the staggered smart search launch using the updated dataset with baseline and pre_baseline columns.
13. `finish`: The pipeline completed and refused because the group placebo check failed, meaning the estimate is within the range of normal group-to-group drift across untreated countries. I will finish and summarize the findings.
