"""Plan 38-L.1 and 38-L.3: the server-sent event stream of the gateway (GET /api/stream)."""
import json
import threading
import time

import pytest

from vlm_nav import event_stream
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

PIN, REVIEWER_PIN = "482913", "111111"
EVENTS = 2000  # appended while eight streams are open and nobody reads them
THREADS, EACH = 8, 200


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """Short waits, so a test does not sit through the real 1 s tick and 15 s heartbeat."""
    monkeypatch.setattr(event_stream, "WAIT_S", value=0.05)
    monkeypatch.setattr(event_stream, "STATE_EVERY_S", value=0.05)
    monkeypatch.setattr(event_stream, "KEEPALIVE_S", value=0.3)
    monkeypatch.setattr(event_stream, "MAX_STREAMS", value=3)


@pytest.fixture
def gateway(tmp_path):
    executor = MockExecutor(["aisle A"], scene={}, photo_dir=tmp_path / "photos")
    service = MissionService(tmp_path, executor)
    app = create_app(
        service, Settings(tmp_path / "settings.json"), hash_pin(PIN), [("aisle A", (1.0, 0.0, 0.0))],
        report_dir=tmp_path / "reports", enforce_lan=False, background=False, reviewer_pin_hash=hash_pin(REVIEWER_PIN),
    )
    return service, app


def signed_in(app, pin=PIN):
    client = app.test_client()
    assert client.post("/api/login", json={"pin": pin}).status_code == 200
    return client


def open_stream(client, query="", **headers):
    return client.get("/api/stream" + query, headers=headers, buffered=False)


def frames(response, wanted, seconds=5.0):
    """The first `wanted` data frames of an open stream, as (event name, id, data). Heartbeats are skipped."""
    found, text, deadline = [], "", time.monotonic() + seconds
    for chunk in response.response:
        text += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in text:
            block, text = text.split("\n\n", maxsplit=1)
            lines = [line for line in block.splitlines() if ": " in line and not line.startswith(":")]
            fields = dict(line.split(": ", maxsplit=1) for line in lines)
            if "event" in fields:
                found.append((fields["event"], fields.get("id"), json.loads(fields["data"])))
        if len(found) >= wanted or time.monotonic() > deadline:
            break
    return found


def mission_with(service, count):
    mission = service.create("check the dock")
    for number in range(count):
        mission.log.append("note", {"n": number})
    return mission


def span(first, last):
    return list(range(first, last + 1))


def last_seq(mission):
    return mission.log.since(0)[-1].seq  # creating a mission already logs the first event


def of_kind(items, kind):
    return [item for item in items if item[0] == kind]


def test_no_session_no_stream(gateway):
    _, app = gateway
    assert app.test_client().get("/api/stream").status_code == 401


def test_a_reviewer_may_read_the_stream(gateway):
    service, app = gateway
    mission = mission_with(service, count=1)
    response = open_stream(signed_in(app, REVIEWER_PIN), f"?mission={mission.id}")
    assert response.status_code == 200 and response.mimetype == "text/event-stream"
    response.close()


def test_the_events_of_a_mission_come_in_order_with_their_numbers(gateway):
    service, app = gateway
    mission = mission_with(service, count=3)
    response = open_stream(signed_in(app), f"?mission={mission.id}")
    seen = of_kind(frames(response, wanted=5), "mission")
    response.close()
    assert [e[1] for e in seen][:3] == ["1", "2", "3"]
    assert [e[2]["seq"] for e in seen][:3] == [1, 2, 3] and seen[0][2] == mission.log.since(0)[0].to_dict()


def test_a_reconnect_with_the_last_event_number_gets_the_rest_without_gaps_or_repeats(gateway):
    service, app = gateway
    mission = mission_with(service, count=5)
    client = signed_in(app)
    first = open_stream(client, f"?mission={mission.id}")
    got = [e[2]["seq"] for e in of_kind(frames(first, wanted=8), "mission")][:3]
    first.close()
    assert got == [1, 2, 3]
    mission.log.append("note", {"n": 5})  # arrives while the client is away
    last = mission.log.since(0)[-1].seq
    again = open_stream(client, f"?mission={mission.id}", **{"Last-Event-ID": "3"})
    rest = [e[2]["seq"] for e in of_kind(frames(again, wanted=8), "mission")]
    again.close()
    assert rest == span(first=4, last=last) and last > 5


def test_the_last_event_number_of_the_browser_wins_over_the_old_since_of_the_url(gateway):
    service, app = gateway
    mission = mission_with(service, count=4)
    response = open_stream(signed_in(app), f"?mission={mission.id}&since=0", **{"Last-Event-ID": "2"})
    seen = [e[2]["seq"] for e in of_kind(frames(response, wanted=6), "mission")]
    response.close()
    assert seen == span(first=3, last=last_seq(mission)) and len(seen) >= 2


def test_an_event_added_while_the_stream_is_open_arrives(gateway):
    service, app = gateway
    mission = mission_with(service, count=1)
    response = open_stream(signed_in(app), f"?mission={mission.id}&since={last_seq(mission)}")
    threading.Timer(interval=0.2, function=lambda: mission.log.append("late", {})).start()
    seen = of_kind(frames(response, wanted=4), "mission")
    response.close()
    assert [e[2]["type"] for e in seen] == ["late"]


def test_an_unknown_mission_is_refused_as_the_events_route_does(gateway):
    _, app = gateway
    client = signed_in(app)
    assert open_stream(client, "?mission=nope").status_code == client.get("/api/missions/nope/events").status_code


def test_status_and_position_are_sent_first_and_again_only_when_they_change(gateway):
    service, app = gateway
    mission = mission_with(service, count=0)
    response = open_stream(signed_in(app), f"?mission={mission.id}&since={last_seq(mission)}")
    first = frames(response, wanted=2)
    assert {e[0] for e in first} == {"status", "position"}
    assert of_kind(first, "status")[0][2]["role"] == "operator"
    service.active = mission.id  # the status carries the active mission
    later = frames(response, wanted=1)
    response.close()
    assert [e[0] for e in later] == ["status"] and later[0][2]["active_mission"] == mission.id


def test_without_a_mission_the_stream_still_carries_status_and_position(gateway):
    _, app = gateway
    response = open_stream(signed_in(app))
    seen = frames(response, wanted=2)
    response.close()
    assert {e[0] for e in seen} == {"status", "position"}


def test_an_idle_stream_sends_a_ping_the_page_can_see(gateway):
    _, app = gateway
    response = open_stream(signed_in(app))
    seen = frames(response, wanted=3)  # status, position, then nothing changes: a ping
    response.close()
    assert [e[0] for e in seen][:2] == ["status", "position"] and "ping" in [e[0] for e in seen]


def test_there_is_a_limit_on_open_streams_and_a_closed_one_frees_its_place(gateway):
    _, app = gateway
    client = signed_in(app)
    held = [open_stream(client) for _ in range(event_stream.MAX_STREAMS)]
    refused = client.get("/api/stream")
    assert refused.status_code == 429 and refused.get_json()["error"]["code"] == "STREAM_LIMIT"
    held[0].close()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        again = client.get("/api/stream", buffered=False)
        if again.status_code == 200:
            again.close()
            break
        time.sleep(0.05)
    assert again.status_code == 200
    for response in held[1:]:
        response.close()


def test_streams_that_nobody_reads_do_not_slow_the_mission_or_stop(gateway):
    service, app = gateway
    mission = mission_with(service, count=0)
    client = signed_in(app)
    unread = [open_stream(client, f"?mission={mission.id}") for _ in range(event_stream.MAX_STREAMS)]
    started = time.monotonic()
    for number in range(EVENTS):
        mission.log.append("note", {"n": number})
    assert time.monotonic() - started < 1.0
    started = time.monotonic()
    assert signed_in(app).post(f"/api/missions/{mission.id}/stop").status_code in (200, 409)
    assert time.monotonic() - started < 1.0
    for response in unread:
        response.close()


def test_events_appended_by_many_threads_keep_their_order_in_the_log(gateway):
    service, _ = gateway
    mission = service.create("check the dock")

    def add():
        for _ in range(EACH):
            mission.log.append("note", {})

    threads = [threading.Thread(target=add) for _ in range(THREADS)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    numbers = [e.seq for e in mission.log.since(0)]
    assert len(numbers) >= THREADS * EACH and numbers == span(first=1, last=len(numbers))


def test_the_stream_ends_and_gives_its_place_back_when_the_session_ends(gateway):
    _, app = gateway
    client = signed_in(app)
    held = [open_stream(client) for _ in range(event_stream.MAX_STREAMS - 1)]
    response = open_stream(client)
    assert frames(response, wanted=2)
    assert client.post("/api/logout").status_code == 200
    drained = threading.Thread(target=lambda: list(response.response), daemon=True)
    drained.start()
    drained.join(timeout=3)
    assert not drained.is_alive(), "the stream went on after the session ended"
    again = signed_in(app).get("/api/stream", buffered=False)  # its place is free again
    assert again.status_code == 200
    again.close()
    for other in held:
        other.close()
