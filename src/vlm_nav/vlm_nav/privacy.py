"""Blur faces in robot photos before they are shown or put in a report (plan task 27-P.2).

A frontal-face cascade detector finds faces. It is tuned to find more rather than fewer (a blurred wall costs little;
a missed face costs privacy), but it is not perfect: it can miss faces seen from the side, from far away or in poor
light. The files on disk are never changed: the blur is applied to the copy that is sent or embedded.
"""

import os
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

CASCADE = Path(__file__).with_name("data") / "haarcascade_frontalface_default.xml"
GROW = 0.35  # blur this much more than the detected box on each side


def enabled():
    """Faces are blurred unless `BLUR_FACES=0` is set on purpose."""
    return os.environ.get("BLUR_FACES", "1") != "0"


@lru_cache(maxsize=1)
def _detector():
    detector = cv2.CascadeClassifier(str(CASCADE))
    if detector.empty():
        raise RuntimeError(f"face detector not loaded: {CASCADE}")
    return detector


def find_faces(image):
    """Boxes (x, y, w, h) of faces in a BGR image."""
    grey = cv2.equalizeHist(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    found = _detector().detectMultiScale(grey, scaleFactor=1.1, minNeighbors=4, minSize=(20, 20))
    return [tuple(int(v) for v in box) for box in found]


def blur_image(image, boxes=None):
    """A copy of the image with each face box covered by a strong blur. Returns (image, number of faces)."""
    boxes = find_faces(image) if boxes is None else boxes
    out = image.copy()
    height, width = out.shape[:2]
    for x, y, w, h in boxes:
        pad_x, pad_y = int(w * GROW), int(h * GROW)
        x0, y0 = (x - pad_x) * (x > pad_x), (y - pad_y) * (y > pad_y)
        x1, y1 = min(width, x + w + pad_x), min(height, y + h + pad_y)
        region = out[y0:y1, x0:x1]
        # Pixelate, then blur: a plain blur of a large face can still be recognised.
        cells = ((x1 - x0) // 12 or 1, (y1 - y0) // 12 or 1)
        small = cv2.resize(region, cells, interpolation=cv2.INTER_AREA)
        coarse = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
        out[y0:y1, x0:x1] = cv2.GaussianBlur(coarse, ksize=(0, 0), sigmaX=(x1 - x0) / 10 + 3)
    return out, len(boxes)


@lru_cache(maxsize=32)
def _blurred_file(path, mtime_ns):
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None, 0
    out, count = blur_image(image)
    ok, buffer = cv2.imencode(".png", out)
    return (buffer.tobytes() if ok else None), count


def blurred_png(path):
    """(PNG bytes with faces blurred, number of faces), or (None, 0) when the file cannot be read as an image."""
    path = Path(path)
    return _blurred_file(str(path), path.stat().st_mtime_ns)
