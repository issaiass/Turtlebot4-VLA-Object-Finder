#!/usr/bin/env python3
"""Turn a screen recording into a small GIF of a set length (plan 26-F.5).

The whole recording is shown sped up to fit `--seconds`; frames are sampled at `--fps`, cropped to the window (so a
desktop dock, clock or notifications are left out), scaled to `--width`, and quantised with one shared palette so
that Pillow can store only what changes between frames.

  python3 video_to_gif.py IN.mp4 OUT.gif --seconds 90 --fps 2 --width 480 --colors 32 --crop 44,22,1280,690
Needs OpenCV and Pillow (the project .venv).
"""
import argparse
from pathlib import Path

import cv2
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video")
    parser.add_argument("out")
    parser.add_argument("--seconds", type=float, default=90.0)
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--width", type=int, default=480)
    parser.add_argument("--colors", type=int, default=32)
    parser.add_argument("--crop", default="", help="x0,y0,x1,y1 in the video's pixels")
    args = parser.parse_args()
    cap = cv2.VideoCapture(args.video)
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    count = int(args.seconds * args.fps)
    box = tuple(int(v) for v in args.crop.split(",")) if args.crop else None
    images = []
    for i in range(count):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * i / count))
        ok, frame = cap.read()
        if not ok:
            break
        if box:
            frame = frame[box[1]:box[3], box[0]:box[2]]
        height = round(frame.shape[0] * args.width / frame.shape[1])
        frame = cv2.resize(frame, (args.width, height), interpolation=cv2.INTER_AREA)
        images.append(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    sample = images[:: (len(images) // 24 or 1)]
    sheet = Image.new("RGB", (args.width, sum(im.height for im in sample)))
    top = 0
    for im in sample:
        sheet.paste(im, (0, top))
        top += im.height
    palette = sheet.quantize(colors=args.colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    shots = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    shots[0].save(args.out, save_all=True, append_images=shots[1:], duration=round(1000 / args.fps), loop=0,
                  optimize=True)
    size = Path(args.out).stat().st_size
    print(f"{args.out}: {len(shots)} frames, {len(shots) / args.fps:.0f} s, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
