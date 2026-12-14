#!/usr/bin/env python3
"""Plan epic 3: GPU memory and latency with the vision model and the speech engine loaded together.

Reads GPU memory per process (nvidia-smi), then times a vision-model call (detect on a labelled frame) and a speech
transcription alone and while the other runs in a second thread.

  python3 voice_vram.py --out FILE.json [--frame artifacts/labelled/f01.png]
"""
import argparse
import json
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/vlm_nav"), str(Path(__file__).resolve().parent)]
from voice_e2e import post  # noqa: E402
from vlm_nav.perception import InferenceClient  # noqa: E402

REPEATS = 8


def gpu():
    total = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True).stdout.split(",")
    apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                           "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip().splitlines()
    return {"used_mib": int(total[0]), "total_mib": int(total[1]), "processes": [a.strip() for a in apps]}


def timed(call, repeats):
    out = []
    for _ in range(repeats):
        start = time.perf_counter()
        call()
        out.append(time.perf_counter() - start)
    return out


def summary(values):
    return {"median_s": round(statistics.median(values), ndigits=3), "max_s": round(max(values), ndigits=3),
            "n": len(values)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--frame", default=str(ROOT / "artifacts/labelled/f01.png"))
    parser.add_argument("--audio-url", default="http://127.0.0.1:8090")
    parser.add_argument("--vlm-url", default="http://127.0.0.1:8081")
    args = parser.parse_args()
    client = InferenceClient(args.vlm_url, box_convention="normalized")
    bgr = cv2.imread(args.frame)
    body = json.dumps({"text": "Find the blue barrel and take a photo.", "language": "en"}).encode()
    status, wav, _ = post(args.audio_url + "/speak", body, "application/json")
    assert status == 200
    see = lambda: client.detect(bgr, "the red chair")  # noqa: E731
    hear = lambda: post(args.audio_url + "/transcribe?languages=en,es", wav, "audio/wav")  # noqa: E731
    see()
    hear()  # both loaded
    result = {"memory_both_loaded": gpu(), "audio_health": json.loads(urllib.request.urlopen(
        args.audio_url + "/health", timeout=10).read())}
    result["vision_alone"] = summary(timed(see, REPEATS))
    result["speech_alone"] = summary(timed(hear, REPEATS))
    stop = threading.Event()
    speech_during = []

    def listen_loop():
        while not stop.is_set():
            speech_during.extend(timed(hear, repeats=1))

    thread = threading.Thread(target=listen_loop)
    thread.start()
    during = timed(see, REPEATS)
    stop.set()
    thread.join()
    result["vision_while_speech_runs"] = summary(during)
    result["speech_while_vision_runs"] = summary(speech_during) if speech_during else None
    result["memory_after"] = gpu()
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
