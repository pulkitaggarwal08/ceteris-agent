"""ADR-056: Ceteris works without an AI key. The person answers three plain questions, nothing is
sent anywhere, and the answer is computed exactly as with a key."""

import pytest
from typer.testing import CliRunner

from ceteris import paths
from ceteris.cli import app as cli_app
from ceteris.templates import EXAMPLES


@pytest.fixture()
def no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "is_checkout", lambda: False)
    monkeypatch.setenv("CETERIS_HOME", str(tmp_path / "home"))
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "CETERIS_CONFIG", "CETERIS_ENV"):
        monkeypatch.delenv(k, raising=False)
    df, truth = EXAMPLES["onboarding"][0]()
    csv = tmp_path / "users.csv"
    df.to_csv(csv, index=False)
    note = tmp_path / "launch-note.md"
    note.write_text("New onboarding for iOS signups and paid-ads signups first.\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path, csv, note, truth


def _ask(csv, note, answers, *extra):
    q = "Did the new onboarding increase 30-day retention?"
    args = ["ask", q, "--data", str(csv), "--rollout", str(note), "--out", "report.md", *extra]
    return CliRunner().invoke(cli_app, args, input="\n".join(answers) + "\n")


def test_no_key_asks_plain_questions_and_answers(no_key):
    tmp, csv, note, truth = no_key
    answers = [
        "new_onboarding",  # step 1: the change
        "8",  # step 1: the result, by number (retained_d30 is 8th)
        "3",  # step 2: someone picked who got it
        "",  # step 2: no sentence pasted
        "platform, acquisition_channel",  # step 2: what decided it
        "2, 5",  # step 3: signup_week, pre_signup_visits (numbers in the candidate list)
        "y",  # step 3: known before the change
    ]
    r = _ask(csv, note, answers)
    assert r.exit_code == 0, r.output
    out = r.output
    assert "No AI key found" in out and "Step 3 of 3" in out
    assert "can't read launch-note.md" in out
    assert "Always included, because they decided who got it: platform, acquisition_channel" in out
    assert "percentage points" in out and "**" not in out
    report = (tmp / "report.md").read_text()
    assert "# Effect of new_onboarding on retained_d30" in report
    assert "3,240 users who got it" in report  # the unit comes from the user_id column
    assert "Full report:" in out and "Traceback" not in out


def test_nothing_proposed_still_asks_for_columns_rather_than_defaulting_to_none(no_key):
    """Without the AI there are no suggested columns; the step must ask, not silently use none."""
    _, csv, note, _ = no_key
    answers = ["new_onboarding", "retained_d30", "3", "", "platform", "", "y"]
    r = _ask(csv, note, answers)
    assert "Which were known before the change?" in r.output
    assert r.exit_code == 0, r.output


def test_a_driver_missing_from_the_file_leads_to_a_refusal(no_key):
    _, csv, note, _ = no_key
    answers = ["new_onboarding", "retained_d30", "3", "", "growth team priority", "", ""]
    r = _ask(csv, note, answers)
    assert r.exit_code == 0, r.output
    assert "No answer" in r.output and "growth team priority" in r.output


def test_yes_without_a_key_stops_with_a_plain_message(no_key):
    _, csv, note, _ = no_key
    r = _ask(csv, note, [], "--yes")
    assert r.exit_code == 2 and "no AI key is set" in r.output


def test_spelled_out_numbers_are_fenced():
    from ceteris.agents.report import _WORD_NUM

    assert _WORD_NUM.search("an increase of plus four point four percentage points")
    assert _WORD_NUM.search("based on three thousand users")
    assert _WORD_NUM.search("two percentage points")
    assert not _WORD_NUM.search("one of the checks did not run, and no one should rely on it alone")


def test_answering_no_at_the_before_check_lets_you_pick_again(no_key):
    _, csv, note, _ = no_key
    # picks completed_onboarding (6, measured after), says n, re-picks 2 and 5, says y
    answers = ["new_onboarding", "retained_d30", "3", "", "3, 4", "6", "n", "2, 5", "y"]
    r = _ask(csv, note, answers)
    assert r.exit_code == 0, r.output
    assert "Then pick again" in r.output and "percentage points" in r.output


def test_a_typo_in_what_decided_it_is_caught_on_the_spot(no_key):
    _, csv, note, _ = no_key
    answers = ["new_onboarding", "retained_d30", "3", "", "platfrom", "n", "3, 4", "2, 5", "y"]
    r = _ask(csv, note, answers)
    assert r.exit_code == 0, r.output
    assert "platfrom: not a column in your file" in r.output and "percentage points" in r.output
