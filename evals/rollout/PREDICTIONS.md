# Pre-registered predictions for the first T11 run

Written on 2026-11-11, **before any labels exist and before Gemini has seen these 30 texts.**
Prompt: `rollout.md` v1. Model: `gemini-3.5-flash-lite`. **No prompt changes are allowed between labelling and the first scored run.**

| Metric | Prediction |
|---|---|
| assignment_type accuracy (all 30) | 60–75% |
| Most common confusions | targeted ↔ staggered (wiki-by-wiki deployments); opt_in ↔ targeted (beta features offered only on some wikis) |
| Randomised items read as randomised | ≥ 85% (the texts say "randomly" or "50%") |
| Quote-verification failures (paraphrase twice) | ≤ 2 of 30 |
| Names a driver when the label has one | 70–85% |
