#!/usr/bin/env python3
"""Plan epic 3: does the web page capture the microphone and get a transcript? (browser side of push-to-talk)

Chromium is started with a fake microphone that plays a WAV file (Piper's voice, from the audio service).
The page is the real one, over HTTPS, logged in with the PIN. "Hold to talk" is pressed for the clip's length plus a
margin; the text that lands in the mission box is compared with the sentence. This exercises getUserMedia,
MediaRecorder, the upload to /api/voice/transcribe and the gateway; it does not test a real microphone, a room or
a phone's browser.

  python3 voice_capture_check.py --host https://HOST:8443 --pin PIN --out FILE.json
"""
import argparse
import glob
import json
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from voice_e2e import duration_s, post, wer  # noqa: E402

# held this long beyond the clip: the fake microphone repeats the file, so a longer hold records it twice
HOLD_MARGIN_S = 0.2
CASES = {"en": "Find the blue barrel and take a photo.", "es": "Encuentra el barril azul y toma una foto."}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--audio-url", default="http://127.0.0.1:8090")
    args = parser.parse_args()
    chrome = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"))[0]
    rows = []
    for language, sentence in CASES.items():
        status, wav, _ = post(args.audio_url + "/speak", json.dumps({"text": sentence, "language": language}).encode(),
                              "application/json")
        assert status == 200
        path = Path(tempfile.mkdtemp()) / f"{language}.wav"
        path.write_bytes(wav)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, args=[
                "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={path}", "--no-sandbox"])
            context = browser.new_context(ignore_https_errors=True, permissions=["microphone"])
            page = context.new_page()
            page.goto(args.host + "/")
            page.fill("#pin", args.pin)
            page.click("#login-form button[type=submit]")
            page.wait_for_selector("#app:not([hidden])", timeout=20000)
            page.select_option("#language", language)
            capable = page.evaluate("!!(window.MediaRecorder && navigator.mediaDevices?.getUserMedia)")
            page.locator("#mic").dispatch_event("pointerdown")
            page.wait_for_timeout(int((duration_s(wav) + HOLD_MARGIN_S) * 1000))
            page.locator("#mic").dispatch_event("pointerup")
            try:
                page.wait_for_function("document.getElementById('text').value.length > 0", timeout=30000)
            except Exception:  # noqa: BLE001 - nothing arrived: reported below
                pass
            text = page.input_value("#text")
            rows.append({"language": language, "sentence": sentence, "recording_supported": capable,
                         "transcript": text, "wer": round(wer(sentence, text), ndigits=3) if text else None,
                         "button_after": page.inner_text("#mic")})
            browser.close()
        print(rows[-1], flush=True)
    Path(args.out).write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
