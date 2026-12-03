"""T11 scorer: metrics are computed correctly and bad labels are rejected."""

import pytest

from evals.rollout.score import load_labels, score


def row(label, pred, drivers=(), pred_drivers=(), error=None, conf="sure"):
    return {
        "assignment_type": label,
        "pred_type": pred,
        "drivers": list(drivers),
        "pred_drivers": list(pred_drivers),
        "error": error,
        "confidence": conf,
    }


def test_metrics():
    rows = [
        row("randomized", "randomized"),
        row("targeted", "staggered", ["wiki"], ["wiki"]),
        row("opt_in", None, ["self_selection"], error="x"),
        row("unknown", "unknown", (), ["w"]),
    ]
    s = score(rows)
    assert s["accuracy"] == 0.5 and s["errors"] == 1 and s["randomized_recall"] == 1.0
    assert s["driver_named_when_labelled"] == 0.5 and s["driver_invented_when_none"] == 0.5
    assert s["confusions"]["targeted -> staggered"] == 1


def test_unlabelled_sheet_is_rejected(tmp_path):
    p = tmp_path / "labels.csv"
    p.write_text("id,text,assignment_type,drivers,confidence,notes\nR01,t,,,,\n")
    with pytest.raises(SystemExit, match="R01"):
        load_labels(p)
