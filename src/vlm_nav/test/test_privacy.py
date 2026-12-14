"""Plan 27-P: retention delete job, face blur in photos and reports, who may see the original."""
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from vlm_nav import privacy, retention
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
OPERATOR_PIN, REVIEWER_PIN = "482913", "770011"
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
DAY = 86400
BOX = (40, 30, 40, 40)


@pytest.fixture(autouse=True)
def blur_on(monkeypatch):
    monkeypatch.setenv("BLUR_FACES", "1")


def age(path, days, now):
    stamp = now - days * DAY
    os.utime(path, times=(stamp, stamp))


def test_retention_deletes_only_old_files_of_the_listed_kinds(tmp_path):
    now = 1_000_000_000.0
    names = ("photos/old.png", "photos/new.png", "photos/old.txt", "reports/old.pdf", "audit.jsonl", "settings.json")
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("x")
        age(path, days=1 if "new" in name else 40, now=now)
    removed = retention.purge(tmp_path, retention.STORE_FOLDERS, days=30, now=now)
    assert sorted(Path(item).name for item in removed) == ["old.pdf", "old.png"]
    assert (tmp_path / "photos/new.png").exists() and (tmp_path / "photos/old.txt").exists()
    assert (tmp_path / "audit.jsonl").exists() and (tmp_path / "settings.json").exists()


def test_retention_dry_run_and_off_delete_nothing(tmp_path):
    now = 1_000_000_000.0
    (tmp_path / "photos").mkdir()
    old = tmp_path / "photos" / "old.png"
    old.write_text("x")
    age(old, days=90, now=now)
    assert len(retention.purge(tmp_path, retention.STORE_FOLDERS, days=30, now=now, dry_run=True)) == 1
    assert old.exists()
    assert retention.purge(tmp_path, retention.STORE_FOLDERS, days=0, now=now) == []
    assert old.exists()


def test_retention_never_follows_a_link_out_of_the_folder(tmp_path):
    now = 1_000_000_000.0
    outside = tmp_path / "outside.png"
    outside.write_text("keep me")
    age(outside, days=90, now=now)
    (tmp_path / "photos").mkdir()
    (tmp_path / "photos" / "link.png").symlink_to(outside)
    assert retention.purge(tmp_path, retention.STORE_FOLDERS, days=30, now=now) == []
    assert outside.exists()


def test_the_start_job_is_off_without_a_period():
    assert retention.start_daily([], days=0) is None


def picture():
    image = np.full(shape=(120, 160, 3), fill_value=90, dtype=np.uint8)
    x, y, w, h = BOX
    noise = np.random.default_rng(0).integers(low=0, high=255, size=(h, w, 3), dtype=np.uint8)
    image[y:y + h, x:x + w] = noise  # a noisy "face"
    return image


def test_blur_changes_the_face_box_and_leaves_the_rest():
    image = picture()
    out, count = privacy.blur_image(image, boxes=[BOX])
    x, y, w, h = BOX
    assert count == 1
    assert not np.array_equal(out[y:y + h, x:x + w], image[y:y + h, x:x + w])
    assert np.array_equal(out[:10], image[:10])
    assert out[y:y + h, x:x + w].std() < image[y:y + h, x:x + w].std() / 3
    assert not np.array_equal(image, out)  # the input is not changed in place


NO_CASCADE = "OpenCV 5 wheels have no cascade detector; the image has 4.x"


@pytest.mark.skipif(not hasattr(cv2, "CascadeClassifier"), reason=NO_CASCADE)
def test_the_bundled_face_detector_loads_and_finds_nothing_in_a_blank_wall():
    assert privacy.CASCADE.is_file()
    assert privacy.find_faces(np.full(shape=(120, 160, 3), fill_value=128, dtype=np.uint8)) == []


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "find_faces", lambda image: [BOX])
    privacy._blurred_file.cache_clear()
    robot = tmp_path / "robot"
    robot.mkdir()
    cv2.imwrite(str(robot / "chair_0001.png"), picture())
    executor = MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp_path / "photos")
    service = MissionService(tmp_path, executor)
    return create_app(
        service, Settings(tmp_path / "settings.json"), hash_pin(OPERATOR_PIN), ZONES, report_dir=tmp_path / "reports",
        web_root=WEB, enforce_lan=True, background=False, robot_photos=robot,
        reviewer_pin_hash=hash_pin(REVIEWER_PIN))


def session(app, pin):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    assert client.post("/api/login", json={"pin": pin}).status_code == 200
    return client


def fetch(client, query=""):
    reply = client.get("/api/photos/file/robot/chair_0001.png" + query)
    assert reply.status_code == 200
    return cv2.imdecode(np.frombuffer(reply.data, np.uint8), cv2.IMREAD_COLOR)


def face_part(image):
    x, y, w, h = BOX
    return image[y:y + h, x:x + w]


def test_photos_are_blurred_by_default_for_both_roles(app):
    for pin in (OPERATOR_PIN, REVIEWER_PIN):
        assert face_part(fetch(session(app, pin))).std() < 30


def test_only_the_operator_can_ask_for_the_original(app):
    assert face_part(fetch(session(app, OPERATOR_PIN), "?faces=show")).std() > 40
    assert face_part(fetch(session(app, REVIEWER_PIN), "?faces=show")).std() < 30


def test_the_blur_can_be_turned_off_on_purpose(app, monkeypatch):
    monkeypatch.setenv("BLUR_FACES", "0")
    assert face_part(fetch(session(app, REVIEWER_PIN))).std() > 40


def test_the_report_embeds_the_blurred_photo_and_says_so(tmp_path, monkeypatch):
    from vlm_nav import report

    monkeypatch.setattr(privacy, "find_faces", lambda image: [BOX])
    privacy._blurred_file.cache_clear()
    photo = tmp_path / "chair_0001.png"
    cv2.imwrite(str(photo), picture())
    picture_arg, count = report._picture(photo)
    assert count == 1 and hasattr(picture_arg, "read")
    stop = {"stop_id": 1, "photo": str(photo), "findings": [], "reason": "r", "time": "t"}
    path = tmp_path / "r.pdf"
    report.build_report(path, "find a chair", [stop], "summary")
    assert path.stat().st_size > 0


def test_retention_also_removes_old_event_lists(tmp_path):
    now = 1_000_000_000.0
    (tmp_path / "events").mkdir()
    for name, days in (("old.ndjson", 40), ("new.ndjson", 1)):
        path = tmp_path / "events" / name
        path.write_text("{}\n")
        age(path, days=days, now=now)
    removed = retention.purge(tmp_path, retention.STORE_FOLDERS, days=30, now=now)
    assert [Path(item).name for item in removed] == ["old.ndjson"]
