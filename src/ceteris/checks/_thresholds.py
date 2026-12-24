# ruff: noqa: E501
"""Every check threshold, with where it comes from. All fixed on 11 Nov 2026, before the T7 eval."""

OVERLAP_LOW = 0.05  # config.toml [checks]; common positivity bounds (cf. Crump et al. 2009 use 0.1)
OVERLAP_HIGH = 0.95
OVERLAP_MAX_SHARE = 0.10  # convention chosen here: fail if >10% of the relevant units sit outside
SMD_WARN = 0.10  # Austin (2009): |SMD| < 0.1 is "negligible imbalance"
SMD_FAIL = 0.25  # Rubin (2001), Stuart (2010): |SMD| > 0.25 means adjustment leans on extrapolation

# ADR-012 (12 Nov 2026, decided by Claude under delegated authority): randomised rollouts are judged
# against re-randomisation. Under true randomisation about 1% of tests fail at any size.
PERM_DRAWS = 500
PERM_P_FAIL = 0.01
PERM_P_WARN = 0.05

# ADR-062 (24 Dec 2026)
CHANCE = 2.5  # a weighted gap smaller than this many times its own noise can be luck
MIN_EXPECTED = 10  # results of each kind the smaller group would have had if the launch did nothing
