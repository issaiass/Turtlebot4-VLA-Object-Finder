"""Plan 39-T.7: what the operator sees when something goes wrong."""
import json
import socket

import pytest
from e2e_support import ZONES, SlowExecutor, sign_in
from test_e2e_mission import plan_a_mission, state_is
from vlm_nav.mission_service import MockExecutor


def toast_saying(page, words):
    page.locator("#toasts .toast", has_text=words).first.wait_for()


def hold_the_microphone(page, seconds=1.2):
    page.hover("#mic")
    page.mouse.down()
    page.wait_for_timeout(seconds * 1000)
    page.mouse.up()


def test_an_unreachable_gateway_shows_in_the_status_bar(gateway, new_page):
    server = gateway()
    page = new_page()
    sign_in(page, server.url)
    server.stop()
    server.server.server_close()
    page.wait_for_function("document.getElementById('sb-mode').textContent.includes('not reachable')")


def test_a_mission_that_cannot_reach_a_stop_pauses_and_says_so(gateway, new_page, tmp_path):
    executor = SlowExecutor([name for name, _ in ZONES], scene={}, photo_dir=tmp_path / "photos")
    executor.navigate = lambda stop: False
    page = new_page()
    plan_a_mission(page, gateway(executor=executor).url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    state_is(page, "paused")
    page.wait_for_function("document.getElementById('timeline').textContent.includes('unreachable')")
    assert page.is_visible("#resume") and page.is_visible("#end")


class OffMapPlanner(MockExecutor):
    def plan(self, prompt):
        if prompt.startswith(("List the objects", "Read this robot mission")):
            return super().plan(prompt)
        return json.dumps({"stops": [{"zone": "the moon", "reason": "check the moon"}]})


def test_a_plan_with_a_place_that_is_not_on_the_map_is_rejected(gateway, new_page):
    server = gateway(executor=OffMapPlanner([name for name, _ in ZONES]))
    page = new_page()
    sign_in(page, server.url)
    page.fill("#text", "check the moon")
    page.click("#compose button[type=submit]")
    toast_saying(page, "Create mission:")
    assert page.is_hidden("#route-card")
    assert page.is_disabled("#run")


def test_an_empty_task_is_not_sent(gateway, new_page):
    server = gateway()
    page = new_page()
    sign_in(page, server.url)
    page.click("#compose button[type=submit]")
    toast_saying(page, "Type a mission first")
    assert not server.service.missions


@pytest.fixture
def closed_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_voice_with_the_speech_service_down_says_so(gateway, new_page, closed_port):
    page = new_page()
    sign_in(page, gateway(voice_url=f"http://127.0.0.1:{closed_port}").url)
    hold_the_microphone(page)
    toast_saying(page, "not reachable")
    assert page.input_value("#text") == ""


def test_a_refused_microphone_says_so(gateway, new_page):
    page = new_page()
    page.add_init_script(
        "navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('no', 'NotAllowedError'));")
    sign_in(page, gateway().url)
    hold_the_microphone(page, seconds=0.5)
    toast_saying(page, "Microphone access was refused")
