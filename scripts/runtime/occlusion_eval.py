#!/usr/bin/env python3
"""The agent's look step on labelled frames, real and synthetic (plan 34-SD.2 and 34-SD.3).

`infer` runs what the agent runs before it uses depth: detect, the complete-box rule (sides only), the identity check.
The answers are saved. `score` applies the depth step (`project_box`, with its partly-hidden rule) to the saved
answers, with the rule's threshold as an option, so thresholds are swept without asking the model again.

  D=artifacts/benchmark/occlusion-2026-12-13
  python3 scripts/runtime/occlusion_eval.py infer --frames artifacts/synthetic --out $D/synthetic_infer.json
  python3 scripts/runtime/occlusion_eval.py infer --frames artifacts/labelled --out $D/real_infer.json
  python3 scripts/runtime/occlusion_eval.py score --out $D

Real frames: truth from attribute_eval.json (red chair in view). Synthetic frames: truth from the simulator (the chair
is at a known place); an accepted sighting is right when it is within 0.5 m of it. The two are never pooled.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/vlm_nav")]
from vlm_nav import perception  # noqa: E402
from vlm_nav.perception import (InferenceClient, ObjectNotFound, PerceptionError, UnusableDetection,  # noqa: E402
                                project_box, require_complete_box)

INSTRUCTION = "the red chair"
INTRINSIC = (221.765, 221.765, 160.0, 120.0)  # config/camera.yaml
CAMERA_IN_BASE = (-0.06, 0.0)  # config/camera.yaml: forward, left
CHAIR = (-1.0, 4.5)  # objects.yaml
WITHIN_M = 0.5


def confirm_with_second_look(client, bgr, box, row, second_look):
    """The identity check; after a refusal, with `second_look`, once more with the partly-hidden question (34-SD.4)."""
    try:
        return client.confirm(bgr, box, INSTRUCTION)
    except ObjectNotFound:
        if not second_look:
            raise
        label = client.confirm(bgr, box, INSTRUCTION, partly_hidden=True)  # still refused: raises again
        row["second_look"] = True
        return label


def infer(args):
    client = InferenceClient(args.url, box_convention="normalized")
    frames = Path(args.frames)
    names = sorted(p.stem for p in frames.glob("*.png") if not p.stem.endswith("_depth") and p.stem[0] in args.prefix)
    rows = []
    for name in names:
        bgr = cv2.imread(str(frames / f"{name}.png"))
        row = {"frame": name, "box": None, "outcome": "", "label": ""}
        try:
            box, _ = client.detect(bgr, INSTRUCTION)
            row["box"] = [round(float(v), ndigits=1) for v in box]
            require_complete_box(box, bgr.shape[1], bgr.shape[0], sides_only=True)
            row["label"] = confirm_with_second_look(client, bgr, box, row, args.second_look)
            row["outcome"] = "confirmed"
        except ObjectNotFound as exc:
            row["outcome"] = "not_confirmed" if row["box"] else "not_found"
            row["label"] = str(exc)[-80:]
        except UnusableDetection as exc:
            row["outcome"] = "edge" if row["box"] else "unusable"
            row["label"] = str(exc)[-80:]
        except PerceptionError as exc:
            row["outcome"] = "error"
            row["label"] = str(exc)[-80:]
        rows.append(row)
        print(name, row["outcome"], row["box"], flush=True)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rows, indent=1) + "\n")


def look_at_depth(frames, row, share):
    """The depth step with the partly-hidden threshold `share`: ('accepted', xyz) or ('refused', reason)."""
    perception.OCCLUSION_REGION_SHARE = share
    depth = np.load(Path(frames) / f"{row['frame']}_depth.npy")
    try:
        return "accepted", project_box(row["box"], depth, INTRINSIC)
    except PerceptionError as exc:
        return ("hidden" if "partly hidden" in str(exc) else "no_depth"), None


def error_m(label, xyz):
    """Distance in the floor plane between the sighting and the chair, from the robot pose in the label."""
    rx, ry, yaw = label["robot"]
    dx, dy = CHAIR[0] - rx, CHAIR[1] - ry
    forward = math.cos(yaw) * dx + math.sin(yaw) * dy - CAMERA_IN_BASE[0]
    left = -math.sin(yaw) * dx + math.cos(yaw) * dy - CAMERA_IN_BASE[1]
    return math.hypot(float(xyz[2]) - forward, float(-xyz[0]) - left)


def score_synthetic(rows, labels, frames, share):
    out = {"accepted_right": 0, "accepted_wrong": 0, "refused_hidden": 0, "not_reached": 0, "by_visible": {}}
    for row in rows:
        label = labels[row["frame"]]
        band = "hidden" if label["visible_share"] < 0.05 else "partly" if label["visible_share"] <= 0.95 else "clear"
        cell = out["by_visible"].setdefault(band, {"frames": 0, "accepted_right": 0, "accepted_wrong": 0,
                                                    "refused_hidden": 0, "not_reached": 0})
        cell["frames"] += 1
        if row["outcome"] != "confirmed":
            key = "not_reached"
        else:
            verdict, xyz = look_at_depth(frames, row, share)
            if verdict == "accepted":
                key = "accepted_right" if error_m(label, xyz) <= WITHIN_M else "accepted_wrong"
            else:
                key = "refused_hidden" if verdict == "hidden" else "not_reached"
        cell[key] += 1
        out[key] += 1
    return out


def score_real(rows, truth, frames, share):
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for row in rows:
        accepted = row["outcome"] == "confirmed" and look_at_depth(frames, row, share)[0] == "accepted"
        counts[("t" if accepted == truth[row["frame"]] else "f") + ("p" if accepted else "n")] += 1
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    counts["precision"] = round(tp / (tp + fp), ndigits=2) if tp + fp else None
    counts["recall"] = round(tp / (tp + fn), ndigits=2) if tp + fn else None
    return counts


def score(args):
    out = Path(args.out)
    synthetic = json.loads((out / "synthetic_infer.json").read_text())
    real = json.loads((out / "real_infer.json").read_text())
    labels = {r["frame"]: r for r in json.loads((ROOT / "artifacts/synthetic/labels.json").read_text())}
    table = json.loads((ROOT / "artifacts/labelled/attribute_eval.json").read_text())
    truth = {name: bool(t) for name, t, _, _ in table}
    real = [r for r in real if r["frame"] in truth]
    shares = [float(v) for v in args.shares.split(",")]
    result = {"shares": {}}
    for share in shares:
        result["shares"][str(share)] = {
            "synthetic": score_synthetic(synthetic, labels, ROOT / "artifacts/synthetic", share),
            "real": score_real(real, truth, ROOT / "artifacts/labelled", share)}
        print(share, json.dumps(result["shares"][str(share)]["real"]), flush=True)
    (out / "occlusion.json").write_text(json.dumps(result, indent=1) + "\n")
    write_report(out, result, synthetic, labels)


def write_report(out, result, synthetic, labels):
    """Two reports, never pooled: the real frames, then the synthetic frames."""
    lines = ["## Real labelled frames (26: 11 with a red chair, 15 without)", "",
             "| Partly-hidden threshold | TP | FP | FN | TN | Precision | Recall |", "|---|---|---|---|---|---|---|"]
    for share, both in result["shares"].items():
        c = both["real"]
        lines.append(f"| {share} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} | {c['precision']} | {c['recall']} |")
    lines += ["", "## Synthetic frames (560, simulator truth; right = within 0.5 m of the chair)", "",
              "| Partly-hidden threshold | Accepted right | Accepted wrong | Refused as hidden | Not reached |",
              "|---|---|---|---|---|"]
    for share, both in result["shares"].items():
        c = both["synthetic"]
        lines.append(f"| {share} | {c['accepted_right']} | {c['accepted_wrong']} | {c['refused_hidden']} | "
                     f"{c['not_reached']} |")
    bins = ((0.0, 0.05), (0.05, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 0.95), (0.95, 1.01))
    lines += ["", "Where the synthetic frames stop (detect, then identity check), by share of the chair visible:", "",
              "| Visible share | Frames | Not found | Not confirmed as a chair | Reached the depth step |",
              "|---|---|---|---|---|"]
    for low, high in bins:
        group = [r for r in synthetic if low <= labels[r["frame"]]["visible_share"] < high]
        count = {o: sum(1 for r in group if r["outcome"] == o) for o in ("not_found", "not_confirmed", "confirmed")}
        lines.append(f"| {low} to {high} | {len(group)} | {count['not_found']} | {count['not_confirmed']} | "
                     f"{count['confirmed']} |")
    (out / "occlusion.md").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("infer")
    one.add_argument("--frames", required=True)
    one.add_argument("--out", required=True)
    one.add_argument("--url", default="http://127.0.0.1:8081")
    one.add_argument("--prefix", default="fghs", help="first letters of the frame names to use")
    one.add_argument("--second-look", action="store_true",
                     help="after a refused identity check, ask once more with the partly-hidden question (34-SD.4)")
    two = sub.add_parser("score")
    two.add_argument("--out", required=True)
    two.add_argument("--shares", default="0.05,0.10,0.15,0.20,0.30,0.40,0.60,1.01",
                     help="partly-hidden thresholds to try; 1.01 turns the rule off")
    args = parser.parse_args()
    {"infer": infer, "score": score}[args.command](args)


if __name__ == "__main__":
    main()
