#!/usr/bin/env python3
"""OWLv2 against the VLM on the labelled frames (plan 34-OV.1 and 34-OV.2).

Run with the separate venv .venv-owl (torch and transformers; see requirements-owl.txt), not the project .venv:
  .venv-owl/bin/python scripts/runtime/owl_benchmark.py --out artifacts/benchmark/owl-2026-12-12

For each of the 26 frames of artifacts/labelled it asks OWLv2 for "a red chair" and records the best score and the time
(after a warm-up). Truth is attribute_eval.json. The VLM column comes from artifacts/benchmark/confidence-2026-12-12.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import torch
from PIL import Image
from transformers import Owlv2ForObjectDetection, Owlv2Processor

ROOT = Path(__file__).resolve().parents[2]
MODEL = "google/owlv2-base-patch16-ensemble"
QUERY = ["a photo of a red chair"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="artifacts/benchmark/owl")
    args = parser.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = Owlv2Processor.from_pretrained(MODEL)
    model = Owlv2ForObjectDetection.from_pretrained(MODEL).to(device).eval()
    table = json.loads((ROOT / "artifacts/labelled/attribute_eval.json").read_text())
    truth = {name: bool(t) for name, t, _, _ in table}

    def detect(image):
        inputs = processor(text=[QUERY], images=image, return_tensors="pt").to(device)
        with torch.no_grad():
            outputs = model(**inputs)
        if device == "cuda":
            torch.cuda.synchronize()
        logits = outputs.logits[0, :, 0].sigmoid()  # one query: score per box
        best = int(logits.argmax())
        return float(logits[best]), outputs.pred_boxes[0, best].tolist()

    first = Image.open(ROOT / "artifacts/labelled/f01.png").convert("RGB")
    for _ in range(3):
        detect(first)  # warm-up
    rows = []
    for name in sorted(truth):
        image = Image.open(ROOT / f"artifacts/labelled/{name}.png").convert("RGB")
        started = time.perf_counter()
        score, box = detect(image)
        rows.append({"frame": name, "truth": truth[name], "score": round(score, ndigits=4), "box": box,
                     "seconds": round(time.perf_counter() - started, ndigits=4)})
        print(name, truth[name], rows[-1]["score"], rows[-1]["seconds"], flush=True)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    seconds = [r["seconds"] for r in rows]
    result = {"model": MODEL, "device": device, "median_seconds": statistics.median(seconds),
              "max_seconds": max(seconds),
              "peak_gpu_mb": round(torch.cuda.max_memory_allocated() / 1e6) if device == "cuda" else None,
              "rows": rows}
    (out / "owl.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
