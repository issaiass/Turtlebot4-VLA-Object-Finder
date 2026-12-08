"""The read-only photo and mission pages of the gateway (plan task 21-D)."""

from pathlib import Path

import pytest

from test_missionsearch import mission
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

PIN = "482913"
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
ZONES = [("aisle A", (1.0, 0.0, 0.0))]


@pytest.fixture
def client(tmp_path):
    mission(tmp_path, "aaa111", "find the red chair", "2026-12-01", findings=[("red chair", "confirmed")])
    mission(tmp_path, "ccc333", "find the blue barrel", "2026-12-05", landmarks=["blue barrel"])
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "ccc333.pdf").write_bytes(b"pdf")
    robot = tmp_path / "robot"
    robot.mkdir()
    (robot / "forklift_0001.png").write_bytes(b"png")
    executor = MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp_path / "mock")
    app = create_app(MissionService(tmp_path, executor), Settings(tmp_path / "settings.json"), hash_pin(PIN), ZONES,
                     report_dir=tmp_path / "reports", web_root=WEB, enforce_lan=True, background=False,
                     robot_photos=robot)
    test = app.test_client()
    test.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    return test


@pytest.fixture
def signed_in(client):
    assert client.post("/api/login", json={"pin": PIN}).status_code == 200
    return client


def test_the_page_is_served_and_the_data_needs_a_login(client):
    moved = client.get("/photos")
    assert moved.status_code == 302 and moved.headers["Location"].endswith("/#photos")
    assert b"Past missions" in client.get("/").data
    for path in ("/api/photos/search?q=chair", "/api/photos/missions", "/api/photos/missions/aaa",
                 "/api/photos/file/store/aaa111_stop1.png", "/api/photos/report/ccc333"):
        assert client.get(path).status_code == 401


def test_text_search_gives_cards_with_urls_and_no_server_paths(signed_in):
    answer = signed_in.get("/api/photos/search?q=red chair").get_json()
    card = answer["results"][0]
    assert (card["verdict"], card["mission_id"]) == ("confirmed", "aaa111")
    assert card["photo_url"] == "/api/photos/file/store/aaa111_stop1.png"
    assert "photo" not in card and "/" not in card["mission_id"]
    assert str(Path(card["photo_url"])).startswith("/api/")
    assert signed_in.get(card["photo_url"]).data == b"aaa111_stop1"


def test_each_card_carries_its_hash_and_whether_the_file_still_matches(signed_in):
    cards = signed_in.get("/api/photos/search?q=red chair").get_json()["results"]
    assert all("sha256" in card and isinstance(card["file_changed"], bool) for card in cards)
    robot = signed_in.get("/api/photos/search?label=forklift").get_json()["results"][0]
    assert robot["mission_id"] is None  # no record holds its hash: the page must not call it verified


def test_the_photos_script_shows_the_hash_and_opens_the_photo_full_size(signed_in):
    script = signed_in.get("/static/photos.js").get_data(as_text=True)
    assert "'SHA-256: ' + card.sha256" in script and "The file matches this hash." in script
    assert "cannot be checked" in script
    assert "Open the photo full size" in script


def test_label_search_and_the_unknown_label_message(signed_in):
    found = signed_in.get("/api/photos/search?label=blue barrel").get_json()
    assert found["results"][0]["report_url"] == "/api/photos/report/ccc333"
    nothing = signed_in.get("/api/photos/search?label=submarine").get_json()
    assert nothing["results"] == [] and nothing["message"] == "no matches for this label"


def test_robot_photo_without_a_record_is_unverified(signed_in):
    card = signed_in.get("/api/photos/search?label=forklift").get_json()["results"][0]
    assert card["verdict"] == "unverified" and card["photo_url"] == "/api/photos/file/robot/forklift_0001.png"


def test_an_empty_search_is_refused(signed_in):
    assert signed_in.get("/api/photos/search").status_code == 400


def test_mission_list_filters_and_opening_one(signed_in):
    listed = signed_in.get("/api/photos/missions?since=2026-12-04").get_json()
    assert [m["id"] for m in listed["missions"]] == ["ccc333"]
    assert listed["missions"][0]["report_url"] == "/api/photos/report/ccc333"
    assert signed_in.get("/api/photos/missions?since=yesterday").status_code == 400
    opened = signed_in.get("/api/photos/missions/aaa").get_json()
    assert opened["mission"]["id"] == "aaa111" and opened["stops"][0]["photos"][0]["photo_url"]
    assert signed_in.get("/api/photos/missions/zzz").status_code == 404


def test_files_are_served_only_from_the_two_photo_folders(signed_in):
    assert signed_in.get("/api/photos/file/robot/forklift_0001.png").data == b"png"
    for path in ("/api/photos/file/robot/..%2Fsettings.json", "/api/photos/file/etc/passwd.png",
                 "/api/photos/file/robot/missing.png", "/api/photos/file/store/notes.txt",
                 "/api/photos/report/..%2Fsettings", "/api/photos/report/zzz"):
        assert signed_in.get(path).status_code == 404
    assert signed_in.get("/api/photos/report/ccc333").data == b"pdf"


def test_the_photo_routes_only_read(signed_in):
    for path in ("/api/photos/search?q=chair", "/api/photos/missions", "/api/photos/file/robot/x.png"):
        assert signed_in.post(path).status_code == 405
        assert signed_in.delete(path).status_code == 405
