#!/usr/bin/env python3
"""Record a mission as an animated GIF for the README: the Nav2 view, the robot camera, and the mission state.

The mission runs through the HTTPS gateway, as in benchmark_live.py. The pictures come from the navigator page
on port 8000, which shows no PIN, address, or email setting. The gateway page is never captured.

Needs the stack up (simulation profile), the dev requirements (playwright, Pillow), and the gateway PIN in
BENCH_PIN or in a file given with --pin-file. Robot motion: run the recording only after the operator confirms.

  record_demo.py --check                       one still picture; no login and no motion
  record_demo.py --pin-file ~/.vlm_demo_pin    drive home, run the mission, write the GIF
  record_demo.py --render-only                 rebuild the GIF from the frames of the last recording
"""

import argparse
import json
import os
import sys
import textwrap
import time
from pathlib import Path

import yaml

from benchmark_live import FINISHED, ROOT, SCENARIOS, Gateway, read_token

DASHBOARD_URL = "http://127.0.0.1:8000"
MAP_SELECTOR = ".panel.map .mapwrap"
CAMERA_SELECTOR = ".panel.cam > .camera"
WIDTH = 960
MAP_SIZE = (620, 390)
CAMERA_SIZE = (340, 255)
BAR_HEIGHT = 100
FRAME_MS = 150
LAST_FRAME_MS = 4000
LOGIN_EVERY_S = 300
TIMEOUT_S = 2700
MAX_PICTURES = 160
GIF_SCALE = 0.75
GIF_COLORS = 64
MAX_ERRORS = 10
BACKGROUND = (15, 22, 32)
INK = (232, 238, 245)
MUTED = (159, 176, 194)


def latest_decision(event_lines):
    """The text of the newest agent decision in newline-delimited mission events, or an empty string."""
    text = ""
    for line in event_lines:
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") == "agent.decision":
            text = str(event.get("payload", {}).get("text", ""))
    return text


def playback_speed(times, frame_ms):
    """How many times faster than real time the GIF plays, from the capture times in seconds."""
    if len(times) < 2:
        return 1.0
    real_per_frame = (times[-1] - times[0]) / (len(times) - 1)
    return real_per_frame / (frame_ms / 1000.0)


def sample(frames, limit):
    """At most `limit` frames, evenly spaced, always keeping the first and the last."""
    if len(frames) <= limit:
        return list(frames)
    step = (len(frames) - 1) / (limit - 1)
    return [frames[round(index * step)] for index in range(limit)]


def font(size):
    from PIL import ImageFont
    return ImageFont.load_default(size=size)


def compose(frame, folder, instruction, speed):
    """One GIF picture from a recorded frame."""
    from PIL import Image, ImageDraw
    canvas = Image.new(mode="RGB", size=(WIDTH, MAP_SIZE[1] + BAR_HEIGHT), color=BACKGROUND)
    for name, size, corner in ((frame["map"], MAP_SIZE, (0, 0)), (frame["camera"], CAMERA_SIZE, (MAP_SIZE[0], 0))):
        with Image.open(folder / name) as picture:
            canvas.paste(picture.convert("RGB").resize(size), corner)
    draw = ImageDraw.Draw(canvas)
    left = MAP_SIZE[0] + 14
    draw.text(xy=(left, CAMERA_SIZE[1] + 16), text="Nav2 view  |  robot camera", fill=MUTED, font=font(15))
    draw.text(xy=(left, CAMERA_SIZE[1] + 44), text=f"Mission time {frame['t']:.0f} s", fill=INK, font=font(20))
    draw.text(xy=(left, CAMERA_SIZE[1] + 76), text=f"Simulation, played at {speed:.0f}x", fill=MUTED, font=font(15))
    top = MAP_SIZE[1] + 10
    draw.text(xy=(14, top), text=f"Instruction: {instruction}", fill=INK, font=font(20))
    # The gateway publishes the agent's steps only when the mission ends; until then it has just the approval note.
    caption = frame["decision"]
    if not caption or caption.startswith("Route approved"):
        caption = "Mission running."
    lines = textwrap.wrap(caption, width=108)[:2]
    for row, line in enumerate(lines):
        draw.text(xy=(14, top + 34 + row * 22), text=line, fill=MUTED, font=font(16))
    return canvas


def render(folder, out):
    from PIL import Image
    record = json.loads((folder / "frames.json").read_text(encoding="utf-8"))
    frames = sample(record["frames"], limit=MAX_PICTURES)
    speed = playback_speed(times=[f["t"] for f in frames], frame_ms=FRAME_MS)
    size = (round(WIDTH * GIF_SCALE), round((MAP_SIZE[1] + BAR_HEIGHT) * GIF_SCALE))
    pictures = [
        compose(frame, folder, instruction=record["instruction"], speed=speed)
        .resize(size, resample=Image.Resampling.LANCZOS)
        .quantize(colors=GIF_COLORS, dither=Image.Dither.NONE)
        for frame in frames
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    durations = [FRAME_MS] * (len(pictures) - 1) + [LAST_FRAME_MS]
    pictures[0].save(out, save_all=True, append_images=pictures[1:], duration=durations, loop=0, optimize=True)
    print("RECORD_DEMO gif", out, "frames", len(pictures), "bytes", out.stat().st_size, flush=True)


def capture(page, folder, number, started, decision):
    frame = {"t": round(time.time() - started, ndigits=1), "decision": decision,
             "map": f"map_{number:04d}.png", "camera": f"camera_{number:04d}.png"}
    page.locator(MAP_SELECTOR).screenshot(path=str(folder / frame["map"]))
    page.locator(CAMERA_SELECTOR).screenshot(path=str(folder / frame["camera"]))
    return frame


def save_record(folder, instruction, frames):
    text = json.dumps({"instruction": instruction, "frames": frames}, indent=1)
    (folder / "frames.json").write_text(text, encoding="utf-8")


def run_mission(page, gateway, instruction, home, folder, interval):
    """Drive home, run the mission, and capture until it ends. Returns the final mission state."""
    gateway.restart()
    gateway.login()
    at_home, pose = gateway.drive_home(home)
    if not at_home:
        raise SystemExit(f"RECORD_DEMO the robot did not reach home: {pose}")
    time.sleep(3)
    page.reload(wait_until="domcontentloaded")  # clears the travelled trail of the drive home
    page.wait_for_timeout(5000)
    mid = gateway.call(method="POST", path="/api/agent/missions", body={"text": instruction})["id"]
    gateway.call(method="POST", path=f"/api/missions/{mid}/approve")
    gateway.call(method="POST", path=f"/api/missions/{mid}/agent/run")
    started = logged_in = time.time()
    frames = []
    state = None
    decision = ""
    errors = 0
    try:
        while time.time() - started < TIMEOUT_S and state not in FINISHED:
            if time.time() - logged_in > LOGIN_EVERY_S:
                gateway.login()
                logged_in = time.time()
            try:
                state = gateway.call(method="GET", path=f"/api/missions/{mid}")["state"]
                events = gateway.call(method="GET", path=f"/api/missions/{mid}/events?since=0", raw=True).decode()
                decision = latest_decision(events.splitlines())
                errors = 0
            except OSError as exc:  # one failed request must not end a long recording
                errors += 1
                print("RECORD_DEMO request failed", errors, type(exc).__name__, flush=True)
                if errors >= MAX_ERRORS:
                    raise
            frames.append(capture(page, folder, number=len(frames), started=started, decision=decision))
            save_record(folder, instruction, frames)
            page.wait_for_timeout(interval * 1000)
    finally:
        if state not in FINISHED:  # never leave the robot driving when the recording ends early
            gateway.call(method="POST", path=f"/api/missions/{mid}/stop")
    print("RECORD_DEMO mission", mid, "state", state, "seconds", round(time.time() - started), flush=True)
    print("RECORD_DEMO last decision:", decision, flush=True)
    return state


def read_pin(pin_file):
    if pin_file:
        return Path(pin_file).expanduser().read_text(encoding="utf-8").strip()
    return os.environ.get("BENCH_PIN", "")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--instruction", default="find the green crate and come home")
    parser.add_argument("--host", default="https://127.0.0.1:8443")
    parser.add_argument("--cafile", default=str(ROOT / "certs" / "lan.pem"), help="the gateway certificate")
    parser.add_argument("--env-file", default=str(ROOT / ".env"))
    parser.add_argument("--pin-file", default="", help="file holding the gateway PIN; otherwise BENCH_PIN")
    parser.add_argument("--frames", default=str(ROOT / "artifacts" / "demo"))
    parser.add_argument("--out", default=str(ROOT / "docs" / "media" / "demo.gif"))
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between pictures")
    parser.add_argument("--check", action="store_true", help="write one still picture; no login and no motion")
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args(argv)

    folder = Path(args.frames)
    if args.render_only:
        render(folder, out=Path(args.out))
        return 0
    pin = "" if args.check else read_pin(args.pin_file)
    if not args.check and not pin:
        print("RECORD_DEMO give the gateway PIN in BENCH_PIN or with --pin-file", flush=True)
        return 2
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000}, color_scheme="dark")
        page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if args.check:
            frame = capture(page, folder, number=0, started=time.time(), decision="Check picture; no mission.")
            still = folder / "check.png"
            compose(frame, folder, instruction=args.instruction, speed=1.0).save(still)
            print("RECORD_DEMO still", still, flush=True)
            state = "done"
        else:
            spec = yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))
            home = (float(spec["home"]["x"]), float(spec["home"]["y"]))
            gateway = Gateway(host=args.host, pin=pin, token=read_token(args.env_file), compose=str(ROOT),
                              cafile=args.cafile)
            state = run_mission(page, gateway, instruction=args.instruction, home=home, folder=folder,
                                interval=args.interval)
        browser.close()
    if not args.check:
        render(folder, out=Path(args.out))
    return 0 if state == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
