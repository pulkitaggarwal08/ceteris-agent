"""T11 labelling page: saves only the owner's fields, never touches id/text, never suggests."""

import csv
import shutil

import pytest

from evals.rollout import label_server as ls


@pytest.fixture
def sheet(tmp_path, monkeypatch):
    p = tmp_path / "labels.csv"
    shutil.copy(ls.LABELS, p)
    monkeypatch.setattr(ls, "LABELS", p)
    return p


def test_save_writes_one_row_and_keeps_text(sheet):
    before = list(csv.DictReader(sheet.open()))
    ls.save(
        {
            "id": "R01",
            "assignment_type": "opt_in",
            "drivers": "Self Selection; wiki",
            "confidence": "sure",
            "notes": "  a  note ",
        }
    )
    after = list(csv.DictReader(sheet.open()))
    assert [r["text"] for r in after] == [r["text"] for r in before]
    assert after[0]["drivers"] == "self_selection;wiki" and after[0]["notes"] == "a note"
    assert after[1:] == before[1:]  # other rows untouched (the real sheet may be partly labelled)


def test_drivers_dropped_for_randomized_and_bad_values_refused(sheet):
    row = ls.save(
        {"id": "R02", "assignment_type": "randomized", "drivers": "x", "confidence": "unsure"}
    )
    assert row["drivers"] == ""
    for bad in (
        {"id": "R02", "assignment_type": "maybe"},
        {"id": "ZZ"},
        {"id": "R02", "assignment_type": "unknown", "confidence": "kinda"},
    ):
        with pytest.raises(ValueError):
            ls.save(bad)


def test_page_has_no_suggestion_logic():
    page = (ls.HERE / "label_page.html").read_text().lower()
    assert (
        "gemini" not in page
        and "/api/rollout" not in page
        and "suggest" not in page.replace("never suggests", "")
    )
