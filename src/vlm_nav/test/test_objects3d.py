"""Plan 10.2: detections kept as 3D objects in the map frame."""
import json
import math
import threading
import urllib.request

import pytest
from werkzeug.serving import make_server

from vlm_nav.agent_bridge import create_bridge
from vlm_nav.objects3d import MERGE_M, Object3D, ObjectMap, box_size_m


def add(objects, label="red chair", x=-1.0, y=4.5, z=0.6, w=0.5, h=0.9, rng=3.0, photo="a.png"):
    return objects.add(label, x, y, z, width_m=w, height_m=h, range_m=rng, photo=photo)


def test_the_box_size_is_the_pinhole_size_at_the_depth():
    width, height = box_size_m((100, 60, 160, 140), range_m=3.0, fx=221.765, fy=221.765)
    assert width == pytest.approx(expected=60 * 3.0 / 221.765, abs=1e-9)
    assert height == pytest.approx(expected=80 * 3.0 / 221.765, abs=1e-9)
    assert box_size_m((160, 140, 100, 60), range_m=3.0, fx=221.765, fy=221.765) == (width, height)  # any corner order


def test_a_new_object_keeps_its_map_position_height_and_size():
    objects = ObjectMap(clock=lambda: 100.0)
    kept = add(objects)
    assert (kept.label, kept.x, kept.y, kept.z, kept.sightings) == ("red chair", -1.0, 4.5, 0.6, 1)
    assert (kept.first_seen, kept.last_seen, kept.range_m) == (100.0, 100.0, 3.0)
    assert objects.objects() == [kept]


def test_sightings_of_one_object_are_averaged_not_replaced():
    objects = ObjectMap()
    add(objects, x=-1.0, y=4.5, z=0.5, w=0.4)
    merged = add(objects, x=-0.8, y=4.7, z=0.7, w=0.6, rng=2.0, photo="b.png")
    assert len(objects.objects()) == 1
    assert (merged.x, merged.y, merged.z, merged.width_m) == pytest.approx((-0.9, 4.6, 0.6, 0.5))
    assert (merged.sightings, merged.range_m, merged.photo) == (2, 2.0, "b.png")


def test_a_sighting_beyond_the_merge_distance_is_another_object():
    objects = ObjectMap()
    add(objects, x=0.0, y=0.0)
    add(objects, x=MERGE_M + 0.01, y=0.0)
    assert len(objects.objects()) == 2
    add(objects, x=MERGE_M - 0.01, y=0.0)  # nearest is the first: it joins that one
    assert sorted(item.sightings for item in objects.objects()) == [1, 2]


def test_another_label_at_the_same_place_is_another_object():
    objects = ObjectMap()
    add(objects, label="red chair")
    add(objects, label="blue barrel")
    assert [item.label for item in objects.objects()] == ["red chair", "blue barrel"]
    assert [item.label for item in objects.objects("blue barrel")] == ["blue barrel"]


def test_the_map_is_written_atomically_and_survives_a_restart(tmp_path):
    path = tmp_path / "objects3d.jsonl"
    objects = ObjectMap(path)
    add(objects)
    add(objects, label="blue barrel", x=0.4, y=-1.85, z=0.5)
    assert not (tmp_path / "objects3d.jsonl.tmp").exists()
    assert [json.loads(line)["label"] for line in path.read_text().splitlines()] == ["red chair", "blue barrel"]
    again = ObjectMap(path)
    assert again.objects() == objects.objects()
    add(again)  # a seen object keeps counting after the restart
    assert again.objects("red chair")[0].sightings == 2


def test_a_damaged_line_is_left_out_and_the_rest_is_read(tmp_path):
    path = tmp_path / "objects3d.jsonl"
    good = Object3D(label="red chair", x=1.0, y=2.0, z=0.5, width_m=0.5, height_m=0.9, range_m=3.0, photo="a.png",
                    first_seen=1.0, last_seen=1.0)
    path.write_text("not json\n" + json.dumps(good.__dict__) + "\n" + '{"label": "x"}\n', encoding="utf-8")
    assert ObjectMap(path).objects() == [good]


def test_the_position_error_of_an_average_shrinks_with_sightings():
    """A noisy depth value counts for less as the object is seen again (the 3D map is not just the last sighting)."""
    objects = ObjectMap()
    for dz in (0.2, -0.2, 0.2, -0.2):
        merged = add(objects, z=0.6 + dz)
    assert math.isclose(merged.z, b=0.6, abs_tol=1e-9) and merged.sightings == 4


class RobotWithObjects:
    def __init__(self):
        self.object_map = ObjectMap()

    def objects(self, label=None):
        return [item.__dict__ for item in self.object_map.objects(label)]


@pytest.fixture()
def served():
    robot = RobotWithObjects()
    add(robot.object_map)
    add(robot.object_map, label="blue barrel", x=0.4, y=-1.85, z=0.5)
    app = create_bridge(robot, "test-token-0123456789", zones={"home dock": (0.0, 0.0)})
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def get(url, token="test-token-0123456789"):
    request = urllib.request.Request(url, headers={"X-Agent-Token": token})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def test_the_bridge_lists_the_objects_and_filters_by_label(served):
    every = get(served + "/objects")["objects"]
    assert [o["label"] for o in every] == ["red chair", "blue barrel"] and every[0]["z"] == 0.6
    assert [o["label"] for o in get(served + "/objects?label=blue%20barrel")["objects"]] == ["blue barrel"]


def test_the_object_list_needs_the_token(served):
    with pytest.raises(urllib.error.HTTPError) as refused:
        get(served + "/objects", token="wrong")
    assert refused.value.code in (401, 403)
