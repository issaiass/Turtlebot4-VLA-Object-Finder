"""Plan 39-T.6: a reviewer sees the data and cannot change anything from the page."""
import pytest
from e2e_support import REVIEWER_PIN, AgentRobot, sign_in
from test_e2e_mission import plan_a_mission, state_is


@pytest.fixture
def planned(gateway, new_page):
    """An operator approved a mission and has not run it yet; a reviewer opens the page: (server, reviewer page).

    Approved, because the gateway names a mission as the active one only from the approval on.
    """
    server = gateway()
    operator = new_page()
    plan_a_mission(operator, server.url)
    operator.click("#approve")
    state_is(operator, "running")
    page = new_page()
    sign_in(page, server.url, pin=REVIEWER_PIN)
    return server, page


def test_a_reviewer_sees_the_mission_and_its_stops(planned):
    _, page = planned
    state_is(page, "running")
    page.wait_for_function("document.querySelectorAll('#stops li').length === 2")
    assert "reviewer" in page.inner_text("#sb-role")


@pytest.mark.parametrize("button, path", [("#run", "/run"), ("#stop", "/stop")])
def test_a_reviewers_click_on_a_mission_control_is_refused(planned, button, path):
    server, page = planned
    state_is(page, "running")
    mission_id = server.service.active or next(iter(server.service.missions))
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith(path)) as answer:
        page.click(button)
    assert answer.value.status == 403
    assert server.service.get(mission_id).state.value == "running"


def test_a_reviewer_cannot_create_a_mission(gateway, new_page):
    server = gateway()
    page = new_page()
    sign_in(page, server.url, pin=REVIEWER_PIN)
    page.fill("#text", "check the dock")
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/missions")) as answer:
        page.click("#compose button[type=submit]")
    assert answer.value.status == 403
    assert not server.service.missions


def test_a_reviewer_cannot_save_settings(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url, pin=REVIEWER_PIN)
    page.click("#tab-link-reports")
    page.fill("#report-recipient", "someone@example.com")
    page.fill("#sender-address", "robot@example.com")
    with page.expect_response(lambda r: r.request.method != "GET" and "/api/settings" in r.url) as answer:
        page.click("#settings button[type=submit]")
    assert answer.value.status == 403


def test_a_reviewer_gets_no_manual_drive(gateway, new_page):
    page = new_page()
    sign_in(page, gateway(agent_executor=AgentRobot()).url, pin=REVIEWER_PIN)
    page.wait_for_timeout(6000)  # past the card's first poll as a signed-in page
    assert page.is_hidden("#manual-card")


@pytest.mark.xfail(strict=True, reason="page gap (39-T.6): a reviewer is shown Create, the microphone and Run")
def test_a_reviewer_is_shown_no_control_that_changes_anything(planned):
    _, page = planned
    state_is(page, "running")
    for control in ("#compose button[type=submit]", "#mic", "#run"):
        assert page.is_hidden(control) or page.is_disabled(control)
