"""Diagnostic photo records for robot sightings (no ROS imports, so it can be tested)."""

from pathlib import Path

import cv2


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


def write_photo_record(path, bgr, box, label, identity, pose, score=None, similarity=None):
    """Write <name>.png (boxed), <name>_clean.png (the frame the model saw) and <name>.json (what was decided)."""
    import json

    path = Path(path)
    annotated = bgr.copy()
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    cv2.rectangle(annotated, (x1, y1), (x2, y2), color=(0, 0, 255), thickness=2)
    draw_tag(annotated, box=(x1, y1, x2, y2), text=tag_text(label, score=score, similarity=similarity))
    cv2.imwrite(str(path), annotated)
    cv2.imwrite(str(path.with_name(path.stem + "_clean.png")), bgr)
    record = {"label": label, "box": [x1, y1, x2, y2], "identity_answer": identity, "robot_pose": pose,
              "score": None if score is None else round(float(score), ndigits=4),
              "similarity": None if similarity is None else round(float(similarity), ndigits=4)}
    path.with_suffix(".json").write_text(json.dumps(record, indent=1), encoding="utf-8")


def write_diagnostic(folder, name, data):
    """Write one diagnostic record as JSON (for example a closer look): what was seen, decided and where."""
    import json

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
