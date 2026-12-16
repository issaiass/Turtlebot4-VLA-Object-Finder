"""Read aloud: off by default; when on, the important moments of a mission are spoken, in the selected language."""
import io
import json
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from e2e_support import AgentRobot, sign_in
from test_e2e_mission import plan_a_mission, state_is


def short_wav(seconds=0.02):
    out = io.BytesIO()
    with wave.open(out, mode="wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(bytes(int(8000 * seconds) * 2))
    return out.getvalue()


class Voice(BaseHTTPRequestHandler):
    """A stand-in for the speech service: it keeps every sentence it is asked to say, with the language."""

    said = []
    failures = 0  # this many of the next requests are refused
    seconds = 0.02  # how long each spoken sentence lasts

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if Voice.failures:
            Voice.failures -= 1
            self.send_error(code=500)
            return
        self.said.append(asked)
        body = short_wav(Voice.seconds)
        self.send_response(code=200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def voice_url():
    Voice.said = []
    Voice.failures = 0
    Voice.seconds = 0.02
    server = ThreadingHTTPServer(server_address=("127.0.0.1", 0), RequestHandlerClass=Voice)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def heard(page, words, seconds=15):
    """Wait until a sentence containing `words` was spoken."""
    end = time.monotonic() + seconds
    while not any(words in line["text"] for line in Voice.said):
        assert time.monotonic() < end, f"not said: {words!r}; said {[line['text'] for line in Voice.said]}"
        page.wait_for_timeout(100)


def test_it_starts_off_and_says_nothing_during_a_mission(gateway, new_page, voice_url):
    page = new_page()
    plan_a_mission(page, gateway(voice_url=voice_url).url)
    assert page.inner_text("#speak").endswith("Read aloud: Off")
    assert page.get_attribute("#speak", "aria-pressed") == "false"
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    state_is(page, "done")
    page.wait_for_timeout(800)
    assert Voice.said == []


def test_when_on_a_mission_is_told_from_the_plan_to_the_end(gateway, new_page, voice_url):
    page = new_page()
    sign_in(page, gateway(voice_url=voice_url).url)
    page.click("#speak")
    assert page.inner_text("#speak").endswith("Read aloud: On")
    heard(page, "Read aloud is on")
    page.fill("#text", "check aisle A and the dock")
    page.click("#compose button[type=submit]")
    heard(page, "The route is ready")
    page.click("#approve")
    heard(page, "Plan approved")
    state_is(page, "running")
    page.click("#run")
    heard(page, "Mission finished")
    assert not any("Calling" in line["text"] or "State:" in line["text"] for line in Voice.said)


def test_an_object_the_agent_stores_is_announced(gateway, new_page, voice_url):
    page = new_page()
    sign_in(page, gateway(voice_url=voice_url, agent_executor=AgentRobot()).url)
    page.click("#speak")
    heard(page, "Read aloud is on")
    page.fill("#text", "find the red chair")
    page.click("#compose button[type=submit]")
    heard(page, "The goal is ready")
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    heard(page, "I found: red chair", seconds=40)


def test_with_espanol_selected_it_speaks_spanish(gateway, new_page, voice_url):
    page = new_page()
    sign_in(page, gateway(voice_url=voice_url).url)
    page.select_option("#language", "es")
    page.click("#speak")
    heard(page, "La lectura en voz alta está activada")
    assert Voice.said[0]["language"] == "es"


def test_switching_it_off_silences_the_rest_of_the_mission(gateway, new_page, voice_url):
    page = new_page()
    sign_in(page, gateway(voice_url=voice_url).url)
    page.click("#speak")
    heard(page, "Read aloud is on")
    page.click("#speak")
    assert page.inner_text("#speak").endswith("Read aloud: Off")
    before = len(Voice.said)
    page.fill("#text", "check the dock")
    page.click("#compose button[type=submit]")
    page.wait_for_selector("#route-card:not([hidden])")
    page.wait_for_timeout(2000)
    assert len(Voice.said) == before


def test_without_a_speech_service_it_says_so_and_goes_back_to_off(gateway, new_page):
    page = new_page()
    sign_in(page, gateway().url)
    page.click("#speak")
    page.locator("#toasts .toast", has_text="Read aloud is off: Voice output is not connected").wait_for()
    assert page.get_attribute("#speak", "aria-pressed") == "false"


def arrivals(page, first, last):
    """Mission events "arrived at stop N" for N from first to last, all in the same instant."""
    page.evaluate("""([first, last]) => {
        for (let n = first; n <= last; n++) document.dispatchEvent(new CustomEvent('missionevent', {
            detail: {type: 'tool.result', payload: {tool: 'navigate_to', ok: true, stop_id: n}}}));
    }""", [first, last])


def switched_on(page, url):
    sign_in(page, url)
    page.click("#speak")
    heard(page, "Read aloud is on")
    page.wait_for_timeout(500)


def test_messages_that_arrive_faster_than_the_voice_are_all_said_in_order(gateway, new_page, voice_url):
    page = new_page()
    switched_on(page, gateway(voice_url=voice_url).url)
    Voice.seconds = 0.3
    arrivals(page, first=1, last=15)
    heard(page, "stop 15.", seconds=40)
    spoken = [line["text"] for line in Voice.said if "Arrived at stop" in line["text"]]
    assert spoken == [f"Arrived at stop {n + 1}." for n in range(15)]


def test_one_failed_speech_request_loses_no_message(gateway, new_page, voice_url):
    page = new_page()
    switched_on(page, gateway(voice_url=voice_url).url)
    Voice.failures = 1
    arrivals(page, first=1, last=3)
    heard(page, "stop 3.")
    spoken = [line["text"] for line in Voice.said if "Arrived at stop" in line["text"]]
    assert spoken == [f"Arrived at stop {n + 1}." for n in range(3)]
    assert page.get_attribute("#speak", "aria-pressed") == "true"


def test_audio_paused_from_outside_does_not_block_the_messages_behind_it(gateway, new_page, voice_url):
    page = new_page()
    switched_on(page, gateway(voice_url=voice_url).url)
    Voice.seconds = 30
    arrivals(page, first=1, last=1)
    page.wait_for_function(
        "() => { const a = document.getElementById('speech-audio'); return !a.paused && a.duration > 20; }")
    Voice.seconds = 0.02
    arrivals(page, first=2, last=2)
    page.evaluate("() => document.getElementById('speech-audio').pause()")  # a phone call, a headset button
    heard(page, "stop 2.", seconds=8)
