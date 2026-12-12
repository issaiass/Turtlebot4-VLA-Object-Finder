"""Keep-out and slow areas (plan 30-Z): the rules, the refusal before a goal is sent, and the Nav2 masks."""
from pathlib import Path

import numpy as np
import pytest
import yaml

from vlm_nav.areas import AreaError, Areas, load_areas, read_areas, speed_pixel, write_masks
from vlm_nav.plan import OccupancyView, check_keepout, validate_route, validate_stop
from vlm_nav.reasons import WAYPOINT_IN_KEEP_OUT, RejectedInput

ZONES_FILE = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "zones.yaml"
KEEPOUT = {"mouth": {"x_min": 0.0, "x_max": 2.0, "y_min": 0.0, "y_max": 1.0}}
SLOW = {"lane": {"x_min": 0.0, "x_max": 2.0, "y_min": 1.0, "y_max": 3.0, "limit_mps": 0.15}}


def areas():
    return load_areas({"keepout": KEEPOUT, "slow": SLOW})


class Stop:
    def __init__(self, x, y):
        self.x, self.y, self.yaw = x, y, 0.0


def open_view():
    return OccupancyView(np.zeros(100 * 100), width=100, height=100, resolution=0.1, origin_x=0.0, origin_y=0.0)


def test_no_areas_section_means_no_areas():
    assert load_areas(None) == Areas() and Areas().keepout_at(x=1.0, y=1.0) is None


def test_a_point_in_a_keepout_area_is_named_and_one_outside_is_not():
    found = areas()
    assert found.keepout_at(x=1.0, y=0.5) == "mouth" and found.keepout_at(x=1.0, y=2.0) is None


def test_the_lowest_limit_of_the_slow_areas_that_hold_a_point_rules():
    tight = {"x_min": 0.0, "x_max": 1.0, "y_min": 1.0, "y_max": 2.0, "limit_mps": 0.05}
    both = load_areas({"slow": {**SLOW, "tight": tight}})
    assert both.limit_at(x=0.5, y=1.5) == 0.05 and both.limit_at(x=1.5, y=2.5) == 0.15
    assert both.limit_at(x=5.0, y=5.0) is None


@pytest.mark.parametrize("section", [
    {"nogo": {}},
    {"keepout": {"a": {"x_min": 0.0, "x_max": 1.0, "y_min": 0.0}}},
    {"keepout": {"a": {"x_min": 1.0, "x_max": 0.0, "y_min": 0.0, "y_max": 1.0}}},
    {"keepout": {"a": {"x_min": 0.0, "x_max": 1.0, "y_min": 0.0, "y_max": 1.0, "limit_mps": 0.1}}},
    {"slow": {"a": {"x_min": 0.0, "x_max": 1.0, "y_min": 0.0, "y_max": 1.0, "limit_mps": 0.0}}},
    {"slow": {"a": {"x_min": 0.0, "x_max": 1.0, "y_min": 0.0, "y_max": 1.0, "limit_mps": 0.5}}},
    {"slow": {"a": {"x_min": 0.0, "x_max": 1.0, "y_min": 0.0, "y_max": 1.0}}},
    {"keepout": {"a": {"x_min": "0", "x_max": 1.0, "y_min": 0.0, "y_max": 1.0}}},
])
def test_a_wrong_area_is_refused(section):
    with pytest.raises(AreaError):
        load_areas(section)


def test_a_stop_in_a_keepout_area_is_refused_with_its_reason():
    with pytest.raises(RejectedInput) as refused:
        validate_stop(Stop(x=1.0, y=0.5), open_view(), clearance=0.1, areas=areas())
    assert refused.value.code == WAYPOINT_IN_KEEP_OUT and "mouth" in refused.value.message
    validate_stop(Stop(x=1.0, y=2.0), open_view(), clearance=0.1, areas=areas())  # a slow area is allowed


def test_a_route_with_one_stop_in_a_keepout_area_is_refused_before_any_leg_is_planned():
    legs = []

    def reachable(previous, stop):
        legs.append(stop)
        return True

    with pytest.raises(RejectedInput) as refused:
        validate_route([Stop(x=1.0, y=2.0), Stop(x=1.0, y=0.5)], open_view(), clearance=0.1, start=None,
                       reachable=reachable, areas=areas())
    assert refused.value.code == WAYPOINT_IN_KEEP_OUT and legs == []


def test_without_areas_nothing_is_refused():
    check_keepout(x=1.0, y=0.5, areas=None)
    check_keepout(x=1.0, y=0.5, areas=Areas())


def test_the_masks_draw_the_same_rectangles(tmp_path):
    made = write_masks(areas(), tmp_path, width=40, height=40, resolution=0.1, origin=(0.0, 0.0), cruise_mps=0.2)
    keep = np.frombuffer(Path(tmp_path / "keepout_mask.pgm").read_bytes()[-1600:], dtype=np.uint8).reshape((40, 40))
    speed = np.frombuffer(Path(tmp_path / "speed_mask.pgm").read_bytes()[-1600:], dtype=np.uint8).reshape((40, 40))
    # Image row 0 is the top (largest y). A cell at (1.0, 0.5): column 10, row 40 - 1 - 5 = 34.
    assert keep[34, 10] == 0 and keep[10, 10] == 255 and keep[34, 30] == 255
    # A cell at (1.0, 2.0): column 10, row 19, in the slow lane: 0.15 m/s is 15 cm/s; outside, the cruise speed 20.
    assert speed[19, 10] == speed_pixel(0.15) == 15 and speed[19, 30] == 20
    info = yaml.safe_load(Path(made["speed"]).read_text())
    assert info["mode"] == "raw" and info["resolution"] == 0.1 and Path(made["keepout"]).is_file()


def test_a_filter_without_an_area_gets_no_mask(tmp_path):
    made = write_masks(Areas(), tmp_path, width=4, height=4, resolution=0.1, origin=(0.0, 0.0), cruise_mps=0.2)
    assert made == {"keepout": None, "speed": None} and not list(tmp_path.iterdir())


def test_the_zones_file_of_the_robot_has_the_approved_areas():
    found = read_areas(ZONES_FILE)
    assert [area.name for area in found.keepout] == ["aisle B mouth"]
    assert found.limit_at(x=2.0, y=-10.0) == 0.15 and found.keepout_at(x=2.0, y=-5.0) == "aisle B mouth"
    assert found.keepout_at(x=-3.0, y=-1.0) is None  # the dock and the crossing are free
    assert found.keepout_at(x=1.0, y=0.0) is None


def test_the_map_geometry_is_read_from_the_map_files(tmp_path):
    (tmp_path / "m.pgm").write_bytes(b"P5\n# made by a test\n30 20\n255\n" + bytes(600))
    (tmp_path / "m.yaml").write_text("image: m.pgm\nresolution: 0.05\norigin: [-1.0, -2.0, 0.0]\n")
    from vlm_nav.areas import map_geometry

    assert map_geometry(tmp_path / "m.yaml") == (30, 20, 0.05, (-1.0, -2.0))


def test_the_filters_are_added_last_to_the_costmaps_and_only_for_masks_that_exist():
    from vlm_nav.areas import add_filters

    def costmap():
        return {"ros__parameters": {"plugins": ["static_layer", "inflation_layer"]}}

    config = {"global_costmap": {"global_costmap": costmap()}, "local_costmap": {"local_costmap": costmap()}}
    both = add_filters(config, {"keepout": "k.yaml", "speed": "s.yaml"})
    assert both["global_costmap"]["global_costmap"]["ros__parameters"]["plugins"] == [
        "static_layer", "inflation_layer", "keepout_filter"]
    local = both["local_costmap"]["local_costmap"]["ros__parameters"]
    assert local["plugins"][-2:] == ["keepout_filter", "speed_filter"]
    assert local["speed_filter"]["speed_limit_topic"] == "/speed_limit"
    untouched = config["global_costmap"]["global_costmap"]["ros__parameters"]["plugins"]
    assert untouched == ["static_layer", "inflation_layer"]
    only_keepout = add_filters(config, {"keepout": "k.yaml", "speed": None})
    assert "speed_filter" not in only_keepout["local_costmap"]["local_costmap"]["ros__parameters"]


def test_each_mask_gets_a_map_server_and_an_info_server_of_its_filter_type():
    from vlm_nav.areas import filter_servers

    nodes = {name: params for name, _package, _exe, params in filter_servers({"keepout": "k.yaml", "speed": "s.yaml"})}
    assert nodes["keepout_mask_server"]["topic_name"] == "/keepout_mask"
    assert nodes["keepout_filter_info_server"]["type"] == 0 and nodes["speed_filter_info_server"]["type"] == 2
    assert nodes["speed_filter_info_server"]["multiplier"] == 0.01  # the speed mask holds cm/s
    assert nodes["speed_filter_info_server"]["mask_topic"] == "/speed_mask"
    assert filter_servers({"keepout": None, "speed": None}) == []


def test_a_slow_area_that_allows_more_than_the_cruise_speed_never_speeds_the_robot_up(tmp_path):
    from vlm_nav.areas import cruise_mps

    fast = {"fast": {"x_min": 0.0, "x_max": 2.0, "y_min": 0.0, "y_max": 2.0, "limit_mps": 0.25}}
    write_masks(load_areas({"slow": fast}), tmp_path, width=40, height=40, resolution=0.1, origin=(0.0, 0.0),
                cruise_mps=0.2)
    speed = np.frombuffer((tmp_path / "speed_mask.pgm").read_bytes()[-1600:], dtype=np.uint8)
    assert speed.max() == 20
    config = {"controller_server": {"ros__parameters": {"FollowPath": {"desired_linear_vel": 0.2}}}}
    assert cruise_mps(config) == 0.2
