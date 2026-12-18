"""Plan 38-L.2 and 38-L.3: the page follows a mission over the server-sent stream, and polls when it cannot."""
import json

from e2e_support import sign_in
from test_e2e_mission import plan_a_mission, state_is


def server_events(server):
    """How many timeline lines the page should show: the events of the mission, except the idle marker."""
    mission = next(iter(server.service.missions.values()))
    return len([e for e in mission.log.since(0) if e.type != "agent.idle"])


def timeline_reaches(page, server, timeout=20000):
    page.wait_for_function(
        "n => document.querySelectorAll('#timeline li').length === n", arg=server_events(server), timeout=timeout)
    assert page.locator("#timeline li").count() == server_events(server)  # every event once, none twice


def block_polling(page):
    page.route("**/api/missions/*/events*", lambda route: route.abort())


def test_events_reach_the_page_over_the_stream_with_no_polling_at_all(gateway, new_page):
    server, page = gateway(), new_page()
    block_polling(page)
    plan_a_mission(page, server.url)
    timeline_reaches(page, server)
    page.click("#approve")
    state_is(page, "running")
    timeline_reaches(page, server)


def test_while_the_stream_is_open_the_page_does_not_poll_for_events(gateway, new_page):
    server, page = gateway(), new_page()
    plan_a_mission(page, server.url)
    timeline_reaches(page, server)
    page.wait_for_timeout(1500)  # the stream is open, and the timer that polled has stopped
    polls = []
    page.on("request", lambda request: polls.append(request.url) if "/events" in request.url else None)
    page.wait_for_timeout(3500)
    assert polls == []


def test_a_blocked_stream_falls_back_to_polling(gateway, new_page):
    server, page = gateway(), new_page()
    page.route("**/api/stream*", lambda route: route.abort())
    plan_a_mission(page, server.url)
    timeline_reaches(page, server)
    page.click("#approve")
    state_is(page, "running")
    timeline_reaches(page, server)


def test_a_refused_stream_falls_back_to_polling(gateway, new_page):
    server, page = gateway(), new_page()
    refusal = {"error": {"code": "STREAM_LIMIT", "message": "Too many live streams are open."}}
    page.route("**/api/stream*", lambda route: route.fulfill(
        status=429, content_type="application/json", body=json.dumps(refusal)))
    plan_a_mission(page, server.url)
    timeline_reaches(page, server)


def test_a_stream_that_drops_comes_back_without_a_gap_or_a_repeat(gateway, new_page):
    server, page = gateway(), new_page()
    block_polling(page)  # only the stream can fill the timeline
    attempts = []

    def first_one_fails(route):
        attempts.append(route.request.url)
        route.abort() if len(attempts) == 1 else route.continue_()

    page.route("**/api/stream*", first_one_fails)
    plan_a_mission(page, server.url)
    timeline_reaches(page, server, timeout=30000)
    assert len(attempts) >= 2


def test_a_reviewer_follows_a_mission_over_the_stream(gateway, new_page):
    from e2e_support import REVIEWER_PIN

    server, operator, reviewer = gateway(), new_page(), new_page()
    plan_a_mission(operator, server.url)
    operator.click("#approve")  # the gateway names a mission as the active one only from the approval on
    state_is(operator, "running")
    block_polling(reviewer)
    sign_in(reviewer, server.url, pin=REVIEWER_PIN)
    reviewer.wait_for_function("document.querySelectorAll('#timeline li').length > 0", timeout=20000)
    timeline_reaches(reviewer, server)


def test_a_gateway_that_goes_quiet_without_closing_the_connection_is_noticed(gateway, new_page, monkeypatch):
    """Polling is off while the stream is open, so a stream that says nothing must not be believed for ever."""
    from vlm_nav import event_stream

    monkeypatch.setattr(event_stream, "KEEPALIVE_S", value=3600)  # no pings
    monkeypatch.setattr(event_stream, "STATE_EVERY_S", value=3600)  # and no status after the first
    server, page = gateway(), new_page()
    page.add_init_script("window.STREAM_SILENCE_MS = 1500")
    polls = []
    page.on("request", lambda request: polls.append(request.url) if request.url.endswith("/api/status") else None)
    sign_in(page, server.url)
    page.wait_for_timeout(800)  # the first status and position of the stream have come
    before = len(polls)
    deadline = 15000
    while len(polls) == before and deadline > 0:
        page.wait_for_timeout(250)
        deadline -= 250
    assert len(polls) > before, "the page went on trusting a silent stream"
