# Position correction from AprilTag markers (plan 33-K)

Tags at known places in the warehouse give the robot a second way to know where it is. When the camera sees one, the
robot's pose in the map follows from where the tag is and how the camera sees it. If that differs from the AMCL pose
by more than the noise of both, the tag's pose is sent to AMCL as a new initial pose, and the correction is recorded.
Status: simulation only, tested with the robot standing still (see Limits).

## Parts

| Part | Where | What it does |
|---|---|---|
| Tag boards | `src/vlm_nav_sim/worlds/tags/`, made by `scripts/dev/make_tag_models.py` | One thin board per tag36h11 id, 0.5 m black square with one module of white margin, centre 0.35 m above the ground, collision geometry so the lidar sees it |
| Known places | `src/vlm_nav_sim/config/tags.yaml` | id, x, y, yaw of the face, height. Read by the simulation launch (`tags:=` argument, empty for none) and by the localizer, so the two cannot disagree |
| Detector | `apriltag_ros` (apt, in the image) | Finds the tags in `/camera/color/image_raw` and publishes a transform camera to `tag36h11:<id>` and `/detections` |
| Localizer | `src/vlm_nav/vlm_nav/tag_localizer.py`, node `tag_localizer` | Turns each sighting into a pose in the map, decides, corrects, records |
| Launch | `navigation.launch.py`, argument `apriltag` (default true) | Starts the detector and the localizer when not mapping |

Tags in the default scene: id 0 at (-0.8, -1.0), face toward -x, 2.2 m ahead of the dock; id 1 at (-6.0, -10.0), face
toward +y, 2.0 m beyond the aisle A stop.

## How a sighting becomes a correction

1. The detector's transform gives the tag frame in the robot's base frame at the image time. The tag's place in the map
   is known, so the robot's pose is `map_to_tag * inverse(base_to_tag)`, taken as x, y, heading (the robot is planar).
   The tag frame of apriltag_ros has z out of the tag toward the viewer, y down and x to the viewer's left. This was
   measured on the simulated tags, and a unit test pins it to a real sighting.
2. It is compared with the AMCL pose at the same image time (the transform tree, not the latest pose).
3. The decision, in this order:

| Outcome | When | Recorded |
|---|---|---|
| rejected | unknown id; farther than 2.5 m; detection margin under 40; differs from AMCL by more than 1.5 m or 0.8 rad (more likely a wrong tag position than a wrong pose) | yes, with the reason |
| agrees | differs by under 0.20 m and 0.10 rad | counted only |
| settling | would correct, but a correction was sent under 3 s ago | counted only |
| corrected | differs by 0.20 m or 0.10 rad or more | yes, with both poses, the error and the range |

4. A correction goes to `/initialpose` (map frame, spread 0.10 m and 0.05 rad). Because the robot may have moved since
   the image, the map to odom correction at the image time is applied to the odometry pose now.
5. Every correction and rejection is one JSON line on `/vlm_nav/tag_correction` and in `/tmp/tag_corrections.jsonl`
   (parameter `log_file`) inside the application container. Parameter `log_all` records every sighting.

The 0.20 m threshold comes from a measurement (`scripts/dev/tag_motion_probe.py` and `tag_motion_score.py`, 28
sightings, robot driving and turning): the tag-derived pose was off the true pose by 0.055 m on average and up to 0.15 m,
AMCL's by 0.06 m on average and up to 0.13 m. A difference of 0.10 m is inside that noise. The sightings while moving
were not worse than AMCL, so there is no speed limit on corrections.

## Results (2026-12-12, simulation)

Report: `artifacts/benchmark/tag-correction-2026-12-12/tag_correction.md`. The robot stood still. A wrong pose (0.44 to 0.60 m
and up to 0.3 rad from the truth) was given to AMCL on `/initialpose`; the error is against Gazebo's true pose of the
robot.

| Stop | Drift (m, m, rad) | AMCL error then (m) | Seconds to under 0.25 m | Final error (m) |
|---|---|---|---|---|
| dock, tag 0 | (0.5, 0.3, 0.2) | 0.58 | 1.2 | 0.026 |
| dock, tag 0 | (-0.4, 0.2, -0.15) | 0.44 | 1.3 | 0.015 |
| dock, tag 0 | (0.0, -0.6, 0.3) | 0.59 | 1.3 | 0.031 |
| aisle A stop, tag 1 | (0.5, 0.3, 0.2) | 0.58 | 1.2 | 0.100 |
| aisle A stop, tag 1 | (-0.4, 0.2, -0.15) | 0.45 | 1.2 | 0.097 |
| aisle A stop, tag 1 | (0.0, -0.6, 0.3) | 0.60 | 1.6 | 0.124 |

- **6 of 6 corrected to under the 0.25 m goal tolerance**, median 1.24 s, longest 1.62 s, final heading error at most 0.06 rad.
- **Control:** with the localizer stopped (SIGSTOP) the wrong pose stayed over the tolerance in 6 of 6 runs after 5 s.
  A robot that does not move gives AMCL nothing to correct itself with, so this is what the tags add.
- The final error at tag 1 (0.10 to 0.12 m) is larger than at tag 0 and larger than an earlier run of the same test
  (0.04 to 0.06 m at tag 1). A single sighting carries up to 0.15 m of noise, so expect final errors of this size.

## Defects found on the way

1. **Most sightings were dropped.** The localizer waited for the tag's transform inside its callback, on the thread that
   receives transforms, so the wait could not end. 367 of the first sightings failed with "extrapolation into the future",
   and corrections took 2 to 12 s depending on the load. The listener now has its own thread, and sightings whose
   transforms are not there yet are retried for 1.5 s. Corrections now take about 1.5 s: the camera runs at 2 Hz.
2. My first drive test faced tag 1 the wrong way (goal heading east) and stopped at the edge of the 2.5 m range limit.

## Limits

- **Tested standing still.** The drift was given and corrected with the robot at rest. Sightings while driving were scored
  for error only (28 sightings, most of them while turning at the dock), not as a drifted-pose correction.
- **Simulation only.** Real printed tags, lighting, camera calibration, motion blur, mounting accuracy and
  the survey of the tag positions are untested. The tag places in `tags.yaml` are believed exactly; a wrong place
  makes the robot worse. The rule that rejects a difference over 1.5 m limits the damage, it does not remove it.
- **Short range.** The camera is 320 x 240 pixels and a tag is read to 2.5 m. A robot far from every tag gets no help.
- **The scene changed.** The two boards are obstacles in the default scene. The lidar and costmaps see them, the saved
  map does not. Benchmarks recorded before 2026-12-12 were measured without them.
- **Not visible to the operator.** Corrections are on a topic and in a file in the container (lost when the container is
  recreated); the gateway does not show them and the localization health of 30-L does not use them.
- A correction re-initialises AMCL's particles around the new pose; Nav2 replans from it.
- AMCL and the tag detector are both needed; with the detector off (`apriltag:=false`) the robot behaves as before.

## Run it

```bash
python3 scripts/runtime/tag_benchmark.py --out artifacts/benchmark/tag-correction-2026-12-12   # moves the robot; needs the stack up, robot at the dock
python3 scripts/runtime/tag_benchmark.py --rescore --out ...                                    # score the last recording again
```

The position needs confirming at the gateway afterwards (`POST /api/position/confirm`).
