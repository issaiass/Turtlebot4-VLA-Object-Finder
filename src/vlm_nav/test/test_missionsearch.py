"""Mission search over mission records and journals (plan section 21, phase C)."""

import json

import pytest

from vlm_nav import missionsearch
from vlm_nav.observability import Journal
from vlm_nav.reasons import DEPTH_INVALID


def photo(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.png"
    path.write_bytes(name.encode())
    return str(path)


def mission(store, mission_id, text, day, findings=(), landmarks=()):
    """A record with one stop and photo per finding, and one photo per landmark."""
    stops, photos = [], {}

    def keep(path):
        photos[path] = {"path_annotated": path, "path_clean": None, "sha256": None, "taken_at": f"{day}T10:00:00",
                        "pose": [1.0, 2.0], "box": None}
        return path

    for number, (label, verdict) in enumerate(findings, start=1):
        path = keep(photo(store / "photos", f"{mission_id}_stop{number}"))
        stops.append({"n": number, "x": 1.0, "y": 0.5, "yaw": 0.0, "reason": "look there", "outcome": "done",
                      "findings": [{"label": label, "verdict": verdict}], "photo": path})
    marks = [{"name": label, "label": label, "x": 0.0, "y": 0.0, "photo": keep(photo(store / "photos", f"{label}"))}
             for label in landmarks]
    record = {"format": 1, "id": mission_id, "text": text, "language": "en", "mode": "plan", "status": "done",
              "created_at": f"{day}T09:00:00+00:00", "started_at": None, "finished_at": None, "stops": stops,
              "photos": photos, "landmarks": marks}
    (store / "records").mkdir(parents=True, exist_ok=True)
    (store / "records" / f"{mission_id}.json").write_text(json.dumps(record))


@pytest.fixture
def store(tmp_path):
    mission(tmp_path, "aaa111", "find the red chair", "2026-12-01", findings=[("red chair", "confirmed")])
    mission(tmp_path, "aab222", "check the aisle for a person", "2026-12-03",
            findings=[("red chair", "rejected"), ("person", "confirmed")])
    mission(tmp_path, "ccc333", "find the blue barrel", "2026-12-05", landmarks=["blue barrel"])
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "ccc333.pdf").write_bytes(b"pdf")
    return tmp_path


def ids(answer):
    return [summary["id"] for summary in answer["missions"]]


def test_the_list_shows_text_status_stops_and_confirmed_count_newest_first(store):
    answer = missionsearch.list_missions(store=store)
    assert ids(answer) == ["ccc333", "aab222", "aaa111"] and answer["recorded"] == 3
    middle = answer["missions"][1]
    assert (middle["text"], middle["status"]) == ("check the aisle for a person", "done")
    assert (middle["stops"], middle["confirmed"], middle["rejected"]) == (2, 1, 1)
    assert answer["missions"][0]["report"].endswith("reports/ccc333.pdf") and middle["report"] is None


def test_filter_by_mission_id_start_or_words_of_its_text(store):
    assert ids(missionsearch.list_missions(store=store, mission="aa")) == ["aab222", "aaa111"]
    assert ids(missionsearch.list_missions(store=store, mission="the red chair")) == ["aaa111"]
    assert ids(missionsearch.list_missions(store=store, mission="forklift")) == []


def test_filter_by_date_range_includes_both_ends(store):
    answer = missionsearch.list_missions(store=store, since="2026-12-03", until="2026-12-05")
    assert ids(answer) == ["ccc333", "aab222"]
    assert ids(missionsearch.list_missions(store=store, until="2026-12-01")) == ["aaa111"]


def test_label_and_verdict_must_hold_for_the_same_detection(store):
    assert ids(missionsearch.list_missions(store=store, label="Red Chair")) == ["aab222", "aaa111"]
    assert ids(missionsearch.list_missions(store=store, label="red chair", verdict="confirmed")) == ["aaa111"]
    assert ids(missionsearch.list_missions(store=store, verdict="rejected")) == ["aab222"]


def test_a_label_never_detected_and_filters_that_fit_nothing_say_so(store):
    assert missionsearch.list_missions(store=store, label="forklift")["message"] == "no matches for this label"
    none = missionsearch.list_missions(store=store, label="person", until="2026-12-01")
    assert none["message"] == "no mission passes these filters"


def test_a_journal_rejection_counts_for_the_label_of_its_stop_photo(store):
    Journal(store / "journal").record("aaa111", "model", "rejected", reason=DEPTH_INVALID, detail={"stop_id": 1})
    Journal(store / "journal").record("aaa111", "model", "rejected", reason=DEPTH_INVALID, detail={})
    assert ids(missionsearch.list_missions(store=store, label="red chair", verdict="rejected")) == ["aab222", "aaa111"]
    opened = missionsearch.open_mission(store=store, wanted="aaa111")
    assert opened["rejected_without_photo"] == [DEPTH_INVALID] and opened["journal_entries"] == 2


def test_missions_without_a_record_are_counted_not_listed(store):
    Journal(store / "journal").record("old999", "typed", "accepted")
    answer = missionsearch.list_missions(store=store)
    assert answer["without_record"] == 1 and "old999" not in ids(answer)


def test_open_a_mission_to_see_its_stops_and_their_photos(store):
    opened = missionsearch.open_mission(store=store, wanted="aab")
    assert [stop["number"] for stop in opened["stops"]] == [1, 2] and opened["other_photos"] == []
    assert [stop["photos"][0]["verdict"] for stop in opened["stops"]] == ["rejected", "confirmed"]
    text = missionsearch.render_mission(opened)
    assert "Stop 2 at (1.00, 0.50)" in text and "[x REJECTED]" in text and "[CONFIRMED]" in text


def test_a_mission_without_stops_shows_its_landmark_photos(store):
    opened = missionsearch.open_mission(store=store, wanted="ccc333")
    assert opened["stops"] == [] and opened["other_photos"][0]["verdict"] == "confirmed"
    assert "Photos not tied to a stop" in missionsearch.render_mission(opened)


def test_an_unknown_or_ambiguous_id_is_refused(store, capsys):
    with pytest.raises(ValueError, match="2 missions"):
        missionsearch.open_mission(store=store, wanted="aa")
    assert missionsearch.main(["show", "zzz", "--store", str(store)]) == 1
    assert "no recorded mission" in capsys.readouterr().err


def test_the_list_command_prints_and_writes_nothing(store, capsys):
    before = sorted((str(p), p.stat().st_mtime_ns) for p in store.rglob("*"))
    assert missionsearch.main(["list", "--store", str(store), "--label", "person"]) == 0
    assert "aab222" in capsys.readouterr().out
    assert before == sorted((str(p), p.stat().st_mtime_ns) for p in store.rglob("*"))


def test_a_bad_date_is_refused(store):
    with pytest.raises(SystemExit):
        missionsearch.main(["list", "--store", str(store), "--since", "yesterday"])
