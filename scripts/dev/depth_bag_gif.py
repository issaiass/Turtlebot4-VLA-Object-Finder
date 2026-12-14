#!/usr/bin/env python3
"""Plan 10.5: a short, small GIF of the rosbag replay (colour, depth, true and measured distance per case).

Two steps, because reading a bag needs the ROS Python and building a GIF needs Pillow:
  frames   (ROS container)  python3 depth_bag_gif.py frames BAG_DIR TRUTH.json RESULT.json FRAMES_DIR
  assemble (any Python with Pillow)  python3 depth_bag_gif.py assemble FRAMES_DIR OUT.gif [--ms 600]
One frame per recorded case (18), then the reference without the panel first. The bag is replayed faster than it was
recorded: the recording took about 90 s, the GIF about 12 s. Depth is drawn as a colour map from 0 to 8 m.
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent)]

W, H = 192, 144
BAR = 30
COLOR_TOPIC = "/camera/color/image_raw"
DEPTH_TOPIC = "/camera/aligned_depth/image_raw"


def read_pairs(bag):
    """(stamp_ns, BGR image) and (stamp_ns, metres) lists from the MCAP bag."""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag), storage_id="mcap"),
                rosbag2_py.ConverterOptions(input_serialization_format="cdr", output_serialization_format="cdr"))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    colour, depth = [], []
    while reader.has_next():
        topic, data, _ = reader.read_next()
        if topic not in (COLOR_TOPIC, DEPTH_TOPIC):
            continue
        msg = deserialize_message(data, get_message(types[topic]))
        stamp = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        if topic == COLOR_TOPIC:
            raw = np.frombuffer(msg.data, np.uint8).reshape((msg.height, msg.width, -1))[:, :, :3]
            colour.append((stamp, raw[:, :, ::-1].copy() if msg.encoding.startswith("rgb") else raw.copy()))
        else:
            kind = np.float32 if msg.encoding == "32FC1" else np.uint16
            image = np.frombuffer(msg.data, kind).reshape((msg.height, msg.width)).astype(np.float32)
            depth.append((stamp, image / (1000.0 if kind is np.uint16 else 1.0)))
    return colour, depth


def nearest(items, stamp):
    return min(items, key=lambda item: abs(item[0] - stamp))[1]


def panel(colour, depth, lines):
    left = cv2.resize(colour, (W, H))
    clipped = np.clip(np.nan_to_num(depth, nan=0.0) / 8.0, a_min=0.0, a_max=1.0)
    right = cv2.resize(cv2.applyColorMap((clipped * 255).astype(np.uint8), cv2.COLORMAP_TURBO), (W, H))
    bar = np.full(shape=(BAR, 2 * W, 3), fill_value=30, dtype=np.uint8)
    for i, text in enumerate(lines):
        cv2.putText(bar, text, org=(4, 12 + 13 * i), fontFace=cv2.FONT_HERSHEY_SIMPLEX, fontScale=0.36,
                    color=(255, 255, 255), thickness=1, lineType=cv2.LINE_AA)
    return np.vstack([bar, np.hstack([left, right])])


def frames(args):
    out = Path(args.frames_dir)
    out.mkdir(parents=True, exist_ok=True)
    colour, depth = read_pairs(args.bag)
    truth = json.loads(Path(args.truth).read_text())
    result = json.loads(Path(args.result).read_text())
    ref = truth["reference"]
    stamp = (ref["t0_ns"] + ref["t1_ns"]) // 2
    shots = [panel(nearest(colour, stamp), nearest(depth, stamp),
                   ["rosbag replay (simulated OAK-D)", "no target: reference frames"])]
    for case, row in zip(truth["cases"], result["rows"]):
        stamp = (case["t0_ns"] + case["t1_ns"]) // 2
        got = row["patch_error_mm"]
        shown = f"{case['distance_m'] * 1000 + got:.0f} mm" if got is not None else "no depth"
        err = f"{got:+.0f} mm" if got is not None else "-"
        shots.append(panel(nearest(colour, stamp), nearest(depth, stamp), [
            f"true {case['distance_m']:.1f} m  angle {case['angle_deg']:.0f} deg",
            f"measured {shown}  error {err}"]))
    for index, shot in enumerate(shots):
        cv2.imwrite(str(out / f"f{index:02d}.png"), shot)
    print(len(shots), "frames in", out)


def assemble(args):
    from PIL import Image

    files = sorted(Path(args.frames_dir).glob("f*.png"))
    images = [Image.open(f).convert("RGB") for f in files]
    shots = [im.quantize(colors=48, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for im in images]
    shots[0].save(args.out, save_all=True, append_images=shots[1:], duration=args.ms, loop=0, optimize=True)
    print(args.out, Path(args.out).stat().st_size // 1024, "KiB", len(shots), "frames")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="step", required=True)
    one = sub.add_parser("frames")
    for name in ("bag", "truth", "result", "frames_dir"):
        one.add_argument(name)
    two = sub.add_parser("assemble")
    two.add_argument("frames_dir")
    two.add_argument("out")
    two.add_argument("--ms", type=int, default=600)
    args = parser.parse_args()
    (frames if args.step == "frames" else assemble)(args)


if __name__ == "__main__":
    main()
