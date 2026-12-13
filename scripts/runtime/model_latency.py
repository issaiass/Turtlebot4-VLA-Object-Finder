#!/usr/bin/env python3
"""Latency and memory of the model on this machine (plan 29-E.1). Measurement only; it infers no pass or fail.

Three calls the agent makes, on real labelled frames: detect (the whole frame, a box back), the identity check (a crop,
a short description back) and the text-only similarity rating. Each runs after a warm-up, over the same frames in
rounds. Memory is read from the GPU, Ollama and Docker at the end, with the model loaded.

  python3 scripts/runtime/model_latency.py --out artifacts/benchmark/model-latency-2026-12-13 [--rounds 5]
"""
import argparse
import collections
import json
import platform
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/vlm_nav")]
from vlm_nav.perception import InferenceClient  # noqa: E402

FRAMES = ("f01", "f02", "f09", "f10", "g05", "g06", "f04", "h02")  # six with the red chair, two without
INSTRUCTION = "the red chair"
WARM_UP = 3


def percentile(values, *, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def summary(seconds):
    return {"calls": len(seconds), "median_s": round(statistics.median(seconds), ndigits=3),
            "p95_s": round(percentile(seconds, share=0.95), ndigits=3), "max_s": round(max(seconds), ndigits=3),
            "min_s": round(min(seconds), ndigits=3)}


def timed(call):
    started = time.perf_counter()
    try:
        call()
    except Exception as error:  # a refusal (object not found) still took the time; an outage is counted
        return time.perf_counter() - started, type(error).__name__
    return time.perf_counter() - started, ""


def run(command):
    return subprocess.run(command, capture_output=True, text=True, timeout=60).stdout


def memory(url):
    gpu = run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,driver_version", "--format=csv,noheader"])
    apps = run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"])
    with urllib.request.urlopen(url + "/api/ps", timeout=10) as reply:
        loaded = json.loads(reply.read())["models"]
    stats = run(["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"])
    return {"gpu": gpu.strip(), "gpu_processes": apps.strip().splitlines(),
            "ollama_loaded": [{"name": m["name"], "size_vram_bytes": m["size_vram"],
                               "context_length": m.get("context_length"),
                               "quantization": m["details"]["quantization_level"],
                               "parameters": m["details"]["parameter_size"]} for m in loaded],
            "containers": stats.strip().splitlines(), "host_ram": run(["free", "-m"]).splitlines()[:2],
            "cpu": [line for line in run(["lscpu"]).splitlines() if line.startswith("Model name")]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--out", default="artifacts/benchmark/model-latency")
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    client = InferenceClient(args.url, box_convention="normalized")
    images = {n: cv2.imread(str(ROOT / f"artifacts/labelled/{n}.png")) for n in FRAMES}
    boxes = {}
    for name, image in images.items():  # boxes for the identity check come from the detector itself
        try:
            boxes[name] = client.detect(image, INSTRUCTION)[0]
        except Exception:
            boxes[name] = (60, 40, 200, 160)  # a fixed crop: the identity check is timed on whatever is in it
    fresh = iter(range(10**6))  # the client keeps ratings it has seen: each similarity call asks something new
    calls = {
        "detect (whole frame, box back)": lambda n: client.detect(images[n], INSTRUCTION),
        "identity check (crop, description back)": lambda n: client.confirm(images[n], boxes[n], INSTRUCTION),
        "similarity (text only, one digit back)":
            lambda n: client.similarity("red chair", f"a red chair, view {next(fresh)} of {n}"),
    }
    result = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": platform.node(),
              "rounds": args.rounds, "frames": list(FRAMES), "operations": {}, "errors": {}}
    for label, call in calls.items():
        for name in FRAMES[:WARM_UP]:
            timed(lambda: call(name))
        seconds, errors = [], collections.Counter()
        for _ in range(args.rounds):
            for name in FRAMES:
                took, error = timed(lambda: call(name))
                seconds.append(took)
                if error:
                    errors[error] += 1
        result["operations"][label] = summary(seconds)
        result["errors"][label] = dict(errors)
        print(label, result["operations"][label], errors, flush=True)
    result["memory"] = memory(args.url)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "model_latency.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result["memory"], indent=1))


if __name__ == "__main__":
    main()
