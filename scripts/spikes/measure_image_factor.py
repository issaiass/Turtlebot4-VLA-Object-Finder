#!/usr/bin/env python3
"""Measure how the inference server scales pixel boxes, to choose the Qwen3-VL resize factor.

The navigator sends frames 320 px wide and asks for boxes in pixels. The server resizes the
frame before the model sees it, so returned boxes live in that resized size. This script:

1. draws white rectangles at known pixel positions on a black 320x240 frame,
2. asks the model for each rectangle's box using the navigator's prompt,
3. fits the scale k = model_width / frame_width from the returned corners,
4. compares k with the scale predicted by factor 28 and factor 32.

It reports measurements only. Use the result to decide the constant, then record it in
docs/validation.md. It does not change any code.
"""

import argparse
import base64
import json
import math
import re
import sys
import urllib.request

import cv2
import numpy as np

FRAME_W, FRAME_H = 320, 240
MIN_PIXELS = 1024 * 28 * 28
RECTANGLES = [  # (x1, y1, x2, y2) in the 320x240 frame; spread across the width and height.
    (20, 30, 60, 90),
    (120, 20, 170, 70),
    (230, 40, 300, 110),
    (40, 140, 110, 210),
    (150, 150, 200, 200),
    (250, 160, 310, 225),
]
PROMPT = (
    "Locate the single object requested by this navigation instruction: "
    'the white rectangle. Return only JSON: {"found":true,"bbox_2d":[x1,y1,x2,y2]} '
    'in pixel coordinates of the supplied image. If absent return {"found":false}. '
    "Do not describe the image or output markdown."
)


def predicted_size(width, height, factor):
    """Mirror perception.model_size for an arbitrary factor (the app uses 32)."""
    w = round(width / factor) * factor
    h = round(height / factor) * factor
    if w * h < MIN_PIXELS:
        beta = math.sqrt(MIN_PIXELS / (width * height))
        w = math.ceil(width * beta / factor) * factor
        h = math.ceil(height * beta / factor) * factor
    return w, h


def frame_with_rectangle(rect):
    frame = np.zeros((FRAME_H, FRAME_W, 3), np.uint8)
    x1, y1, x2, y2 = rect
    frame[y1:y2, x1:x2] = 255
    return frame


def ask_box(url, frame, model):
    ok, jpeg = cv2.imencode(".jpg", frame)
    if not ok:
        raise RuntimeError("Unable to encode the test frame.")
    body = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "max_tokens": 256,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
                    },
                    {"type": "text", "text": PROMPT},
                ],
            }
        ],
    }
    request = urllib.request.Request(
        url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        text = json.load(response)["choices"][0]["message"]["content"]
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    return json.loads(text)


def fit_scale(pairs):
    """Least-squares scale through the origin: model = k * frame."""
    frame_values = np.array([p[0] for p in pairs], float)
    model_values = np.array([p[1] for p in pairs], float)
    return float(frame_values @ model_values / (frame_values @ frame_values))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081", help="Ollama base URL.")
    parser.add_argument(
        "--model",
        default="qwen3-vl:4b-instruct",
        help="Model tag. Thinking tags such as qwen3-vl:latest return no content by default.",
    )
    parser.add_argument("--output", help="Optional JSON file for the raw results.")
    args = parser.parse_args(argv)

    x_pairs, y_pairs, raw, failures = [], [], [], []
    for rect in RECTANGLES:
        try:
            answer = ask_box(args.url, frame_with_rectangle(rect), args.model)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
            failures.append({"rect": rect, "error": str(error)})
            continue
        if not answer.get("found") or len(answer.get("bbox_2d", [])) != 4:
            failures.append({"rect": rect, "answer": answer})
            continue
        x1, y1, x2, y2 = answer["bbox_2d"]
        raw.append({"rect": rect, "answer": answer})
        x_pairs += [(rect[0], x1), (rect[2], x2)]
        y_pairs += [(rect[1], y1), (rect[3], y2)]

    if len(raw) < 3:
        print("Too few usable answers to fit a scale:", json.dumps(failures), file=sys.stderr)
        return 1

    kx, ky = fit_scale(x_pairs), fit_scale(y_pairs)
    measured = {"model_width": round(kx * FRAME_W, 1), "model_height": round(ky * FRAME_H, 1)}
    predictions = {}
    for factor in (28, 32):
        w, h = predicted_size(FRAME_W, FRAME_H, factor)
        predictions[str(factor)] = {
            "model_width": w,
            "model_height": h,
            "scale_x": round(w / FRAME_W, 4),
            "scale_y": round(h / FRAME_H, 4),
        }
    result = {
        "model": args.model,
        "frame": [FRAME_W, FRAME_H],
        "usable": len(raw),
        "failed": failures,
        "measured_scale_x": round(kx, 4),
        "measured_scale_y": round(ky, 4),
        "measured": measured,
        "predicted": predictions,
        "raw": raw,
    }
    print(json.dumps(result, indent=2))
    if args.output:
        with open(args.output, "w", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
