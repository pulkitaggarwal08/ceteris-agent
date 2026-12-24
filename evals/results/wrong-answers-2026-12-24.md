# Confident answers that are false: 2026-12-24 (SIMULATION, ADR-062)

300 made-up files a row, seed 62, through the function the site calls.

| Case | Refused | Clear answer | Clear, of answered | Wrong sign | Range holds the truth |
|---|---|---|---|---|---|
| random, yes_no_1pct, 1,000 people, 5% got it | 0% | 4.3% | 4.3% |  | 96.0% |
| random, yes_no_1pct, 10,000 people, 3% got it | 0% | 2.7% | 2.7% |  | 97.7% |
| random, yes_no_10pct, 1,000 people, 5% got it | 0% | 4.7% | 4.7% |  | 95.7% |
| random, yes_no_10pct, 10,000 people, 3% got it | 0% | 5.3% | 5.3% |  | 94.7% |
| random, spend, 1,000 people, 5% got it | 0% | 5.7% | 5.7% |  | 95.0% |
| random, spend, 10,000 people, 3% got it | 0% | 5.0% | 5.0% |  | 95.3% |
| random, orders, 1,000 people, 5% got it | 0% | 6.0% | 6.0% |  | 94.3% |
| random, orders, 10,000 people, 3% got it | 0% | 4.7% | 4.7% |  | 96.0% |
| random, huge_tail, 1,000 people, 5% got it | 0% | 6.7% | 6.7% |  | 93.7% |
| random, huge_tail, 10,000 people, 3% got it | 0% | 6.3% | 6.3% |  | 94.3% |
| random, plain amounts, 20 people, 50% got it | 0% | 5.0% | 5.0% |  | 95.0% |
| random, spend, 2,000 people, 50% got it | 0% | 3.7% | 3.7% |  | 96.3% |
| random, spend, 5,000 people, 10% got it, real effect +60% | 0% | 44.7% | 44.7% | 0% | 93.0% |
| random, yes_no_10pct, 5,000 people, 10% got it, real effect +50% | 0% | 92.7% | 92.7% | 0% | 95.0% |
| random, plain amounts, 500 people, 20% got it, real effect +5% | 0% | 60.3% | 60.3% | 0% | 95.3% |
| decided, ordinary, 2,000 people | 4.7% | 3.7% | 3.8% |  | 96.9% |
| decided, both_ends, 2,000 people | 1.7% | 4.7% | 4.7% |  | 96.3% |
| decided, middle, 2,000 people | 0% | 7.0% | 7.0% |  | 93.7% |
| decided, wave, 2,000 people | 99.0% | 1.0% | 100% |  | 0% |
| decided, region_number, 2,000 people | 0.7% | 6.0% | 6.0% |  | 94.6% |
| decided, past_spend, 2,000 people | 0.3% | 6.0% | 6.0% |  | 95.0% |
| decided, product, 2,000 people | 99.0% | 1.0% | 100% |  | 0% |
| decided, few_got_it, 2,000 people | 9.0% | 4.7% | 5.1% |  | 94.9% |
| decided, most_got_it, 2,000 people | 1.3% | 3.3% | 3.4% |  | 97.0% |
| decided, ordinary, 300 people | 10.3% | 3.0% | 3.3% |  | 96.7% |
| decided, ordinary, yes/no, 2,000 people | 7.3% | 4.0% | 4.3% |  | 95.7% |
| decided, ordinary, spend, 3,000 people | 5.0% | 9.7% | 10.2% |  | 91.2% |
| decided, few_got_it, spend, 3,000 people | 5.3% | 5.0% | 5.3% |  | 95.8% |
| decided, ordinary, 2,000 people, real effect | 5.3% | 94.0% | 99.3% | 0% | 95.8% |
| decided, both_ends, 2,000 people, real effect | 2.3% | 97.7% | 100% | 0% | 98.0% |
| decided, region_number, 2,000 people, real effect | 1.0% | 99.0% | 100% | 0% | 94.6% |
| decided, past_spend, 2,000 people, real effect | 0.7% | 99.3% | 100% | 0% | 95.6% |
| decided, most_got_it, 2,000 people, real effect | 1.3% | 91.3% | 92.6% | 0% | 96.6% |
| decided, ordinary, yes/no, 2,000 people, real effect | 6.7% | 88.0% | 94.3% | 0% | 95.0% |
| dated, 7 groups, 2 got it, drift 0.4 | 5.7% | 3.3% | 3.5% |  | 96.5% |
| dated, 12 groups, 3 got it, drift 0.4 | 5.0% | 5.3% | 5.6% |  | 94.4% |
| dated, 30 groups, 6 got it, drift 0.4 | 10.3% | 0.3% | 0.4% |  | 99.6% |
| dated, 30 groups, 6 got it, drift 0.0 | 8.0% | 0.3% | 0.4% |  | 99.6% |
| dated, 12 groups, 3 got it, drift 1.0 | 5.7% | 3.0% | 3.2% |  | 97.2% |
| dated, 12 groups, 3 got it, drift 0.4, real effect | 6.3% | 93.3% | 99.6% | 0% | 94.3% |
| dated, 30 groups, 6 got it, drift 0.4, real effect | 12.3% | 87.3% | 99.6% | 0% | 95.4% |
| everybody, steady, 16 weeks | 0% | 1.3% | 1.3% |  | 98.7% |
| everybody, steady, 40 weeks | 0% | 0% | 0% |  | 100% |
| everybody, growing, 16 weeks | 0% | 0.7% | 0.7% |  | 99.3% |
| everybody, growing, 40 weeks | 0.3% | 1.0% | 1.0% |  | 99.0% |
| everybody, wandering, 16 weeks | 0.3% | 1.0% | 1.0% |  | 99.0% |
| everybody, wandering, 40 weeks | 0% | 0.7% | 0.7% |  | 99.3% |
| everybody, spike_before, 16 weeks | 100% | 0% |  |  |  |
| everybody, spike_before, 40 weeks | 100% | 0% |  |  |  |
| everybody, steady, 40 weeks, real effect +20% | 5.0% | 95.0% | 100% | 0% | 98.9% |
| everybody, steady, 40 weeks, a sale lifts both 40%, comparison given | 0% | 0.7% | 0.7% |  | 99.3% |

## Launches everybody got, run again with seed 63
The rule for unusual weeks before the launch was changed after the run above had started, so these cases were repeated
with a new seed. This table is the one that belongs to the released code.

| Case | Refused | Clear answer | Clear, of answered | Wrong sign | Range holds the truth |
|---|---|---|---|---|---|
| everybody, steady, 16 weeks | 0% | 1.0% | 1.0% |  | 99.0% |
| everybody, steady, 40 weeks | 0.3% | 1.3% | 1.3% |  | 98.7% |
| everybody, growing, 16 weeks | 0% | 0.7% | 0.7% |  | 99.3% |
| everybody, growing, 40 weeks | 0.3% | 0.3% | 0.3% |  | 99.7% |
| everybody, wandering, 16 weeks | 0% | 2.0% | 2.0% |  | 98.0% |
| everybody, wandering, 40 weeks | 0.3% | 1.0% | 1.0% |  | 99.0% |
| everybody, spike_before, 16 weeks | 100% | 0% |  |  |  |
| everybody, spike_before, 40 weeks | 100% | 0% |  |  |  |
| everybody, steady, 40 weeks, real effect +20% | 0% | 100% | 100% | 0% | 99.7% |
| everybody, steady, 40 weeks, a sale lifts both 40%, comparison given | 0% | 0% | 0% |  | 100% |
| known limit: everybody, steady, 40 weeks, a sale lifts it 40%, no comparison | 0% | 100% | 100% |  | 0% |

## Against the marks in ADR-062, set before the run
| Mark | Limit | Result |
|---|---|---|
| Clear answer when nothing happened, of all runs | at most 8% in every case | **Missed in one case of 39**: spending with customers picked, 3,000 people, 9.7%. The rest: 0 to 7.0% |
| The same, of the runs that got an answer | at most 10% | **Missed in three**: the same case (10.2%), and "wave" and "product", where 297 of 300 were refused and the 3 answers were all wrong |
| Clear answer pointing the wrong way | at most 2.5% | Held: none |
| Range holds the true effect, of the runs that got an answer | at least 90% | **Missed in two**: "wave" and "product" (none of 3 each). The rest: 91.2 to 100% |
| Refused, for ordinary files of 1,000 people or more | at most 15% | Held: at most 12.3% |

The known limit is not a pass or fail: with no second number, a sale in the launch weeks looks exactly like the launch.
