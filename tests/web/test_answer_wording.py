"""Answer-page wording found in the browser on 19 Nov: the column name in the headline,
a stray '; ' in open doubts, and the CLI's '--placebo' shown on the page."""

from types import SimpleNamespace

from ceteris.web.app import outcome_words


def _spec(kind, table="orders", start="2026-05-04", end="2026-06-01", value=""):
    out = {"name": "orders_after", "table": table, "unit_column": "user_id", "kind": kind,
           "value_column": value, "window": {"start": start, "end": end}}  # fmt: skip
    return SimpleNamespace(
        outcome="orders_after", table_request={"unit_column": "user_id", "outcome": out}
    )


def test_outcome_words_describe_the_measure():
    assert outcome_words(_spec("any")) == "the share of users with any orders within 28 days"
    assert (
        outcome_words(_spec("count", table="orders_2026"))
        == "the number of orders per user within 28 days"
    )
    assert (
        outcome_words(_spec("sum", value="amount"))
        == "the total amount of orders per user within 28 days"
    )


def test_outcome_words_fall_back_to_the_column():
    assert outcome_words(SimpleNamespace(outcome="converted", table_request=None)) == "'converted'"
    assert outcome_words(None) == "the outcome"


def test_open_doubts_have_no_empty_reason_and_no_cli_flag_from_the_agent():
    import inspect

    from ceteris import readout
    from ceteris.agent import tools

    src = inspect.getsource(readout.build_readout)
    assert 'if r.strip(" .")' in src  # empty reasons are dropped before joining
    assert "--placebo" not in inspect.getsource(tools.run_spec)
    assert "choose a pre-change number:" not in str(readout.WHY_NOT_HIGH)
