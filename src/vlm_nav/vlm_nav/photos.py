"""Diagnostic photo records for robot sightings (no ROS imports, so it can be tested)."""

import datetime
import hashlib
import json
import re
from pathlib import Path

import cv2

_NUMBERED = re.compile(r"_(\d+)(_clean)?\.png$")


def last_photo_number(folder):
    """The highest number among the photos `<name>_<number>.png` in `folder`; 0 when there is none.

    A new process counts on from here, so that it never overwrites the photo of an earlier run.
    """
    found = (_NUMBERED.search(path.name) for path in Path(folder).glob("*.png"))
    return max((int(match.group(1)) for match in found if match), default=0)


_UNSAFE_STEM = re.compile(r"[^\w-]+")
MAX_STEM = 40


def file_stem(label):
    """A label as the start of a file name: letters, digits, `_` and `-` only, so no label can leave its folder."""
    stem = _UNSAFE_STEM.sub("_", str(label).strip().lower()).strip("_.-")[:MAX_STEM]
    return stem or "object"


def unused_path(folder, stem):
    """`<folder>/<stem>.png`, or the first `<stem>_<number>.png` that does not exist yet."""
    path, number = Path(folder) / f"{stem}.png", 1
    while path.exists():
        number += 1
        path = Path(folder) / f"{stem}_{number}.png"
    return path


def describe_photo(path):
    """What the run index keeps about a photo file, with the SHA-256 that the report prints.

    A file that cannot be read gives empty values: the path is kept.
    """
    path = Path(path)
    clean = path.with_name(path.stem + "_clean.png")
    entry = {"path_annotated": str(path), "path_clean": str(clean) if clean.is_file() else None, "sha256": None,
             "taken_at": None, "pose": None, "box": None, "identity_named": None}
    try:
        entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        taken = path.stat().st_mtime
        entry["taken_at"] = datetime.datetime.fromtimestamp(taken, datetime.timezone.utc).isoformat()
    except OSError:
        return entry
    try:
        record = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        pose = record.get("robot_pose")
        entry["pose"] = None if pose is None else [float(pose[0]), float(pose[1])]
        entry["box"] = record.get("box")
        entry["identity_named"] = record.get("identity_named")
    except (OSError, ValueError, TypeError, IndexError, AttributeError):
        pass  # a plain photo (a plan mission) has no record beside it
    return entry


def tag_text(label, score=None, similarity=None):
    """The words on a box: the name and the class score; without a class score, the similarity, marked "sim"."""
    if score is not None:
        return f"{label} {score:.2f}"
    return label if similarity is None else f"{label} sim {similarity:.2f}"


def draw_tag(image, box, text, colour=(0, 0, 255)):
    """Write `text` in white on a filled tag at the box: above it, or inside its top edge when there is no room.
    The tag is kept inside the image, so it stays readable for a box at any edge."""
    font, size, weight, pad = cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1, 4
    (width, height), below = cv2.getTextSize(text, font, fontScale=size, thickness=weight)
    room = image.shape[1] - 2 * pad
    if width > room:  # a long name on a narrow frame: smaller letters rather than a cut-off score
        size *= room / width
        (width, height), below = cv2.getTextSize(text, font, fontScale=size, thickness=weight)
    tall = height + below + 2 * pad
    x1, y1 = int(round(box[0])), int(round(box[1]))
    edge = 0
    left = max(edge, min(x1, image.shape[1] - width - 2 * pad))
    top = y1 - tall if y1 >= tall else max(edge, min(y1, image.shape[0] - tall))
    cv2.rectangle(image, (left, top), (left + width + 2 * pad, top + tall), color=colour, thickness=-1)
    cv2.putText(image, text, (left + pad, top + pad + height), font, fontScale=size, color=(255, 255, 255),
                thickness=weight, lineType=cv2.LINE_AA)


def write_photo_record(path, bgr, box, label, identity, pose, score=None, similarity=None, identity_named=None):
    """Write <name>.png (boxed), <name>_clean.png (the frame the model saw) and <name>.json (what was decided)."""
    path = Path(path)
    annotated = bgr.copy()
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    cv2.rectangle(annotated, (x1, y1), (x2, y2), color=(0, 0, 255), thickness=2)
    draw_tag(annotated, box=(x1, y1, x2, y2), text=tag_text(label, score=score, similarity=similarity))
    cv2.imwrite(str(path), annotated)
    cv2.imwrite(str(path.with_name(path.stem + "_clean.png")), bgr)
    record = {"label": label, "box": [x1, y1, x2, y2], "identity_answer": identity, "robot_pose": pose,
              "score": None if score is None else round(float(score), ndigits=4),
              "similarity": None if similarity is None else round(float(similarity), ndigits=4),
              "identity_named": identity_named}  # False: accepted, but the description does not say what it is
    path.with_suffix(".json").write_text(json.dumps(record, indent=1), encoding="utf-8")


def write_diagnostic(folder, name, data):
    """Write one diagnostic record as JSON (for example a closer look): what was seen, decided and where."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
