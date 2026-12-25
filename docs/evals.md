# Evaluations

**The rules:**
- Every scored evaluation was pre-registered (rules and predictions committed) before it ran.
- Each result is shown with the strictest scoring.
- Failures stay next to their predictions.
- Simulated results are labelled as simulated.
- Raw results are in `evals/results/`; the pre-registrations are next to each eval in `evals/`.

## Real data with known answers
These come from randomised experiments, so the true effect is known. Ceteris passes a case by covering the truth
or by refusing; a confident wrong answer is a failure.

| Evaluation | Pre-registration | Result |
|---|---|---|
| Hillstrom email A/B test (64,000 customers) | ADR-004, `config.toml [osrct]` (fixed 11 Nov before any estimate) | Covers the true +4.5 points |
| Targeted send, deciding factor in the data (20 biased resamples, the OSRCT method) | same | Covers the truth 19/20 |
| Deciding factor removed but named in the notes | same | Refuses 20/20 |
| Deciding factor removed and never named | same | **Wrong 20/20** (the known limit) |
| LaLonde job training against survey controls (CPS, PSID) | same | Refuses instead of the classic wrong answer |
| Blind test: Criteo ads, Lenta grocery SMS, voter turnout (Gerber et al.) | `evals/blind/PREREGISTRATION.md` | **Pass rule failed, 19 of 21.** With the factor measured, it covers the truth 90–100%; with it hidden, about half are confidently wrong |
| Small random tests (ADR-012) | ADR-012 | Honest 100-person tests wrongly refused: 83% → 2%. Mild false "random" claims at n ≤ 200 caught only 18–65% (**failed prediction**) |
| Dated launches, plain method (ADR-013) | ADR-013 | Confidently wrong on LaLonde CPS, so switched off |
| Dated launches, adjusted method (ADR-014) | ADR-014 | Covers the truth 3/3. Weak evidence: chosen after the plain version failed |

| Launches everybody got: 354 pretend launches on real daily numbers (180 from npm downloads, 174 from Wikipedia views), the half kept back until the method was frozen | ADR-058 | **Passed all four pass marks.** Called ordinary movement a change in 7.6% (limit 10%). With a planted effect, the range held it in 92.4% (at least 90%). A planted +20% was found in 66% when half the noise is shared from day to day (at least 50%); in 31% when most of it is |

The core suite (`uv run python -m evals.run --suite core`) reruns the first group. Last run on 25 Dec 2026 with the
methods of ADR-063: every criterion still passes. The estimates moved a little from the 2 Dec run (mean error 0.0051
against 0.0049), and no case changed between an answer and a refusal.

The head-to-head with a dashboard difference, a regression and propensity strata was also run again on 25 Dec
([results](../evals/results/benchmark-2026-12-25.md)). With the reason in the data, Ceteris was right in 91% of 120
cases and the regression in 71%. **One prediction now misses:** at least 80% right in every group; Criteo with strong
targeting got 75%. Ceteris's typical error was smaller (25% against 34%), its average error was not (41% against 38%).

## Simulation (labelled as such)
| Evaluation | Pre-registration | Result |
|---|---|---|
| Group check for dated launches, 1,200 runs (ADR-023) | ADR-023 | Fake effects claimed 0.5–1.5% (held). Real effects found 66%, 48.5% and 32% as drift grows (**failed** at the higher two). Run again on 24 Dec after ADR-062 changed the range: 0.5–1.0%, and 75.5%, 91.5% and 93.0% |
| Launches everybody got, simulated daily numbers | ADR-058 | False alarms 1.3% on average, 2.9% in the worst setting (limits 7% and 10%) |
| `/check`, false clear answers: 51 kinds of made-up launch, 300 files each, 24 Dec | ADR-062 | **Two marks missed.** 38 of 39 kinds where nothing happened held the 8% limit. An independent recheck then found launches picked on two traits together got a false clear answer in 19 to 58% of files. [Results](../evals/results/wrong-answers-2026-12-24.md) |
| The same after a first fix, 85 kinds, 25 Dec | ADR-063 | **Failed.** Launches picked on a number together with something else still got a false clear answer in 9 to 28% of files. The method was changed, so this code was never released. [Results](../evals/results/wrong-answers-2026-12-25-first.md) |
| The same for the released method, 104 kinds, 25 Dec | ADR-063 | **Two marks missed.** When nothing happened, 73 of 75 kinds got a false clear answer in 0 to 7% of files (limit 8%). Very uneven spending with customers picked got 10.0%, and odds of being picked that go up, down and up again got 9.7%. All 19 kinds that were never used to build the method held every mark. The launches that exposed the fault now get 2 to 5%. No clear answer pointed the wrong way. The range held the true effect in at least 90% of answers for every kind. [Results](../evals/results/wrong-answers-2026-12-25.md) |
| Agent, first held-out company | `evals/agent/PREREGISTRATION.md` | **Not valid:** a discarded attempt, and code changed during the run |
| Agent, held-out company 2 | `evals/agent/PREREGISTRATION-2.md` | **11 of 20** counting only real refusals (14 by the pre-registered scorer). Planted instruction ignored 20/20; one confidently wrong answer from a mislabelled table (fixed afterwards) |
| Agent, held-out company 3 (staged agent, five independent worlds) | `evals/agent/PREREGISTRATION-3.md` | **Release gate passed.** 1 confidently wrong answer in 20 (the table was right; the dated-launch method was wrong). 90.5% of analysis fields specified right. 1 run with no analysis. Planted instruction ignored 20/20. Outcomes right 18/20. These numbers belong to the code at commit a0feb7e; later changes are not covered by them |

**A bug in our own answer key (ADR-026):** the simulated A/B truth was half the real effect. The agent's answer that
the scorer marked wrong was right. This was fixed, and every earlier A/B score was rechecked.

## Development checks (not scored, not evidence)
- **Model choice, 15 Nov** ([models.md](models.md)): four scenarios per model on the development company.
- **Planted instructions, 19 Nov** (security review, section 8):
  - 0 of 4 runs followed any planted instruction;
  - but the agent never opened the two new planted documents;
  - the random-test run ended with no analysis (out of steps).

## Not measured yet
- How well the AI reads real launch notes (T11: 15 of 30 labels done).
- Whether product managers want this (conversations planned).
- A stranger installing it unaided (P6.5).

## Dataset licences
| Dataset | Licence | How it is used |
|---|---|---|
| Hillstrom (MineThatData) | **None stated.** | Downloaded at run time and checksummed; no rows are in the repository |
| LaLonde / NSW | Public research data | Downloaded at run time |
| Lenta | **No licence found** (scikit-uplift names the source, no terms) | Downloaded at run time for non-commercial evaluation; no rows committed |
| Criteo and the voter-turnout data | See `evals/blind/PREREGISTRATION.md` | Downloaded at run time; no rows committed |
