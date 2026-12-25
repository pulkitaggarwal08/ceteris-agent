# First run, marks missed: 2026-12-25 (SIMULATION, ADR-062 and ADR-063)

300 made-up files a row, seed 71, through the function the site calls.

| Case | Refused | Clear answer | Clear, of answered | Wrong sign | Range holds the truth |
|---|---|---|---|---|---|
| random, yes_no_1pct, 1,000 people, 5% got it | 0% | 5.0% | 5.0% |  | 95.3% |
| random, yes_no_1pct, 10,000 people, 3% got it | 0% | 3.0% | 3.0% |  | 98.0% |
| random, yes_no_10pct, 1,000 people, 5% got it | 0% | 5.0% | 5.0% |  | 95.0% |
| random, yes_no_10pct, 10,000 people, 3% got it | 0% | 4.7% | 4.7% |  | 95.7% |
| random, spend, 1,000 people, 5% got it | 0% | 7.3% | 7.3% |  | 94.7% |
| random, spend, 10,000 people, 3% got it | 0% | 5.7% | 5.7% |  | 94.3% |
| random, orders, 1,000 people, 5% got it | 0% | 7.0% | 7.0% |  | 94.0% |
| random, orders, 10,000 people, 3% got it | 0% | 5.3% | 5.3% |  | 95.0% |
| random, huge_tail, 1,000 people, 5% got it | 0% | 6.0% | 6.0% |  | 94.3% |
| random, huge_tail, 10,000 people, 3% got it | 0% | 6.0% | 6.0% |  | 95.0% |
| random, plain amounts, 20 people, 50% got it | 0% | 5.3% | 5.3% |  | 95.0% |
| random, spend, 2,000 people, 50% got it | 0% | 4.0% | 4.0% |  | 96.0% |
| random, spend, 5,000 people, 10% got it, real effect +60% | 0% | 46.3% | 46.3% | 0% | 92.7% |
| random, yes_no_10pct, 5,000 people, 10% got it, real effect +50% | 0% | 88.0% | 88.0% | 0% | 93.3% |
| random, plain amounts, 500 people, 20% got it, real effect +5% | 0% | 57.3% | 57.3% | 0% | 94.7% |
| decided, ordinary, 2,000 people | 8.3% | 5.3% | 5.8% |  | 95.3% |
| decided, both_ends, 2,000 people | 3.0% | 5.7% | 5.8% |  | 94.2% |
| decided, middle, 2,000 people | 0.3% | 4.0% | 4.0% |  | 97.0% |
| decided, wave, 2,000 people | 99.7% | 0.3% | 100% |  | 0% |
| decided, region_number, 2,000 people | 0% | 4.0% | 4.0% |  | 97.0% |
| decided, past_spend, 2,000 people | 1.3% | 5.0% | 5.1% |  | 95.3% |
| decided, product, 2,000 people | 5.3% | 3.7% | 3.9% |  | 96.5% |
| decided, few_got_it, 2,000 people | 10.7% | 3.3% | 3.7% |  | 96.3% |
| decided, most_got_it, 2,000 people | 11.0% | 0.3% | 0.4% |  | 99.6% |
| decided, ordinary, 300 people | 12.7% | 4.3% | 5.0% |  | 95.8% |
| decided, ordinary, yes/no, 2,000 people | 9.7% | 3.3% | 3.7% |  | 96.7% |
| decided, ordinary, spend, 3,000 people | 5.3% | 8.7% | 9.2% |  | 91.5% |
| decided, few_got_it, spend, 3,000 people | 9.3% | 4.0% | 4.4% |  | 95.6% |
| decided, ordinary, 2,000 people, real effect | 10.3% | 88.7% | 98.9% | 0% | 96.3% |
| decided, both_ends, 2,000 people, real effect | 3.3% | 96.3% | 99.7% | 0% | 96.9% |
| decided, region_number, 2,000 people, real effect | 0% | 100% | 100% | 0% | 95.3% |
| decided, past_spend, 2,000 people, real effect | 0.7% | 99.3% | 100% | 0% | 95.3% |
| decided, most_got_it, 2,000 people, real effect | 10.0% | 60.0% | 66.7% | 0% | 99.3% |
| decided, ordinary, yes/no, 2,000 people, real effect | 8.0% | 91.3% | 99.3% | 0% | 97.8% |
| dated, 7 groups, 2 got it, drift 0.4 | 4.3% | 5.0% | 5.2% |  | 95.1% |
| dated, 12 groups, 3 got it, drift 0.4 | 5.3% | 2.7% | 2.8% |  | 97.2% |
| dated, 30 groups, 6 got it, drift 0.4 | 10.7% | 0.3% | 0.4% |  | 99.6% |
| dated, 30 groups, 6 got it, drift 0.0 | 5.0% | 0% | 0% |  | 100% |
| dated, 12 groups, 3 got it, drift 1.0 | 6.7% | 4.7% | 5.0% |  | 95.4% |
| dated, 12 groups, 3 got it, drift 0.4, real effect | 7.3% | 92.3% | 99.6% | 0% | 95.0% |
| dated, 30 groups, 6 got it, drift 0.4, real effect | 10.7% | 89.3% | 100% | 0% | 97.8% |
| everybody, steady, 16 weeks | 0.3% | 0.3% | 0.3% |  | 99.7% |
| everybody, steady, 40 weeks | 0% | 0% | 0% |  | 100% |
| everybody, growing, 16 weeks | 0% | 0.3% | 0.3% |  | 99.7% |
| everybody, growing, 40 weeks | 0.3% | 0.7% | 0.7% |  | 99.3% |
| everybody, wandering, 16 weeks | 0% | 1.3% | 1.3% |  | 98.7% |
| everybody, wandering, 40 weeks | 0.3% | 1.0% | 1.0% |  | 99.0% |
| everybody, spike_before, 16 weeks | 100% | 0% |  |  |  |
| everybody, spike_before, 40 weeks | 100% | 0% |  |  |  |
| everybody, steady, 40 weeks, real effect +20% | 0% | 100% | 100% | 0% | 98.0% |
| everybody, steady, 40 weeks, a sale lifts both 40%, comparison given | 0% | 1.3% | 1.3% |  | 98.7% |
| together, two_words, 500 people | 0% | 3.7% | 3.7% |  | 96.7% |
| together, two_words, 2,000 people | 0% | 4.3% | 4.3% |  | 96.0% |
| together, two_words, 8,000 people | 0% | 5.0% | 5.0% |  | 95.3% |
| together, rare_cell, 2,000 people | 1.7% | 2.7% | 2.7% |  | 97.3% |
| together, either, 2,000 people | 0% | 2.7% | 2.7% |  | 97.7% |
| together, number_and_word, 1,500 people | 1.3% | 11.0% | 11.1% |  | 89.2% |
| together, number_and_word, 5,000 people | 6.7% | 25.7% | 27.5% |  | 74.6% |
| together, two_numbers, 1,500 people | 25.3% | 8.7% | 11.6% |  | 88.8% |
| together, two_numbers, 5,000 people | 30.0% | 27.7% | 39.5% |  | 65.2% |
| together, apart, 600 people | 11.3% | 3.0% | 3.4% |  | 97.0% |
| together, apart, 1,500 people | 5.3% | 3.3% | 3.5% |  | 97.2% |
| together, apart, 6,000 people | 0% | 4.7% | 4.7% |  | 95.7% |
| together, two_words, yes/no, 3,000 people | 0% | 8.0% | 8.0% |  | 92.0% |
| together, two_words, 2,000 people, real effect | 0.3% | 99.7% | 100% | 0% | 95.7% |
| together, number_and_word, 2,000 people, real effect | 0.7% | 99.3% | 100% | 0% | 88.3% |
| together, two_numbers, 2,000 people, real effect | 17.0% | 83.0% | 100% | 0% | 87.6% |
| together, apart, 2,000 people, real effect | 3.0% | 97.0% | 100% | 0% | 96.6% |
| codes, warehouse, 600 people | 0% | 3.3% | 3.3% |  | 97.7% |
| codes, warehouse, 3,000 people | 0% | 6.3% | 6.3% |  | 95.7% |
| codes, month, 2,000 people | 0% | 5.0% | 5.0% |  | 95.3% |
| codes, visits, 2,000 people | 0% | 3.7% | 3.7% |  | 97.3% |
| codes, half_never_spent, 1,500 people | 1.0% | 4.0% | 4.0% |  | 96.6% |
| codes, half_never_spent, 8,000 people | 0% | 5.3% | 5.3% |  | 95.0% |
| codes, warehouse, 2,000 people, real effect | 0.7% | 99.3% | 100% | 0% | 95.3% |
| codes, half_never_spent, 2,000 people, real effect | 0% | 100% | 100% | 0% | 96.3% |
| should refuse: orders, 0 strays | 100% | 0% |  |  |  |
| should refuse: orders, 15 strays | 100% | 0% |  |  |  |
| should refuse: branches, 0 strays | 100% | 0% |  |  |  |
| should refuse: branches, 1 strays | 100% | 0% |  |  |  |
| should refuse: branches, 40 strays | 100% | 0% |  |  |  |
| random, columns that repeat, 300 people | 0% | 6.7% | 6.7% |  | 94.3% |
| random, columns that repeat, 3,000 people | 0% | 6.7% | 6.7% |  | 94.3% |
| known limit: together, three_together, 3,000 people | 1.7% | 17.3% | 17.6% |  | 84.7% |
| known limit: everybody, steady, 40 weeks, a sale lifts it 40%, no comparison | 0% | 100% | 100% |  | 0% |

## Against the marks set before the run
**Missed.** The method was changed afterwards, so this table describes code that was never released. It is kept because
a run that failed should stay on the record. The released code has its own file.

| Mark | Limit | Result |
|---|---|---|
| Clear answer when nothing happened, of all runs | at most 8% | **Missed in five cases**: picked on a number and a word (11.0%, 25.7%), on two numbers (8.7%, 27.7%), and uneven spending with customers picked (8.7%) |
| The same, of the runs that got an answer | at most 10% | **Missed**: the same four picked-on-two cases (11.1 to 39.5%), and "wave", where 299 of 300 were refused and the one answer was wrong |
| Wrong sign | at most 2.5% | Held: none |
| Range holds the true effect | at least 90% | **Missed**: the same two kinds, 65.2 to 89.2% (with a real effect 87.6 and 88.3%), and the one "wave" answer |
| Refused, for ordinary files of 1,000 or more | at most 15% | **Missed** for two numbers together: 17 to 30% |
| "Should refuse" files refused | at least 95% | Held: all 1,500 |
| "Columns that repeat" refused | at most 1% | Held: none |
