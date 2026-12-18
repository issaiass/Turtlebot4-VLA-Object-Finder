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


def post(page, path, body=None):
    """The status code of a request the page itself would send, made without its buttons (some are hidden)."""
    return page.evaluate(
        """async ([path, body]) => (await fetch(path, {method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})})).status""",
        [path, body])


def test_a_reviewers_stop_button_is_there_and_is_refused(planned):
    """STOP stays on the page: it is the one control nobody should have to look for. The gateway refuses it."""
    server, page = planned
    state_is(page, "running")
    mission_id = server.service.active or next(iter(server.service.missions))
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/stop")) as answer:
        page.click("#stop")
    assert answer.value.status == 403
    assert server.service.get(mission_id).state.value == "running"


def test_a_reviewers_run_is_refused_by_the_gateway(planned):
    server, page = planned
    state_is(page, "running")
    mission_id = server.service.active or next(iter(server.service.missions))
    assert post(page, f"/api/missions/{mission_id}/run") == 403
    assert server.service.get(mission_id).state.value == "running"


def test_a_reviewer_cannot_create_a_mission(gateway, new_page):
    server = gateway()
    page = new_page()
    sign_in(page, server.url, pin=REVIEWER_PIN)
    assert post(page, "/api/missions", {"text": "check the dock", "language": "en"}) == 403
    assert not server.service.missions


def test_a_reviewer_cannot_save_settings(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url, pin=REVIEWER_PIN)
    status = page.evaluate(
        """async () => (await fetch('/api/settings', {method: 'PUT', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({recipient: 'someone@example.com', sender: 'robot@example.com'})})).status""")
    assert status == 403


def test_a_reviewer_gets_no_manual_drive(gateway, new_page):
    page = new_page()
    sign_in(page, gateway(agent_executor=AgentRobot()).url, pin=REVIEWER_PIN)
    page.wait_for_timeout(6000)  # past the card's first poll as a signed-in page
    assert page.is_hidden("#manual-card")


# Every control that sends a request only an operator may make. STOP stays: see the test above.
CHANGING_CONTROLS = [
    "#compose button[type=submit]", "#mic", "#approve", "#deny", "#run", "#resume", "#end", "#handoff-approve",
    "#handoff-deny", "#action-approve", "#action-deny", "#action-all", "#correction-send", "#correction-approve",
    "#correction-deny", "#report", "#send-button", "#nav-send", "#position-confirm", "#settings button[type=submit]",
]


def test_a_reviewer_is_shown_no_control_that_changes_anything(planned):
    _, page = planned
    state_is(page, "running")
    page.wait_for_function("document.body.dataset.role === 'reviewer'")
    shown = [c for c in CHANGING_CONTROLS if not page.is_hidden(c) and not page.is_disabled(c)]
    assert shown == []


def test_an_operator_still_has_every_one_of_them_in_the_page(planned, new_page):
    """Hiding is for the reviewer only: each control is in the page for an operator, shown by its own rules."""
    server, _ = planned
    page = new_page()
    sign_in(page, server.url)
    state_is(page, "running")
    assert page.evaluate("document.body.dataset.role") == "operator"
    for control in ("#compose button[type=submit]", "#mic", "#run"):
        assert page.is_visible(control)
    assert all(page.query_selector(c) is not None for c in CHANGING_CONTROLS)
