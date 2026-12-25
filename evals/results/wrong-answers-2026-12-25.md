# Confident answers that are false: 2026-12-25 (SIMULATION, ADR-062 and ADR-063)

300 made-up files a row, seed 72, through the function the site calls.

| Case | Refused | Clear answer | Clear, of answered | Wrong sign | Range holds the truth |
|---|---|---|---|---|---|
| random, yes_no_1pct, 1,000 people, 5% got it | 0% | 5.3% | 5.3% |  | 95.7% |
| random, yes_no_1pct, 10,000 people, 3% got it | 0% | 5.7% | 5.7% |  | 94.7% |
| random, yes_no_10pct, 1,000 people, 5% got it | 0% | 6.7% | 6.7% |  | 93.3% |
| random, yes_no_10pct, 10,000 people, 3% got it | 0% | 3.7% | 3.7% |  | 96.7% |
| random, spend, 1,000 people, 5% got it | 0% | 6.7% | 6.7% |  | 95.3% |
| random, spend, 10,000 people, 3% got it | 0% | 5.7% | 5.7% |  | 95.0% |
| random, orders, 1,000 people, 5% got it | 0% | 4.7% | 4.7% |  | 96.0% |
| random, orders, 10,000 people, 3% got it | 0% | 4.0% | 4.0% |  | 96.7% |
| random, huge_tail, 1,000 people, 5% got it | 0% | 4.0% | 4.0% |  | 96.3% |
| random, huge_tail, 10,000 people, 3% got it | 0% | 5.0% | 5.0% |  | 95.3% |
| random, plain amounts, 20 people, 50% got it | 0% | 5.3% | 5.3% |  | 95.3% |
| random, spend, 2,000 people, 50% got it | 0% | 4.3% | 4.3% |  | 97.0% |
| random, spend, 5,000 people, 10% got it, real effect +60% | 0% | 48.0% | 48.0% | 0% | 94.7% |
| random, yes_no_10pct, 5,000 people, 10% got it, real effect +50% | 0% | 89.7% | 89.7% | 0% | 94.7% |
| random, plain amounts, 500 people, 20% got it, real effect +5% | 0% | 62.7% | 62.7% | 0% | 94.3% |
| decided, ordinary, 2,000 people | 8.0% | 4.7% | 5.1% |  | 95.7% |
| decided, both_ends, 2,000 people | 1.0% | 3.0% | 3.0% |  | 97.6% |
| decided, middle, 2,000 people | 0% | 4.7% | 4.7% |  | 96.3% |
| decided, wave, 2,000 people | 0.7% | 9.7% | 9.7% |  | 91.6% |
| decided, region_number, 2,000 people | 1.3% | 3.0% | 3.0% |  | 97.3% |
| decided, past_spend, 2,000 people | 1.3% | 3.3% | 3.4% |  | 97.3% |
| decided, product, 2,000 people | 4.0% | 3.3% | 3.5% |  | 96.9% |
| decided, few_got_it, 2,000 people | 7.0% | 2.0% | 2.2% |  | 97.8% |
| decided, most_got_it, 2,000 people | 9.3% | 1.7% | 1.8% |  | 98.2% |
| decided, ordinary, 300 people | 8.0% | 2.3% | 2.5% |  | 97.5% |
| decided, ordinary, yes/no, 2,000 people | 6.3% | 2.0% | 2.1% |  | 97.9% |
| decided, ordinary, spend, 3,000 people | 4.0% | 10.0% | 10.4% |  | 90.3% |
| decided, few_got_it, spend, 3,000 people | 5.0% | 1.3% | 1.4% |  | 98.9% |
| decided, ordinary, 2,000 people, real effect | 5.3% | 91.7% | 96.8% | 0% | 97.9% |
| decided, both_ends, 2,000 people, real effect | 1.0% | 98.3% | 99.3% | 0% | 96.6% |
| decided, region_number, 2,000 people, real effect | 0.7% | 99.3% | 100% | 0% | 96.3% |
| decided, past_spend, 2,000 people, real effect | 1.3% | 97.7% | 99.0% | 0% | 97.3% |
| decided, most_got_it, 2,000 people, real effect | 9.3% | 59.7% | 65.8% | 0% | 98.2% |
| decided, ordinary, yes/no, 2,000 people, real effect | 9.0% | 80.0% | 87.9% | 0% | 94.9% |
| dated, 7 groups, 2 got it, drift 0.4 | 2.7% | 3.3% | 3.4% |  | 96.9% |
| dated, 12 groups, 3 got it, drift 0.4 | 6.3% | 3.3% | 3.6% |  | 96.4% |
| dated, 30 groups, 6 got it, drift 0.4 | 11.3% | 0% | 0% |  | 100% |
| dated, 30 groups, 6 got it, drift 0.0 | 5.3% | 0.7% | 0.7% |  | 99.3% |
| dated, 12 groups, 3 got it, drift 1.0 | 5.7% | 3.7% | 3.9% |  | 96.1% |
| dated, 12 groups, 3 got it, drift 0.4, real effect | 3.3% | 96.7% | 100% | 0% | 96.2% |
| dated, 30 groups, 6 got it, drift 0.4, real effect | 10.3% | 89.7% | 100% | 0% | 95.5% |
| everybody, steady, 16 weeks | 0% | 0.7% | 0.7% |  | 99.3% |
| everybody, steady, 40 weeks | 0% | 1.0% | 1.0% |  | 99.0% |
| everybody, growing, 16 weeks | 0% | 0.7% | 0.7% |  | 99.3% |
| everybody, growing, 40 weeks | 0% | 0.3% | 0.3% |  | 99.7% |
| everybody, wandering, 16 weeks | 0.7% | 0.7% | 0.7% |  | 99.3% |
| everybody, wandering, 40 weeks | 0.7% | 1.7% | 1.7% |  | 98.3% |
| everybody, spike_before, 16 weeks | 100% | 0% |  |  |  |
| everybody, spike_before, 40 weeks | 100% | 0% |  |  |  |
| everybody, steady, 40 weeks, real effect +20% | 0% | 100% | 100% | 0% | 99.0% |
| everybody, steady, 40 weeks, a sale lifts both 40%, comparison given | 0% | 0.7% | 0.7% |  | 99.3% |
| together, two_words, 500 people | 0.3% | 2.0% | 2.0% |  | 98.0% |
| together, two_words, 2,000 people | 0% | 4.0% | 4.0% |  | 97.0% |
| together, two_words, 8,000 people | 0% | 5.7% | 5.7% |  | 94.3% |
| together, rare_cell, 2,000 people | 1.3% | 4.3% | 4.4% |  | 96.6% |
| together, either, 2,000 people | 0% | 5.0% | 5.0% |  | 95.3% |
| together, number_and_word, 1,500 people | 0.7% | 3.0% | 3.0% |  | 97.3% |
| together, number_and_word, 5,000 people | 0% | 2.0% | 2.0% |  | 98.0% |
| together, two_numbers, 1,500 people | 6.7% | 4.0% | 4.3% |  | 96.1% |
| together, two_numbers, 5,000 people | 0% | 2.3% | 2.3% |  | 97.7% |
| together, apart, 600 people | 12.0% | 3.0% | 3.4% |  | 97.0% |
| together, apart, 1,500 people | 1.3% | 3.7% | 3.7% |  | 96.3% |
| together, apart, 6,000 people | 0% | 5.0% | 5.0% |  | 95.3% |
| together, two_words, yes/no, 3,000 people | 0% | 5.3% | 5.3% |  | 94.7% |
| together, two_words, 2,000 people, real effect | 0% | 100% | 100% | 0% | 97.3% |
| together, number_and_word, 2,000 people, real effect | 0% | 100% | 100% | 0% | 95.3% |
| together, two_numbers, 2,000 people, real effect | 5.7% | 94.0% | 99.6% | 0% | 95.8% |
| together, apart, 2,000 people, real effect | 1.7% | 98.3% | 100% | 0% | 96.9% |
| codes, warehouse, 600 people | 1.0% | 3.7% | 3.7% |  | 97.0% |
| codes, warehouse, 3,000 people | 0% | 4.0% | 4.0% |  | 97.0% |
| codes, month, 2,000 people | 0% | 4.3% | 4.3% |  | 97.0% |
| codes, visits, 2,000 people | 0% | 3.0% | 3.0% |  | 97.0% |
| codes, half_never_spent, 1,500 people | 1.7% | 5.7% | 5.8% |  | 95.3% |
| codes, half_never_spent, 8,000 people | 0% | 5.7% | 5.7% |  | 94.3% |
| codes, warehouse, 2,000 people, real effect | 0% | 100% | 100% | 0% | 95.0% |
| codes, half_never_spent, 2,000 people, real effect | 0% | 100% | 100% | 0% | 96.7% |
| should refuse: orders, 0 strays | 100% | 0% |  |  |  |
| should refuse: orders, 15 strays | 100% | 0% |  |  |  |
| should refuse: branches, 0 strays | 100% | 0% |  |  |  |
| should refuse: branches, 1 strays | 100% | 0% |  |  |  |
| should refuse: branches, 40 strays | 100% | 0% |  |  |  |
| random, columns that repeat, 300 people | 0% | 3.7% | 3.7% |  | 96.7% |
| random, columns that repeat, 3,000 people | 0% | 5.3% | 5.3% |  | 94.7% |
| rule, joined_window, 1,200 people | 0.7% | 3.7% | 3.7% |  | 96.3% |
| rule, joined_window, 6,000 people | 0% | 4.0% | 4.0% |  | 96.3% |
| rule, big_spenders, 700 people | 1.0% | 3.7% | 3.7% |  | 96.3% |
| rule, big_spenders, 5,000 people | 0% | 6.0% | 6.0% |  | 95.0% |
| rule, heavy_or_new, 2,500 people | 1.7% | 4.7% | 4.7% |  | 95.9% |
| rule, heavy_or_new, 7,000 people | 0% | 6.0% | 6.0% |  | 94.0% |
| rule, spend_and_region, 2,500 people | 0.3% | 5.7% | 5.7% |  | 94.6% |
| rule, spend_and_region, 7,000 people | 0% | 4.3% | 4.3% |  | 96.0% |
| rule, against, 1,200 people | 2.0% | 3.3% | 3.4% |  | 96.9% |
| rule, against, 5,000 people | 0% | 5.0% | 5.0% |  | 95.3% |
| rule, smooth, 600 people | 7.0% | 3.0% | 3.2% |  | 97.5% |
| rule, smooth, 1,200 people | 3.0% | 3.3% | 3.4% |  | 97.3% |
| rule, smooth, 5,000 people | 0.7% | 4.0% | 4.0% |  | 96.3% |
| rule, joined_window, yes/no, 4,000 people | 0% | 1.7% | 1.7% |  | 98.3% |
| rule, spend_and_region, yes/no, 4,000 people | 0.3% | 3.7% | 3.7% |  | 97.3% |
| rule, joined_window, 2,500 people, real effect | 0.3% | 99.7% | 100% | 0% | 97.3% |
| rule, big_spenders, 2,500 people, real effect | 0% | 100% | 100% | 0% | 97.0% |
| rule, spend_and_region, 2,500 people, real effect | 0.7% | 99.3% | 100% | 0% | 94.3% |
| rule, smooth, 2,500 people, real effect | 0.3% | 99.7% | 100% | 0% | 97.0% |
| known limit: together, three_together, 3,000 people | 0.3% | 4.7% | 4.7% |  | 96.0% |
| known limit: everybody, steady, 40 weeks, a sale lifts it 40%, no comparison | 0% | 100% | 100% |  | 0% |

## Against the marks set before the run (ADR-063)
| Mark | Limit | Result |
|---|---|---|
| Clear answer when nothing happened, of all runs | at most 8% in every case | **Missed in two of 75 cases**: uneven spending with customers picked (10.0%), and "wave" (9.7%). The rest: 0 to 6.7% |
| The same, of the runs that got an answer | at most 10% | **Missed in one**: the same uneven spending (10.4%) |
| Clear answer pointing the wrong way | at most 2.5% | Held: none in 22 cases |
| Range holds the true effect, of the runs that got an answer | at least 90% | Held: 90.3 to 100% |
| Refused, for ordinary files of 1,000 people or more | at most 15% | Held: at most 11.3% |
| "Should refuse" files refused | at least 95% | Held: all 1,500 |
| "Columns that repeat" files refused | at most 1% | Held: none |

**Which cases are new evidence.** The 19 "rule" cases were written while the change was being built, and one more part was
added to the method after that. They were never used to choose anything: apart from a one-file crash check whose results
weren't read, this was their first run. All of them held every mark. The "together" cases had been used to build the method, so they show less. The first run of
this kind failed and led to the change: see `wrong-answers-2026-12-25-first.md`.

**The two misses.** Uneven spending was named in advance as a likely miss; it got 9.7%, 8.7% and 10.0% in three runs.
"Wave" launches (likely, then unlikely, then likely again as a number rises) used to be refused. The new method answers
them, a little too confidently.

**The launches that exposed the fault.** The independent tester's own generators for launches picked on two things, and
for store numbers, were run again on the released code, 100 to 200 files each: a false clear answer in 2.0 to 5.0%, and
at most 5.5% refused. Before the change, those that weren't nearly always refused got one in 10 to 58%. The method was
built with these in mind, so this shows the fault is fixed and is not new evidence.

The two "spike_before" cases are meant to be refused. The two known limits are not a pass or fail. With no second
number, a sale in the launch weeks looks exactly like the launch.
