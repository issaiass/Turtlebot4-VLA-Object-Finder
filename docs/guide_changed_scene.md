# Changing the scene: objects, zones, map

Checked 2026-12-07 (plan section 36, tasks 36-E.1 and 36-E.2). A new set of zones and objects needs new data files. It
needs no change in the Python code under `src/vlm_nav`. Two limits are at the end.

## 1. Objects in the simulated warehouse

Objects are listed in a YAML file in `src/vlm_nav_sim/config/`:

```yaml
objects:
  - {model: heldout/toolbox, x: 5.0, y: 3.0, yaw: 0.0}   # a path under worlds/ without .sdf; map metres; radians
```

- `objects.yaml` is the default scene (the six objects of `benchmark/scenarios.yaml`).
- The two AprilTag boards of plan 33-K are not in this file: they come from `config/tags.yaml` (launch argument `tags:=`, empty for none), which the position correction reads too (docs/tag_localization.md). Moving a board means changing that file only.
- `objects_heldout.yaml` adds the twelve held-out objects and decoys (`benchmark/scenarios_heldout.yaml`).
- `objects_scene2.yaml` is a second world used by the second-scene test.
- Pick a file with `SCENE_OBJECTS=objects_heldout.yaml docker compose ... up -d` (the compose file passes it as the launch
  argument `objects:=`). A bare name is looked up in `config/`; an absolute path is used as it is. The launch stops with an
  error naming the file when a model is missing.
- A new model is an SDF file under `src/vlm_nav_sim/worlds/` with collision geometry (the lidar and the costmap see it).
  `scripts/dev/make_heldout_models.py` writes the held-out ones from boxes, cylinders and spheres. Models taken from
  elsewhere need a licence check first.
- The image has to be rebuilt after a change (`docker compose ... build application`): the files are copied into it.
  Recreating the simulation puts the robot back at its start.

## 2. Zones (the named places a mission may use)

Edit `src/vlm_nav_bringup/config/zones.yaml`: a name with `x`, `y`, `yaw` in the map frame. Choose open floor that Nav2 can
reach; check it on the map.

- The model prompt, the goal check and the page follow the list. The prompt's examples use the first and the last zone.
- `envelope.yaml` lists the zones the agent may be sent to; every name there must be in `zones.yaml`, or the agent does not
  start. Change both files together. The area limits (`area:`) are the edges of the map; widen them for a larger map.
- A sentence says "come home" for the zone whose name has one of: home, dock, start, origin, base (and casa, inicio, origen).
  Without such a zone, "come home" gives no trip (the goal reading leaves it out and says so); name the zone instead.
- A zone is a place to go to after the objects are found. A mission still needs an object to find.

## 3. The map

The Nav2 map for the warehouse is generated when the image is built. A different warehouse needs a new map: start the stack
with `MAPPING=true` (slam_toolbox), drive the robot around, and save the map where the image build takes it from; then
rebuild. Zones are checked against that map. A new world also needs its own `area:` in the envelope.

## 4. Checking a change without the robot

1. `PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest -q src/vlm_nav/test/test_second_scene.py` checks that the zone,
   envelope and objects files are consistent (it reads `benchmark/scene2/` and every `objects*.yaml`).
2. Write sentences for the scene in a JSON file like `benchmark/sentences_scene2.json` (with its own `zones` list) and run
   `scripts/dev/sentence_baseline.py --sentences <file>`. The model must be running.
3. With the robot: the benchmark scenarios (`scripts/runtime/benchmark_live.py --scenarios <file>`) need the truth positions
   of the new objects.

## Limits

- `vlm_nav.robot_agent`'s command-line mode (`--trials`) and `scripts/runtime/run_gateway.py`'s mock mode still name
  "home dock" and "central crossing". Neither is used in the product path.
- A zone named as a place to look ("check aisle 3 for the red chair", with aisle 3 a zone) becomes a trip after the find, not
  a search in that place.
- The zone poses in `benchmark/scene2/zones.yaml` were not driven by the robot.
