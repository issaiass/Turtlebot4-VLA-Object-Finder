import re

import numpy as np
import cv2
from pypdf import PdfReader

from vlm_nav.report import build_report, sha256_file, summary_prompt


def photo(path, value):
    frame = np.full((120, 160, 3), value, np.uint8)
    cv2.imwrite(str(path), frame)
    return path


def test_report_has_one_page_per_stop_and_a_summary(tmp_path):
    stops = [
        {
            "stop_id": 1,
            "reason": "aisle A",
            "photo": str(photo(tmp_path / "a.png", 40)),
            "time": "10:00",
            "findings": [{"label": "red chair", "verdict": "confirmed", "confidence": 0.9}],
        },
        {"stop_id": 2, "reason": "dock", "photo": str(photo(tmp_path / "b.png", 200)), "time": "10:05", "findings": []},
    ]
    out = build_report(
        tmp_path / "report.pdf",
        "check the aisles <urgent> & dock",
        stops,
        "Found one red chair at aisle A.",
        generated="2026-11-26 10:10 UTC",
    )
    reader = PdfReader(str(out))
    # title page + one page per stop + summary page
    assert len(reader.pages) == 4
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Stop 1" in text and "Stop 2" in text and "Summary" in text
    assert "red chair" in text and "(none)" in text
    assert sha256_file(tmp_path / "a.png") in text


def test_summary_prompt_names_every_stop_and_verdict():
    prompt = summary_prompt(
        "mission",
        [
            {
                "stop_id": 1,
                "reason": "aisle A",
                "findings": [{"label": "red chair", "verdict": "unverified", "confidence": 0.5}],
            },
            {"stop_id": 2, "reason": "dock", "findings": []},
        ],
    )
    assert "Stop 1 (aisle A): red chair (unverified, 0.50)" in prompt
    assert "nothing requested was found" in prompt


def test_landmarks_become_report_pages_with_their_photos(tmp_path):
    from vlm_nav.report import landmark_stops

    photo_file = photo(tmp_path / "chair.png", 120)
    stops = landmark_stops(
        {
            "red chair": {"label": "red chair", "x": 8.0, "y": -2.0, "photo": str(photo_file)},
            "blue barrel": {"label": "blue barrel", "x": 1.0, "y": 1.0, "photo": ""},
        }
    )
    out = build_report(
        tmp_path / "landmarks.pdf", "find the red chair", stops, "Found the red chair.", generated="test"
    )
    reader = PdfReader(str(out))
    assert len(reader.pages) == 2 + 2  # title, two landmark pages, summary
    text = "\\n".join(page.extract_text() for page in reader.pages)
    assert "red chair: found at x 8.00, y -2.00" in text
    assert sha256_file(photo_file) in text


def test_an_agent_report_shows_when_each_landmark_was_stored(tmp_path):
    from test_envelope import Robot
    from vlm_nav.agent_loop import AgentLoop
    from vlm_nav.report import landmark_stops

    loop = AgentLoop(Robot(answers=[]), ["red chair"])
    loop.pending["red chair"] = {"label": "red chair", "x": 8.0, "y": -2.0, "photo": ""}
    loop._remember("red chair")
    stops = landmark_stops(loop.landmarks)
    out = build_report(tmp_path / "timed.pdf", "find the red chair", stops, "Found.", generated="test")
    text = "\n".join(page.extract_text() for page in PdfReader(str(out)).pages)
    assert re.search(r"Time: \d\d:\d\d:\d\d UTC", text)
