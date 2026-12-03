import pytest

from vlm_nav.observability import Journal, input_hash, redact
from vlm_nav.reasons import ALL_CODES, TOOL_UNKNOWN


def test_rejections_are_recorded_with_a_reason_code_and_counted(tmp_path):
    journal = Journal(tmp_path, clock=lambda: 1_800_000_000.0)
    journal.record("m1", "typed", "rejected", input_text="fly to the moon", reason=TOOL_UNKNOWN, detail={"tool": "fly"})
    entries = journal.read("m1")
    assert entries[0]["reason"] == TOOL_UNKNOWN and entries[0]["decision"] == "rejected"
    assert journal.counts[TOOL_UNKNOWN] == 1


def test_input_text_is_hashed_not_stored(tmp_path):
    journal = Journal(tmp_path)
    journal.record("m1", "voice", "accepted", input_text="go to the dock")
    raw = (tmp_path / "m1.jsonl").read_text()
    assert "go to the dock" not in raw
    assert input_hash("go to the dock") in raw


def test_rejection_without_a_known_code_is_refused(tmp_path):
    with pytest.raises(ValueError):
        Journal(tmp_path).record("m1", "typed", "rejected", reason="MADE_UP")
    assert "TOOL_UNKNOWN" in ALL_CODES


def test_secret_fields_are_redacted():
    cleaned = redact({"gmail_app_password": "abcd", "pin": "482913", "nested": {"session_token": "x"}, "stop_id": 3})
    assert cleaned == {
        "gmail_app_password": "[redacted]",
        "pin": "[redacted]",
        "nested": {"session_token": "[redacted]"},
        "stop_id": 3,
    }


def test_retention_removes_only_old_journals(tmp_path):
    journal = Journal(tmp_path, clock=lambda: 0.0)
    journal.record("old", "typed", "accepted")
    journal.record("new", "typed", "accepted")
    old, new = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    import os

    os.utime(old, (0, 0))
    os.utime(new, (9_950_000, 9_950_000))  # inside the 1-day window
    assert journal.purge(retention_days=1, now=10_000_000) == 1
    assert not old.exists() and new.exists()
