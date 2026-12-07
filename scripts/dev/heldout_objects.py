#!/usr/bin/env python3
"""Score the detector and the identity check on photos of the held-out objects (plan task 36-D.2). No robot, no ROS.

The frames in artifacts/heldout/frames/ were taken in the simulator by putting one object 1.8, 2.8 or 3.8 m in
front of the stopped robot (`<object>_d<metres>.png`). For each pair the target is asked for on its own photos
(it should be accepted) and on its decoy's photos (it should be refused). The decoy is asked for as well, on its
own photos. Each question runs the product's two steps: `InferenceClient.detect`, then `InferenceClient.confirm`.

    PYTHONPATH=src/vlm_nav ./.venv/bin/python scripts/dev/heldout_objects.py [--url http://127.0.0.1:8081]
"""

import argparse
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "src" / "vlm_nav"))

from vlm_nav.perception import InferenceClient, ObjectNotFound, PerceptionError, names_the_object  # noqa: E402

DISTANCES = ("1.8", "2.8", "3.8")
PAIRS = (  # (object, what the operator types for it, decoy, what the operator types for the decoy)
    ("toolbox", "red toolbox", "red_storage_box", "red storage box"),
    ("ladder", "ladder", "sawhorse", "sawhorse"),
    ("backpack", "blue backpack", "blue_duffel", "blue duffel bag"),
    ("stop_sign", "red stop sign", "blue_round_sign", "blue round sign"),
    ("tire", "tire", "black_drum", "black drum"),
    ("cable_reel", "cable reel", "brown_barrel", "brown barrel"),
)


def outcome(client, frame, instruction):
    """(result, text): `accepted`, `refused`, `not found` or `error`, with what the model said."""
    try:
        box, _ = client.detect(frame, instruction)
    except ObjectNotFound as error:
        return "not found", str(error)
    except PerceptionError as error:
        return "error", str(error)
    try:
        return "accepted", client.confirm(frame, box, instruction)
    except ObjectNotFound as error:
        return "refused", str(error).replace("Candidate identity was not confirmed: ", "")
    except PerceptionError as error:
        return "error", str(error)


def run(client, frames):
    rows = []
    for target, wording, decoy, decoy_wording in PAIRS:
        for photos, asked, should in ((target, wording, "accepted"), (decoy, wording, "refused"),
                                      (decoy, decoy_wording, "accepted")):
            for distance in DISTANCES:
                frame = cv2.imread(str(frames / f"{photos}_d{distance}.png"))
                result, text = outcome(client, frame, asked)
                rows.append({"pair": target, "photos": photos, "asked": asked, "distance": distance,
                             "expected": should, "result": result, "said": text,
                             "named": names_the_object(asked, text) if result == "accepted" else None,
                             "right": result == should or (should == "refused" and result == "not found")})
    return rows


def summary(rows):
    """Figures per question kind: target photos, decoy photos asked as the target, decoy photos asked as itself."""
    kinds = {"target": lambda r: r["photos"] == r["pair"],
             "decoy asked as the target": lambda r: r["photos"] != r["pair"] and r["expected"] == "refused",
             "decoy asked as itself": lambda r: r["photos"] != r["pair"] and r["expected"] == "accepted"}
    return {name: {"questions": len(chosen), "right": sum(r["right"] for r in chosen),
                   "accepted": sum(r["result"] == "accepted" for r in chosen),
                   "accepted and named": sum(r["named"] is True for r in chosen),
                   "accepted, not named (kept as unverified)": sum(r["named"] is False for r in chosen),
                   "refused": sum(r["result"] == "refused" for r in chosen),
                   "not found": sum(r["result"] == "not found" for r in chosen)}
            for name, chosen in ((n, [r for r in rows if test(r)]) for n, test in kinds.items())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--frames", default=str(ROOT / "artifacts" / "heldout" / "frames"))
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "heldout" / "offline.json"))
    args = parser.parse_args(argv)
    client = InferenceClient(args.url, timeout=120.0, box_convention="normalized")
    rows = run(client, Path(args.frames))
    Path(args.out).write_text(json.dumps({"rows": rows, "summary": summary(rows)}, indent=1), encoding="utf-8")
    for row in rows:
        print(f"{'ok ' if row['right'] else 'NO '} {row['photos']:16} d{row['distance']} asked {row['asked']:16} "
              f"-> {row['result']:9} {'' if row['named'] is not False else '[unverified] '}{row['said'][:60]}")
    print(json.dumps(summary(rows), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
