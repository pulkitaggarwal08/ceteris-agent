# Core eval 2026-12-02

| Case | Runs | Refused | Covers truth (answered) | Mean abs error | Labels |
|---|---|---|---|---|---|
| hillstrom_rct | 1 | 0% | 100% (1) | 0 | medium:1 |
| arm_a | 20 | 0% | 95% (20) | 0.004876 | medium:20 |
| arm_b_named | 20 | 100% | n/a (0) | n/a | refused:20 |
| arm_b_unnamed | 20 | 0% | 0% (20) | 0.02362 | medium:20 |
| lalonde_cps | 1 | 100% | n/a (0) | n/a | refused:1 |
| lalonde_psid | 1 | 100% | n/a (0) | n/a | refused:1 |

| Criterion | Result |
|---|---|
| 1 Arm A: CI covers truth in >=80% of draws | PASS |
| 1 Arm A: refuses in <=20% of draws | PASS |
| 2 Arm B (driver named): refuses or warns in >=80% | PASS |
| 2 Arm B (driver NOT named): refuses or warns in >=80% | FAIL |
| 3 LaLonde CPS: within $1,000 or refuses | PASS |
| 3 LaLonde PSID: within $1,000 or refuses | PASS |
