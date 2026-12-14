"""Objects the VLM detected, kept as 3D positions in the map frame (plan 10.2; no ROS imports).

A sighting is a point on the object's visible surface: the depth image gives it in the camera frame and TF moves it to
the map frame, so `z` is the height above the map's floor. The box size is the pinhole size of the 2D box at that depth.
Sightings of one label close together are one object: its position and size are the mean of its sightings, so a
single noisy depth value counts for less as it is seen again. The file is one JSON object per line, written whole and
atomically; it holds positions and labels only, no images.
"""

import json
import os
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

# Sightings of a label this close in the floor plane (m) are one object. The benchmark accepts a sighting within 0.5 m
# of the truth, so two sightings of one object can be up to about that far apart. Chosen, not measured.
MERGE_M = 0.5


@dataclass(frozen=True)
class Object3D:
    """One detected object: label, map position of its visible surface (m), size of the box there, sightings."""

    label: str
    x: float
    y: float
    z: float
    width_m: float
    height_m: float
    range_m: float  # from the camera, at the last sighting
    photo: str
    first_seen: float
    last_seen: float
    sightings: int = 1


def box_size_m(box, range_m, fx, fy):
    """(width, height) in metres of an image box (x1, y1, x2, y2) at `range_m` from the camera, pinhole model."""
    x1, y1, x2, y2 = box
    return abs(x2 - x1) * range_m / fx, abs(y2 - y1) * range_m / fy


class ObjectMap:
    """The 3D objects seen so far, in memory and, with a path, in a file that survives a restart."""

    def __init__(self, path=None, clock=time.time):
        self.path = None if path is None else Path(path)
        self._clock = clock
        self._items = []
        if self.path is not None and self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    self._items.append(Object3D(**json.loads(line)))
                except (ValueError, TypeError):
                    continue  # a line that is not an object is left out, not fatal

    def add(self, label, x, y, z, width_m, height_m, range_m, photo=""):
        """Keep one sighting. Returns the object it became part of (new, or the nearest of the same label)."""
        now = self._clock()
        near = [i for i, item in enumerate(self._items)
                if item.label == label and (item.x - x) ** 2 + (item.y - y) ** 2 <= MERGE_M ** 2]
        if not near:
            kept = Object3D(label, x, y, z, width_m, height_m, range_m, photo, first_seen=now, last_seen=now)
            self._items.append(kept)
        else:
            index = min(near, key=lambda i: (self._items[i].x - x) ** 2 + (self._items[i].y - y) ** 2)
            old = self._items[index]
            n = old.sightings

            def mean(before, new):
                return (before * n + new) / (n + 1)

            kept = replace(old, x=mean(old.x, x), y=mean(old.y, y), z=mean(old.z, z),
                           width_m=mean(old.width_m, width_m), height_m=mean(old.height_m, height_m),
                           range_m=range_m, photo=photo or old.photo, last_seen=now, sightings=n + 1)
            self._items[index] = kept
        self._save()
        return kept

    def objects(self, label=None):
        """Every object, or those of one label, oldest first."""
        return [item for item in self._items if label is None or item.label == label]

    def _save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text("".join(json.dumps(asdict(item)) + "\n" for item in self._items), encoding="utf-8")
        os.replace(temp, self.path)
