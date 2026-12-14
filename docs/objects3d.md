# Detections as 3D objects in the map frame

Every confirmed sighting is kept as an object with a position in the map frame, a height and a size, not only as an
(x, y) point. The robot's `look` step already turned the depth value at the box into a camera point and moved it to the
map with TF; this keeps that point's height as well, adds the box size at that depth, and saves the result.

## What is stored (`vlm_nav/objects3d.py`)

| Field | Meaning |
|---|---|
| `label`, `photo` | what was seen and the annotated photo of the last sighting |
| `x`, `y`, `z` | map position of the visible surface point under the box centre; `z` is the height above the map floor |
| `width_m`, `height_m` | the 2D box scaled to metres at that depth (pinhole model, `box_size_m`) |
| `range_m` | camera distance at the last sighting |
| `sightings`, `first_seen`, `last_seen` | how many sightings were merged and when |

Sightings of one label within 0.5 m on the floor plane (`MERGE_M`, chosen, not measured) are one object. The object
keeps the mean of its sightings, so one noisy depth value counts for less each time it is seen again. The file is
`objects3d.jsonl` in the agent photo folder (`/ws/agent_photos`), one object per line, written whole and atomically,
and it follows the same retention days as the photos. It holds numbers and labels, no images.

`GET /objects` on the agent bridge (token required) returns the list; `?label=red%20chair` keeps one label.
`look` results now also carry `z`, `width_m` and `height_m`.

## What it is not

- The box size is the size of the 2D box, so a chair seen at an angle shows its diagonal; it is not a fitted 3D box.
- `z` is the height of the surface point at the box centre, not the top of the object.
- Nothing yet uses the map to plan or to decide "found"; that is 10.4. The landmark store (`semantic_map.md`) is separate.

## Checked in simulation (2026-12-13)

Red chair (true centre (-1.0, 4.5)). From (-0.86, 1.89) facing it, one `look`: object at (-1.07, 4.46), 0.08 m from the
truth, `z` 0.43 m, box 0.76 m wide and 1.13 m tall at 2.57 m (the chair's backrest is about 1.09 m high, its seat
0.55 m wide, turned 0.6 rad, so the width is the diagonal). A second look from (1.0, 2.5) found nothing, so merging was
checked by unit tests only (`test_objects3d.py`, 10 tests), not live.
