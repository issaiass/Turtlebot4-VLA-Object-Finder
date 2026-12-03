"""Photo records for diagnosis: the annotated photo, the clean frame, and the decision that was made."""

import json

import cv2
import numpy as np
import pytest

from vlm_nav.photos import write_photo_record


def test_a_sighting_keeps_the_clean_frame_and_the_decision(tmp_path):
    frame = np.full((240, 320, 3), fill_value=40, dtype=np.uint8)
    frame[80:130, 190:230] = (0, 0, 200)
    path = tmp_path / "red_chair_0001.png"
    write_photo_record(path, frame, (191, 82, 227, 131), "red chair", "red chair", [5.5, -1.2])
    assert path.is_file()
    clean = tmp_path / "red_chair_0001_clean.png"
    assert clean.is_file()
    record = json.loads((tmp_path / "red_chair_0001.json").read_text())
    assert record["identity_answer"] == "red chair" and record["robot_pose"] == [5.5, -1.2]
    assert record["box"] == [191, 82, 227, 131]


def test_a_diagnostic_record_is_written_as_json(tmp_path):
    from vlm_nav.photos import write_diagnostic

    write_diagnostic(tmp_path / "diagnostics", "closer_001", {"closer_look": 1, "box": [1, 2, 3, 4]})
    record = json.loads((tmp_path / "diagnostics" / "closer_001.json").read_text())
    assert record == {"closer_look": 1, "box": [1, 2, 3, 4]}


@pytest.mark.parametrize("box", [(191, 82, 227, 131), (0, 0, 60, 90), (290, 200, 320, 240)])
def test_the_name_and_score_tag_is_drawn_inside_the_image_for_any_box(tmp_path, box):
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    path = tmp_path / "green_crate_0001.png"
    write_photo_record(path, frame, box, "green crate", identity=None, pose=None, score=0.9731)
    drawn = cv2.imread(str(tmp_path / "green_crate_0001.png"))
    white = np.all(drawn > 200, axis=2)
    assert white.sum() > 40  # the white text is there
    assert json.loads((tmp_path / "green_crate_0001.json").read_text())["score"] == 0.9731
