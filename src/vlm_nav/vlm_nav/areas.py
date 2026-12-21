"""No-go and slow areas of the warehouse (plan task 30-Z).

The areas are rectangles in the map frame, listed in zones.yaml under `areas`. Two things use them:
- the software checks (this module): a stop or goal inside a keep-out area is refused with WAYPOINT_IN_KEEP_OUT before
  anything is sent to Nav2;
- the Nav2 costmap filters: `write_masks` draws the same rectangles into mask images for the keepout and speed filters,
  so the planner routes around a keep-out area and the controller slows in a slow area.
One file feeds both, so they cannot disagree.
"""
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vlm_nav.controllers import cruise_speed

CORNERS = ("x_min", "x_max", "y_min", "y_max")
MAX_SLOW_MPS = 0.25  # the envelope's top speed: a slow area that allows more would do nothing
CM_PER_M = 100


class AreaError(ValueError):
    """The areas in zones.yaml are not usable."""


@dataclass(frozen=True)
class Area:
    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    limit_mps: float = None  # slow areas only

    def contains(self, x, y):
        return self.x_min <= x <= self.x_max and self.y_min <= y <= self.y_max


@dataclass(frozen=True)
class Areas:
    keepout: tuple = ()
    slow: tuple = ()

    def keepout_at(self, x, y):
        """The name of the keep-out area that holds the point, or None."""
        for area in self.keepout:
            if area.contains(x, y):
                return area.name
        return None

    def limit_at(self, x, y):
        """The lowest speed limit (m/s) of the slow areas that hold the point, or None."""
        limits = [area.limit_mps for area in self.slow if area.contains(x, y)]
        return min(limits) if limits else None


def _area(name, data, slow):
    expected = set(CORNERS) | ({"limit_mps"} if slow else set())
    if not isinstance(name, str) or not name.strip():
        raise AreaError("an area needs a name")
    if not isinstance(data, dict) or set(data) != expected:
        raise AreaError(f"area {name!r} must have exactly {sorted(expected)}")
    for key, value in data.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise AreaError(f"area {name!r}: {key} must be a number")
    if not data["x_min"] < data["x_max"] or not data["y_min"] < data["y_max"]:
        raise AreaError(f"area {name!r}: each minimum must be below its maximum")
    limit = None
    if slow:
        limit = float(data["limit_mps"])
        if not 0.0 < limit <= MAX_SLOW_MPS:
            raise AreaError(f"area {name!r}: limit_mps is {limit}; it must be above 0 and at most {MAX_SLOW_MPS}")
    return Area(name, *(float(data[key]) for key in CORNERS), limit_mps=limit)


def load_areas(section):
    """Areas from the `areas` section of zones.yaml (None or empty: no areas). Unknown keys are refused."""
    if not section:
        return Areas()
    if not isinstance(section, dict) or not set(section) <= {"keepout", "slow"}:
        raise AreaError("areas may hold only keepout and slow")
    groups = {}
    for kind in ("keepout", "slow"):
        entries = section.get(kind) or {}
        if not isinstance(entries, dict):
            raise AreaError(f"areas.{kind} must map a name to its rectangle")
        groups[kind] = tuple(_area(name, data, slow=kind == "slow") for name, data in entries.items())
    return Areas(**groups)


def read_areas(path):
    """Areas from a zones.yaml file."""
    import yaml

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return load_areas(data.get("areas"))


def _mask(members, width, height, resolution, origin, outside, inside_of):
    """Rows of pixel values, top row first (image order): `inside_of(hits)` where rectangles hold the cell."""
    xs = origin[0] + (np.arange(width) + 0.5) * resolution
    ys = origin[1] + (height - 1 - np.arange(height) + 0.5) * resolution
    image = np.full((height, width), outside, dtype=np.uint8)
    # Later (lower) values win where areas overlap, so the lowest speed limit rules; keep-out values are all equal.
    for area in sorted(members, key=lambda item: -(item.limit_mps or 0.0)):
        rows = np.nonzero((ys >= area.y_min) & (ys <= area.y_max))[0]
        cols = np.nonzero((xs >= area.x_min) & (xs <= area.x_max))[0]
        if rows.size and cols.size:
            image[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1] = inside_of([area])
    return image


def _write_pgm(path, image):
    height, width = image.shape
    with open(path, "wb") as out:
        out.write(f"P5\n{width} {height}\n255\n".encode("ascii"))
        out.write(image.tobytes())


def speed_pixel(limit_mps):
    """The pixel of a speed mask for a limit: centimetres per second, so the filter reads it with a 0.01 multiplier."""
    pixel = round(limit_mps * CM_PER_M)
    return pixel if pixel > 0 else 1  # never 0: that would read as no limit


def _lowest_limit(hits):
    return speed_pixel(min(area.limit_mps for area in hits))


def write_masks(areas, directory, width, height, resolution, origin, cruise_mps):
    """Write the keep-out and speed masks and their map-server files into `directory`.

    Returns {"keepout": yaml_path or None, "speed": yaml_path or None}; a filter with no area gets no mask.
    Keep-out: a black (occupied) pixel inside each area, white outside. Speed: read raw, the pixel is the limit in cm/s
    (the controller's cruise speed outside every slow area). An absolute limit sets the controller's top speed, so
    outside the areas, and in an area that allows more, the pixel is the cruise speed: the filter never speeds up.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    made = {"keepout": None, "speed": None}
    cruise_pixel = speed_pixel(cruise_mps)
    kinds = (
        ("keepout", areas.keepout, 255, lambda hits: 0, "trinary"),
        ("speed", areas.slow, cruise_pixel, lambda hits: min(_lowest_limit(hits), cruise_pixel), "raw"),
    )
    for kind, members, outside, inside_of, mode in kinds:
        if not members:
            continue
        image = directory / f"{kind}_mask.pgm"
        _write_pgm(image, _mask(members, width, height, resolution, origin, outside, inside_of))
        yaml_file = directory / f"{kind}_mask.yaml"
        yaml_file.write_text(
            f"image: {image.name}\nmode: {mode}\nresolution: {resolution}\n"
            f"origin: [{origin[0]}, {origin[1]}, 0.0]\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.25\n",
            encoding="utf-8",
        )
        made[kind] = str(yaml_file)
    return made


def map_geometry(yaml_path):
    """(width, height, resolution, origin) of a map_server map: the masks use the same grid as the map."""
    import yaml

    info = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8"))
    tokens = []
    with open(Path(yaml_path).parent / info["image"], "rb") as image:
        while len(tokens) < 3:  # P5, width, height; comments start with #
            line = image.readline().split(b"#")[0].split()
            tokens.extend(line)
    origin = (float(info["origin"][0]), float(info["origin"][1]))
    return int(tokens[1]), int(tokens[2]), float(info["resolution"]), origin


FILTER_TOPICS = {  # filter -> (mask topic, info topic, filter type of nav2_msgs/CostmapFilterInfo)
    "keepout": ("/keepout_mask", "/costmap_filter_info_keepout", 0),
    "speed": ("/speed_mask", "/costmap_filter_info_speed", 2),  # 2: the limit is absolute, in m/s
}
FILTER_MULTIPLIER = {"keepout": 1.0, "speed": 0.01}  # speed: the mask holds cm/s


def filter_servers(made):
    """(node name, package, executable, parameters) of the map and info servers of the filters that have a mask."""
    nodes = []
    for kind, yaml_file in made.items():
        if yaml_file is None:
            continue
        mask_topic, info_topic, filter_type = FILTER_TOPICS[kind]
        nodes.append((f"{kind}_mask_server", "nav2_map_server", "map_server",
                      {"yaml_filename": yaml_file, "topic_name": mask_topic, "frame_id": "map"}))
        nodes.append((f"{kind}_filter_info_server", "nav2_map_server", "costmap_filter_info_server",
                      {"type": filter_type, "filter_info_topic": info_topic, "mask_topic": mask_topic,
                       "base": 0.0, "multiplier": FILTER_MULTIPLIER[kind]}))
    return nodes


def add_filters(config, made):
    """Add the keepout and speed filter plugins to a Nav2 parameter dict (a copy is returned).

    Keep-out goes in both costmaps, so the planner routes around it and the controller does not cut across it;
    the speed filter goes in the local costmap, which tells the controller. Filters come last in the plugin list.
    """
    import copy

    config = copy.deepcopy(config)
    costmaps = {"global_costmap": ["keepout"], "local_costmap": ["keepout", "speed"]}
    for costmap, kinds in costmaps.items():
        params = config[costmap][costmap]["ros__parameters"]
        for kind in kinds:
            if made.get(kind) is None:
                continue
            name = f"{kind}_filter"
            params["plugins"] = list(params["plugins"]) + [name]
            plugin = "KeepoutFilter" if kind == "keepout" else "SpeedFilter"
            params[name] = {"plugin": f"nav2_costmap_2d::{plugin}", "enabled": True,
                            "filter_info_topic": FILTER_TOPICS[kind][1]}
            if kind == "speed":
                params[name]["speed_limit_topic"] = "/speed_limit"
    return config


def cruise_mps(config):
    """The controller's cruise speed (m/s) from a Nav2 parameter dict."""
    return cruise_speed(config["controller_server"]["ros__parameters"]["FollowPath"])
