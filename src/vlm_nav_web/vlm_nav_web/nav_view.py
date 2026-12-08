"""Nav2 layers for the dashboard: costmaps, lidar scan, footprint and particles, in the map frame.

Plain numpy, no ROS imports, so the geometry and the colouring can be tested without a robot.
"""
import base64
import json
import math

import numpy as np

SCAN_POINTS = 360
MERGE_RADIUS_M = 0.5  # marks of one label this close are drawn as one object
PARTICLES = 200
DEPTH_NEAR_M = 0.15  # the same limits as the navigator uses for a usable depth (perception.project_box)
DEPTH_FAR_M = 8.0
INVALID_BGR = (255, 0, 255)  # magenta: no usable depth at this pixel
LETHAL = 100
INSCRIBED = 99


def yaw_of(q):
    """Heading in radians from a quaternion."""
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def compose(parent, child):
    """The 2D pose `child`, given in the frame `parent` (x, y, yaw), expressed in the parent's reference frame."""
    px, py, pyaw = parent
    x, y, yaw = child
    cos, sin = math.cos(pyaw), math.sin(pyaw)
    return (px + cos * x - sin * y, py + sin * x + cos * y, pyaw + yaw)


def transform_points(frame, points):
    """Points (N, 2) given in the frame `frame` (x, y, yaw), as [x, y] pairs in the reference frame."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    x, y, yaw = frame
    cos, sin = math.cos(yaw), math.sin(yaw)
    out_x = x + cos * points[:, 0] - sin * points[:, 1]
    out_y = y + sin * points[:, 0] + cos * points[:, 1]
    return np.round(np.column_stack((out_x, out_y)), decimals=3).tolist()


def scan_points(ranges, angle_min, angle_increment, range_min, range_max, limit=SCAN_POINTS):
    """Lidar returns as points in the sensor frame. Readings outside the sensor limits are dropped."""
    ranges = np.asarray(ranges, dtype=float)
    angles = angle_min + angle_increment * np.arange(ranges.size)
    valid = np.isfinite(ranges) & (ranges >= range_min) & (ranges <= range_max)
    ranges, angles = ranges[valid], angles[valid]
    step = max(1, math.ceil(ranges.size / limit))
    ranges, angles = ranges[::step], angles[::step]
    return np.column_stack((ranges * np.cos(angles), ranges * np.sin(angles)))


def costmap_colours(grid):
    """BGRA image of a costmap, north up, in the manner of RViz: free and unknown clear, cost blue to red,
    inscribed cyan, lethal magenta."""
    grid = np.asarray(grid, dtype=np.int16)
    image = np.zeros(grid.shape + (4,), dtype=np.uint8)
    cost = (grid > 0) & (grid < INSCRIBED)
    share = grid[cost] / INSCRIBED
    image[cost] = np.column_stack((255 * (1 - share), np.zeros_like(share), 255 * share, np.full_like(share, 110)))
    image[grid == INSCRIBED] = (255, 255, 0, 170)
    image[grid >= LETHAL] = (255, 0, 255, 200)
    return np.flipud(image)


def merge_marks(marks, radius=MERGE_RADIUS_M):
    """One entry per object on the map: marks of the same label within `radius` of the group's median.

    The position is the median of the measurements. The score and its colour are those of the best-scored
    mark; `confirmed` is true when any mark was confirmed. Marks without a position are left out.
    """
    groups = []
    for mark in marks:
        if mark.get('x') is None or mark.get('y') is None:
            continue
        for group in groups:
            if group['label'] == mark['label'] and math.dist((group['x'], group['y']), (mark['x'], mark['y'])) <= radius:
                break
        else:
            group = {'label': mark['label'], 'marks': []}
            groups.append(group)
        group['marks'].append(mark)
        group['x'] = float(np.median([m['x'] for m in group['marks']]))
        group['y'] = float(np.median([m['y'] for m in group['marks']]))
    merged = []
    for group in groups:
        best = max(group['marks'], key=lambda m: -1.0 if m.get('score') is None else m['score'])
        alike = max(group['marks'], key=lambda m: -1.0 if m.get('similarity') is None else m['similarity'])
        merged.append({'similarity': alike.get('similarity'), 'similarity_band': alike.get('similarity_band', 'grey'),
                       'label': group['label'], 'x': round(group['x'], 3), 'y': round(group['y'], 3),
                       'count': len(group['marks']), 'score': best.get('score'), 'band': best.get('band', 'grey'),
                       'confirmed': any(m.get('status') == 'confirmed' for m in group['marks'])})
    return merged


class Detections:
    """The last candidate boxes the model marked, newest last. The pictures are kept apart from the records."""

    def __init__(self, limit=60):
        self.limit = limit
        self.items = []
        self.images = {}
        self.count = 0

    def add(self, text, now):
        """Store one message of /vlm_nav/detections. A message that cannot be read is ignored."""
        try:
            mark = json.loads(text)
            if isinstance(mark, dict) and mark.get('clear') is True:
                self.items, self.images = [], {}  # a new mission; numbering goes on, so old pictures are not reused
                return None
            image = base64.b64decode(mark.pop('image'), validate=True)
            mark['box'] = [int(v) for v in mark['box']]
            int(mark['width']), int(mark['height'])
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        self.count += 1
        mark['id'] = self.count
        mark['at'] = now
        self.items.append(mark)
        self.images[self.count] = image
        while len(self.items) > self.limit:
            del self.images[self.items.pop(0)['id']]
        return self.count

    def listing(self, now):
        """The records with their age in seconds."""
        return [{k: v for k, v in mark.items() if k != 'at'} | {'age': round(now - mark['at'])} for mark in self.items]


class Costmap:
    """The latest costmap, patched by its updates. `version` changes whenever the content does."""

    def __init__(self):
        self.grid = None
        self.meta = None
        self.version = 0

    def full(self, data, width, height, resolution, origin, frame):
        self.grid = np.array(data, dtype=np.int16).reshape(height, width)
        self.meta = {'width': width, 'height': height, 'resolution': resolution, 'origin': origin, 'frame': frame}
        self.version += 1

    def update(self, data, x, y, width, height):
        """Patch a rectangle. An update that does not fit the current grid is ignored."""
        if self.grid is None or x < 0 or y < 0:
            return False
        rows, columns = self.grid.shape
        if x + width > columns or y + height > rows or len(data) != width * height:
            return False
        self.grid[y:y + height, x:x + width] = np.array(data, dtype=np.int16).reshape(height, width)
        self.version += 1
        return True


def depth_view(depth_m):
    """BGR picture of a depth image in metres: blue near to red far, magenta where the depth is not usable.

    Not usable means no reading (NaN, infinite, zero or negative) or outside DEPTH_NEAR_M..DEPTH_FAR_M, the same
    limits the navigator applies before it trusts a depth. Returns (picture, share of usable pixels).
    """
    depth = np.asarray(depth_m, dtype=np.float32)
    valid = np.isfinite(depth) & (depth > DEPTH_NEAR_M) & (depth < DEPTH_FAR_M)
    t = np.where(valid, (np.where(valid, depth, DEPTH_NEAR_M) - DEPTH_NEAR_M) / (DEPTH_FAR_M - DEPTH_NEAR_M), 0.0)
    picture = np.zeros(depth.shape + (3,), dtype=np.uint8)
    picture[..., 0] = np.clip(255 * (1.0 - t), 0, 255)  # blue falls with distance
    picture[..., 2] = np.clip(255 * t, 0, 255)  # red rises with distance
    picture[..., 1] = np.clip(255 * (1.0 - np.abs(2.0 * t - 1.0)) * 0.6, 0, 255)
    picture[~valid] = INVALID_BGR
    return picture, float(valid.mean()) if depth.size else 0.0
