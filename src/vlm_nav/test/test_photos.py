

def test_a_photo_record_says_whether_the_identity_answer_named_the_object(tmp_path):
    import json

    import numpy as np

    from vlm_nav.photos import describe_photo, write_photo_record

    frame = np.zeros((40, 60, 3), np.uint8)
    for name, named in (("a", False), ("b", True), ("c", None)):
        path = tmp_path / f"{name}.png"
        write_photo_record(path, frame, (5, 5, 30, 30), "red toolbox", "red rectangular object", [0.0, 0.0],
                           identity_named=named)
        assert json.loads(path.with_suffix(".json").read_text())["identity_named"] is named
        assert describe_photo(path)["identity_named"] is named


def test_the_report_and_the_photo_cards_say_when_the_identity_was_not_named(tmp_path):
    import numpy as np

    from vlm_nav.photos import write_photo_record
    from vlm_nav.photosearch import result
    from vlm_nav.report import landmark_stops

    frame = np.zeros((40, 60, 3), np.uint8)
    paths = {}
    for name, named in (("plain", False), ("named", True), ("old", None)):
        paths[name] = tmp_path / f"{name}.png"
        write_photo_record(paths[name], frame, (5, 5, 30, 30), "red toolbox", "red box", [0.0, 0.0],
                           identity_named=named)
    paths["old"].with_suffix(".json").unlink()
    landmarks = {name: {"label": "red toolbox", "x": 1.0, "y": 2.0, "photo": str(path)} for name, path in paths.items()}
    reasons = {stop["reason"].split(":")[0]: stop["reason"] for stop in landmark_stops(landmarks)}
    assert "identity not named" in reasons["plain"]
    assert "identity not named" not in reasons["named"] and "identity not named" not in reasons["old"]
    item = {"photo": str(paths["plain"]), "image": str(paths["plain"]), "sha256": None, "taken_at": None, "pose": None,
            "labels": ["red toolbox"], "verdicts": [], "mission_id": None, "mission_text": None, "report": None,
            "caption": "", "identity_named": False}
    assert result(item)["identity_named"] is False
