"""What the model marked, for the dashboard: one message per candidate box, with the frame it was found in.

Diagnostics only. Building or sending a mark must never change what the robot does.
"""
import base64
import json

import cv2

from vlm_nav.photos import draw_tag, tag_text

TOPIC = "/vlm_nav/detections"
CONFIRMED = "confirmed"  # passed the identity check and has a map position
REJECTED = "rejected"  # a candidate the identity check refused
UNUSABLE = "unusable"  # a candidate that cannot be used: clipped by the image edge, or no usable depth
JPEG_QUALITY = 70
# Colour of a class score or a similarity: red up to SCORE_LOW, green above SCORE_HIGH, yellow between.
SCORE_LOW = 0.3
SCORE_HIGH = 0.8


def score_band(score):
    """"red", "yellow" or "green" for a class score or similarity; "grey" when there is none."""
    if score is None:
        return "grey"
    if score <= SCORE_LOW:
        return "red"
    return "green" if score > SCORE_HIGH else "yellow"


def described(status, reason, refused_prefix):
    """The model's own description of a candidate, from the mark's reason; None when it gave none."""
    if status == CONFIRMED:
        return reason or None
    if status == REJECTED and reason.startswith(refused_prefix):
        return reason[len(refused_prefix) :]
    return None


def clear_json():
    """The message that starts a new mission: the dashboard drops the marks of the last one."""
    return json.dumps({"clear": True})


def mark_json(*, label, status, reason, box, bgr, position=None, score=None, similarity=None):
    """The message text. `box` is in pixels of `bgr`; `position` is (x, y) in the map frame, or None."""
    words = tag_text(str(label), score=score, similarity=similarity)
    tagged = bgr.copy()  # the caller's frame is still used for depth and photos: never drawn on
    draw_tag(tagged, box=box, text=words if status == CONFIRMED else f"{words} {status}")
    ok, jpeg = cv2.imencode(".jpg", tagged, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise ValueError("The frame could not be encoded.")
    return json.dumps({
        "label": str(label),
        "status": status,
        "reason": str(reason)[:200],
        "box": [int(round(float(v))) for v in box],
        "width": int(bgr.shape[1]),
        "height": int(bgr.shape[0]),
        "x": None if position is None else round(float(position[0]), ndigits=3),
        "y": None if position is None else round(float(position[1]), ndigits=3),
        "score": None if score is None else round(float(score), ndigits=4),
        "band": score_band(score),
        "similarity": None if similarity is None else round(float(similarity), ndigits=4),
        "similarity_band": score_band(similarity),
        "image": base64.b64encode(jpeg.tobytes()).decode("ascii"),
    })
