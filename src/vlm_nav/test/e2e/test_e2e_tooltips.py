"""The explanations of the buttons are tooltips: on rollover, on keyboard focus, and on a long press on a phone."""
import pytest
from e2e_support import ZONES, AgentRobot, SlowExecutor, sign_in
from test_e2e_mission import plan_a_mission, state_is


@pytest.fixture
def manual_page(gateway, new_page):
    """A signed-in page that shows the Drive by hand card."""
    page = new_page(width=1000)
    sign_in(page, gateway(agent_executor=AgentRobot()).url)
    page.wait_for_selector("#manual-card:not([hidden])")
    return page


def long_press(page, selector):
    """A finger held on a control for longer than the long-press time, then lifted (which makes a click)."""
    touch = {"pointerType": "touch", "bubbles": True}
    page.dispatch_event(selector, "pointerdown", touch)
    page.wait_for_timeout(750)
    page.dispatch_event(selector, "pointerup", touch)
    page.dispatch_event(selector, "click")


def test_every_button_on_the_page_has_an_explanation(gateway, new_page):
    page = new_page()
    page.goto(gateway().url)
    bare = page.eval_on_selector_all("button:not([data-tip])", "buttons => buttons.map(b => b.id || b.outerHTML)")
    assert bare == []


def test_the_long_text_is_off_the_page_until_the_pointer_is_on_take_over(manual_page):
    page = manual_page
    assert "does not plan around people" not in page.inner_text("body")
    page.hover("#manual-start")
    page.locator("#tooltip", has_text="does not plan around people").wait_for()
    page.mouse.move(x=2, y=2)
    page.locator("#tooltip").wait_for(state="hidden")


def test_keyboard_focus_shows_the_explanation_too(gateway, new_page):
    page = new_page()
    page.goto(gateway().url)
    page.focus("#pin")
    page.keyboard.press("Tab")
    page.locator("#tooltip", has_text="Sign in").wait_for()


def test_a_long_press_explains_and_does_not_press_the_button(manual_page):
    page = manual_page
    long_press(page, "#manual-start")
    page.locator("#tooltip", has_text="Taking over pauses the mission").wait_for()
    page.wait_for_timeout(500)
    assert page.is_hidden("#manual-pad")  # the takeover did not happen
    page.click("#manual-start")  # an ordinary press still works
    page.wait_for_selector("#manual-pad:not([hidden])")


def test_a_long_press_on_stop_still_stops(gateway, new_page, tmp_path):
    executor = SlowExecutor([name for name, _ in ZONES], scene={}, photo_dir=tmp_path / "photos")
    page = new_page()
    plan_a_mission(page, gateway(executor=executor).url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    assert executor.driving.wait(10)
    long_press(page, "#stop")
    state_is(page, "paused")
    assert executor.cancelled


def test_the_info_mark_explains_a_section_that_has_no_button(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url)
    page.click("#rejections-title .info")
    page.locator("#tooltip", has_text="Inputs the system refused").wait_for()
