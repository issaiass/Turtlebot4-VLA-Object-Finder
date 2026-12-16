"""Plan 39-T.5: manual drive in the page. The robot must stop on release, on leaving the button and on page close."""
import time

import pytest
from e2e_support import AgentRobot, sign_in

HEARTBEAT_GAP_S = 0.6  # the page sends a heartbeat every 0.2 s; a gap this long means it stopped


@pytest.fixture
def taken_over(gateway, new_page):
    """A page signed in to an agent gateway with the manual drive taken over: (page, robot)."""
    robot = AgentRobot()
    server = gateway(agent_executor=robot)
    page = new_page()
    sign_in(page, server.url)
    page.wait_for_selector("#manual-card:not([hidden])")  # the card shows after the first status poll
    page.click("#manual-start")
    page.wait_for_selector("#manual-pad:not([hidden])")
    return page, robot


def last_beat(robot):
    return robot.heartbeats[-1] if robot.heartbeats else None


def silent_for(robot, seconds):
    """True when no heartbeat arrives for a while."""
    count = len(robot.heartbeats)
    time.sleep(seconds)
    return len(robot.heartbeats) == count


def test_holding_a_button_sends_heartbeats_and_release_sends_a_zero_then_silence(taken_over):
    page, robot = taken_over
    start = time.monotonic()
    box = page.locator("#pad-fwd").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(900)
    held = robot.beats_since(start)
    assert len(held) >= 3 and all(beat[1] == 1 and beat[2] == 0 for beat in held)
    page.mouse.up()
    page.wait_for_timeout(200)
    assert last_beat(robot)[1:] == (0, 0)  # one zero on release
    assert silent_for(robot, HEARTBEAT_GAP_S)
    assert "Stopped" in page.inner_text("#manual-status")


def test_a_turn_button_sends_the_turn(taken_over):
    page, robot = taken_over
    box = page.locator("#pad-left").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(500)
    page.mouse.up()
    assert any(beat[1] == 0 and beat[2] == 1 for beat in robot.heartbeats)


def test_arrow_keys_drive_while_held_and_stop_on_release(taken_over):
    page, robot = taken_over
    start = time.monotonic()
    page.keyboard.down("ArrowUp")
    page.wait_for_timeout(800)
    assert len(robot.beats_since(start)) >= 3
    page.keyboard.up("ArrowUp")
    page.wait_for_timeout(200)
    assert last_beat(robot)[1:] == (0, 0)
    assert silent_for(robot, HEARTBEAT_GAP_S)


def test_the_robot_stops_when_the_window_loses_focus(taken_over):
    page, robot = taken_over
    page.keyboard.down("ArrowUp")
    page.wait_for_timeout(500)
    page.evaluate("window.dispatchEvent(new Event('blur'))")
    page.wait_for_timeout(200)
    assert last_beat(robot)[1:] == (0, 0)
    assert silent_for(robot, HEARTBEAT_GAP_S)


def test_the_robot_stops_when_the_page_is_closed_while_a_button_is_held(taken_over):
    page, robot = taken_over
    box = page.locator("#pad-fwd").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(500)
    page.close(run_before_unload=True)
    time.sleep(0.3)
    assert last_beat(robot)[1:] == (0, 0)  # the page said stop as it closed
    assert silent_for(robot, HEARTBEAT_GAP_S + 0.4)


def test_giving_control_back_ends_the_takeover(taken_over):
    page, robot = taken_over
    assert robot.manual.active
    page.click("#manual-end")
    page.wait_for_selector("#manual-start:not([hidden])")
    assert not robot.manual.active


def test_dragging_off_the_button_and_letting_go_elsewhere_stops_the_robot(taken_over):
    """The page captures the pointer, so the drive goes on while the finger is down and stops when it lifts."""
    page, robot = taken_over
    box = page.locator("#pad-fwd").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(x=5, y=5)  # well away from the button
    moved = time.monotonic()
    page.wait_for_timeout(500)
    assert any(beat[1] == 1 for beat in robot.beats_since(moved))  # still driving: leaving alone does not stop it
    page.mouse.up()
    page.wait_for_timeout(200)
    assert last_beat(robot)[1:] == (0, 0)
    assert silent_for(robot, HEARTBEAT_GAP_S)
