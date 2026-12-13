#!/usr/bin/env python3
"""Calibration of the model's self-reported confidence on the labelled frames (plan 34-CC.1).

Each frame in artifacts/labelled goes through the mission classification prompt (labels: red chair); the confidence the
model gives to "red chair" (0 when it lists none) is compared with the truth in attribute_eval.json (red chair in view).

  python3 scripts/runtime/confidence_calibration.py --out artifacts/benchmark/confidence-2026-12-12 [--repeat 3]
"""
import argparse
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/vlm_nav")]
from vlm_nav.classify import CONFIRM_THRESHOLD, classification_prompt, parse_classification  # noqa: E402
from vlm_nav.perception import InferenceClient  # noqa: E402

LABELS = ["red chair"]


def score(client, jpeg):
    """The confidence for the label, 0.0 when the model lists none, and the raw answer."""
    text = client.complete(jpeg, classification_prompt(LABELS), tokens=128)
    try:
        found = parse_classification(text, LABELS)
    except ValueError:
        return None, text
    return max([f.confidence for f in found if f.label == LABELS[0]], default=0.0), text


def metrics(rows, threshold):
    tp = sum(1 for r in rows if r["truth"] and r["confidence"] >= threshold)
    fp = sum(1 for r in rows if not r["truth"] and r["confidence"] >= threshold)
    fn = sum(1 for r in rows if r["truth"] and r["confidence"] < threshold)
    tn = sum(1 for r in rows if not r["truth"] and r["confidence"] < threshold)
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--out", default="artifacts/benchmark/confidence")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--rescore", action="store_true", help="write the report again from the saved answers")
    args = parser.parse_args()
    if args.rescore:
        return write_report(ROOT / args.out, json.loads((ROOT / args.out / "confidence.json").read_text()))
    client = InferenceClient(args.url)
    table = json.loads((ROOT / "artifacts/labelled/attribute_eval.json").read_text())
    truth = {name: bool(t) for name, t, _, _ in table}
    rows = []
    for name in sorted(truth):
        jpeg = cv2.imencode(".jpg", cv2.imread(str(ROOT / f"artifacts/labelled/{name}.png")))[1].tobytes()
        for _ in range(args.repeat):
            confidence, text = score(client, jpeg)
            rows.append({"frame": name, "truth": truth[name], "confidence": confidence, "answer": text})
            print(name, truth[name], confidence, flush=True)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "confidence.json").write_text(json.dumps(rows, indent=1) + "\n")
    write_report(out, rows)


def write_report(out, rows):
    """Reliability by confidence value, and the decisions at each threshold (per answer, and per frame by majority)."""
    values = sorted({r["confidence"] for r in rows if r["confidence"] is not None})
    lines = [f"Answers: {len(rows)} on {len({r['frame'] for r in rows})} frames", "",
             "| Confidence given | Answers | Red chair really in view | Share right |", "|---|---|---|---|"]
    for value in values:
        group = [r for r in rows if r["confidence"] == value]
        right = sum(1 for r in group if r["truth"])
        lines.append(f"| {value} | {len(group)} | {right} | {right / len(group):.2f} |")
    lines += ["", "| Threshold | TP | FP | FN | TN | Precision | Recall |", "|---|---|---|---|---|---|---|"]
    for threshold in sorted({0.5, CONFIRM_THRESHOLD, 0.9, 0.99} | set(values)):
        m = metrics([r for r in rows if r["confidence"] is not None], threshold)
        precision = "-" if m["precision"] is None else f"{m['precision']:.2f}"
        recall = "-" if m["recall"] is None else f"{m['recall']:.2f}"
        lines.append(f"| {threshold} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} | {precision} | {recall} |")
    (out / "confidence.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
