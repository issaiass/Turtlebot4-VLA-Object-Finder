#!/usr/bin/env python3
"""Plan 4.2: relation accuracy of the vision model on simulator frames with known placements.

Frames and labels come from scripts/dev/relation_scenes.py. Per frame the model is asked four questions (which object is
further left, which further right, which closer, which farther), each with the two names in a different order so a
preference for the first name cannot score. Reported per relation: accuracy against the placement, how often the two
mirrored questions agree, and accuracy by how far apart the objects are. For comparison: the same relations from the
colour masks and the depth image, which is what code could do with a detector's boxes; it is not a model.

  python3 relation_eval.py --frames DIR --out DIR_OUT [--url http://127.0.0.1:8081]
"""
import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/vlm_nav"), str(ROOT / "scripts/dev")]
from vlm_nav.perception import InferenceClient, PerceptionError  # noqa: E402

NAMES = ("red box", "blue cylinder")
QUESTIONS = {  # key: (question, the truth field it is about, whether the right answer is the other object)
    "left": ("Which object is further to the left in the image", "left_right", False),
    "right": ("Which object is further to the right in the image", "left_right", True),
    "closer": ("Which object is closer to the camera", "nearer", False),
    "farther": ("Which object is farther from the camera", "nearer", True)}


def ask(client, jpeg, key, order):
    question = QUESTIONS[key][0]
    prompt = (f"{question}: the {order[0]} or the {order[1]}? "
              f'Return only JSON {{"answer":"{order[0]}"}} or {{"answer":"{order[1]}"}}.')
    try:
        text = client.complete(jpeg, prompt, tokens=32)
        answer = str(json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))["answer"]).lower()
    except (PerceptionError, ValueError, KeyError, TypeError):
        return None
    for name in NAMES:
        if name in answer:
            return name
    return None


def truth_for(label, key):
    _, field, opposite = QUESTIONS[key]
    first = label[field]
    return next(name for name in NAMES if (name != first) == opposite)


def geometry(color, depth, label):
    """Left/right from the mask centroids and nearer from the median depth of each mask (the 'code' baseline)."""
    from relation_scenes import mask
    spots = {}
    for key, name in (("red box", "rel_red_box"), ("blue cylinder", "rel_blue_cylinder")):
        ys, xs = np.nonzero(mask(color, name))
        values = depth[ys, xs]
        values = values[np.isfinite(values) & (values > 0)]
        spots[key] = (float(xs.mean()), float(np.median(values)) if values.size else None)
    left = min(NAMES, key=lambda n: spots[n][0])
    nearer = min(NAMES, key=lambda n: spots[n][1] if spots[n][1] is not None else 1e9)
    return {"left_right": left, "nearer": nearer}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    args = parser.parse_args()
    frames = Path(args.frames)
    labels = json.loads((frames / "labels.json").read_text())
    client = InferenceClient(args.url, box_convention="normalized")
    rows = []
    for index, label in enumerate(labels):
        color = cv2.imread(str(frames / f"{label['frame']}.png"))
        depth = np.load(frames / f"{label['frame']}_depth.npy")
        ok, jpeg = cv2.imencode(".jpg", color)
        row = {"frame": label["frame"], "gap_lateral_m": round(abs(label["red_box"]["lateral_m"]
                                                                  - label["blue_cylinder"]["lateral_m"]), ndigits=2),
               "gap_forward_m": round(abs(label["red_box"]["forward_m"] - label["blue_cylinder"]["forward_m"]),
                                      ndigits=2), "answers": {}, "geometry": {}}
        guess = geometry(color, depth, label)
        for key in QUESTIONS:
            order = NAMES if (index + list(QUESTIONS).index(key)) % 2 == 0 else NAMES[::-1]
            answer = ask(client, jpeg.tobytes(), key, order)
            row["answers"][key] = {"order": list(order), "answer": answer, "right": answer == truth_for(label, key)}
        for field in ("left_right", "nearer"):
            row["geometry"][field] = guess[field] == label[field]
        rows.append(row)
        print(row["frame"], {k: v["right"] for k, v in row["answers"].items()}, row["geometry"], flush=True)
    summary = {}
    for key, (_, field, _) in QUESTIONS.items():
        got = [r["answers"][key] for r in rows]
        gap = "gap_lateral_m" if field == "left_right" else "gap_forward_m"
        near = [a["right"] for a, r in zip(got, rows) if r[gap] < 1.0]
        far = [a["right"] for a, r in zip(got, rows) if r[gap] >= 1.0]
        summary[key] = {"asked": len(got), "answered": sum(a["answer"] is not None for a in got),
                        "right": sum(a["right"] for a in got),
                        "accuracy": round(sum(a["right"] for a in got) / len(got), ndigits=3),
                        "gap_under_1m": [sum(near), len(near)], "gap_1m_or_more": [sum(far), len(far)]}
    for pair, (a, b) in {"left_right": ("left", "right"), "nearer": ("closer", "farther")}.items():
        both = [r for r in rows if r["answers"][a]["answer"] and r["answers"][b]["answer"]]
        summary[pair + "_mirrors_agree"] = [sum(r["answers"][a]["answer"] != r["answers"][b]["answer"] for r in both),
                                            len(both)]  # the two mirrored questions name different objects
    summary["geometry"] = {f: sum(r["geometry"][f] for r in rows) for f in ("left_right", "nearer")}
    summary["scenes"] = len(rows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "relation_accuracy.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
