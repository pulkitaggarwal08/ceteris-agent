# ADR-012: randomised rollouts are judged against re-randomisation.
def test_vectorised_smd_matches_the_loop():
    import numpy as np
    import pandas as pd

    from ceteris.checks.balance import _max_smd, balance_check
    from ceteris.methods._common import design_matrix

    rng = np.random.default_rng(3)
    df = pd.DataFrame({"a": rng.normal(size=300), "b": rng.choice(["x", "y", "z"], 300), "k": 1.0})
    t = rng.binomial(1, 0.5, 300).astype(float)
    loop = balance_check(df, t, ["a", "b", "k"], None, "ATE").metric
    vec = _max_smd(design_matrix(df, ["a", "b", "k"]), t[None, :])[0]
    assert abs(loop - vec) < 1e-9


def test_permutation_rule_passes_chance_and_fails_real_imbalance():
    import numpy as np
    import pandas as pd

    from ceteris.checks.balance import balance_check

    rng = np.random.default_rng(0)
    n = 100
    df = pd.DataFrame({f"x{i}": rng.normal(size=n) for i in range(8)})
    fails = 0
    for s in range(40):  # genuinely random splits of 100 people with 8 traits
        t = np.random.default_rng(100 + s).permutation(np.r_[np.ones(50), np.zeros(50)])
        fails += balance_check(df, t, list(df), None, "ATE", permutation_seed=s).status == "fail"
    assert fails <= 2
    t = (df.x0 > df.x0.median()).to_numpy(float)  # assignment decided by x0: not random
    r = balance_check(df, t, list(df), None, "ATE", permutation_seed=0)
    assert r.status == "fail" and "re-randomisations" in r.detail
    again = balance_check(df, t, list(df), None, "ATE", permutation_seed=0)
    assert again.detail == r.detail  # deterministic (ADR-002)


def test_random_readout_never_claims_the_groups_match():
    import numpy as np
    import pandas as pd

    from ceteris.core import analyze
    from ceteris.readout import build_readout
    from ceteris.schema import CausalQuestion, Evidence, RolloutStory

    q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATE")
    story = RolloutStory(
        assignment_type="randomized", evidence=[Evidence(source="text", url_or_path="n", quote="r")]
    )
    for s in range(60):  # find a genuinely random small split with a large SMD that still passes
        rng = np.random.default_rng(s)
        df = pd.DataFrame({f"x{i}": rng.normal(size=60) for i in range(8)})
        df["t"] = rng.permutation(np.r_[np.ones(30), np.zeros(30)])
        df["y"] = rng.normal(size=60)
        v = analyze(df, q, story, [f"x{i}" for i in range(8)], None, 0)
        bal = next(c for c in v.checks if c.name == "balance")
        if bal.status == "pass" and bal.metric > 0.25:
            break
    else:
        raise AssertionError("no such sample found")
    text = next(c for c in build_readout(v, q, False)["checks"] if c["name"] == "balance")
    assert "match" not in text["plain"] and "random assignment" in text["plain"]
