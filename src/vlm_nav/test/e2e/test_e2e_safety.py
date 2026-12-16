"""Plan 39-T.4: STOP by button and Escape, resume, per-action approve and deny, and a correction in mid-run."""
import pytest
from e2e_support import ZONES, AgentRobot, SlowExecutor, sign_in
from test_e2e_mission import plan_a_mission, state_is


@pytest.fixture
def driving(gateway, new_page, tmp_path):
    """A page with a mission running on a slow robot: (page, executor)."""
    executor = SlowExecutor([name for name, _ in ZONES], scene={}, photo_dir=tmp_path / "photos")
    page = new_page()
    plan_a_mission(page, gateway(executor=executor).url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    assert executor.driving.wait(10)
    return page, executor


def test_the_stop_button_pauses_a_driving_mission_and_the_robot_is_told(driving):
    page, executor = driving
    page.click("#stop")
    state_is(page, "paused")
    assert executor.cancelled
    assert page.is_visible("#resume")
    assert page.is_disabled("#run")


def test_escape_is_stop_from_anywhere_on_the_page(driving):
    page, executor = driving
    page.click("#stop", trial=True)  # the page is ready; now press the key with nothing focused
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("Escape")
    state_is(page, "paused")
    assert executor.cancelled


def test_escape_also_works_with_another_tab_open(driving):
    page, executor = driving
    page.click("#tab-link-reports")
    page.keyboard.press("Escape")
    state_is(page, "paused")
    assert executor.cancelled


def test_resume_after_stop_then_run_carries_the_mission_on_to_done(driving):
    """Resume puts the mission back to running; the operator then presses Run, as the page asks.

    The test waits until the page shows that the run has let go (the timeline says it waits for the operator). A
    Resume pressed before that is undone by the run that is still unwinding (the mission pauses again); that race is
    noted in docs/plan.md, 39-T.4.
    """
    page, executor = driving
    page.click("#stop")
    state_is(page, "paused")
    page.wait_for_function(
        "document.getElementById('timeline').textContent.includes('waits for the operator')")
    executor.drive_s = 0.05  # the robot is quick from now on
    page.click("#resume")
    state_is(page, "running")
    page.wait_for_function("!document.getElementById('run').disabled")
    page.click("#run")
    state_is(page, "done")
    assert page.is_hidden("#resume")


@pytest.fixture
def asking(gateway, new_page):
    """An agent mission that is running and waits for the operator to approve its first action: (page, robot)."""
    robot = AgentRobot()
    page = new_page()
    sign_in(page, gateway(agent_executor=robot).url)
    page.wait_for_selector("#approve-actions-row:not([hidden])")
    page.check("#approve-actions")
    page.fill("#text", "find the red chair")
    page.click("#compose button[type=submit]")
    page.wait_for_selector("#route-card:not([hidden])")
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    page.wait_for_selector("#action-card:not([hidden])")
    return page, robot


def test_nothing_is_done_until_the_first_action_is_approved(asking):
    page, robot = asking
    page.wait_for_timeout(1500)
    assert robot.trail == [] and robot.pose == (0.0, 0.0)
    assert page.is_visible("#action-card")
    state_is(page, "running")


def test_approving_one_action_leads_to_a_new_question(asking):
    page, _ = asking
    first = page.get_attribute("#action-card", "data-request")
    page.click("#action-approve")
    page.wait_for_function(
        "first => { const c = document.getElementById('action-card');"
        " return !c.hidden && c.dataset.request && c.dataset.request !== first; }", arg=first)


def test_denying_an_action_pauses_the_mission_without_running_it(asking):
    page, robot = asking
    page.click("#action-deny")
    state_is(page, "paused")
    assert robot.trail == [] and robot.pose == (0.0, 0.0)


def test_approve_all_lets_the_mission_finish(asking):
    page, _ = asking
    page.click("#action-all")
    state_is(page, "done", timeout=40000)


def test_the_stop_on_the_approval_card_stops_the_mission(asking):
    page, robot = asking
    page.click("#action-stop")
    state_is(page, "paused")
    assert robot.trail == []


def propose(page, words):
    page.wait_for_selector("#correction-card:not([hidden])")
    page.fill("#correction-text", words)
    page.click("#correction-send")


def test_an_approved_correction_changes_the_rest_of_the_route(driving):
    page, executor = driving
    propose(page, "skip stop 2")
    page.wait_for_selector("#correction-proposal:not([hidden])")
    assert executor.driven == [1]  # a proposal alone changes nothing
    page.click("#correction-approve")
    page.wait_for_function("document.getElementById('timeline').textContent.includes('You approved the change')")
    executor.drive_s = 0.05  # let the robot reach stop 1
    state_is(page, "done")
    assert executor.driven == [1]


def test_a_denied_correction_leaves_the_route_as_it_was(driving):
    page, executor = driving
    propose(page, "skip stop 2")
    page.wait_for_selector("#correction-proposal:not([hidden])")
    page.click("#correction-deny")
    page.wait_for_selector("#correction-proposal", state="hidden")
    executor.drive_s = 0.05
    state_is(page, "done")
    assert executor.driven == [1, 2]


def test_words_that_are_not_a_correction_propose_nothing(driving):
    page, _ = driving
    propose(page, "sing a song")
    page.locator("#toasts .toast").first.wait_for()
    assert page.is_hidden("#correction-proposal")
