# Camera calibration and mount check at start (plan 34-C)

The depth pipeline places obstacles and sightings using two things it has to take on trust: the camera's intrinsics
and the transform from the robot's base to the camera. If either is wrong, the robot puts obstacles and objects in the
wrong place without any error. This check is made once at start, and a camera that fails it is not used for depth.

## What is checked

Four questions, all asked and all reported. The reason code is the first that fails, in this order.

| Reason code | Question | Compared with | Tolerance |
|---|---|---|---|
| `CAMERA_DATA_MISSING` | Did the camera info, a depth image and the transform arrive within 25 s? | - | - |
| `CAMERA_INTRINSICS_MISMATCH` | Image size, focal lengths, optical centre | `config/camera.yaml` | 2 % of the focal length, 2 px of the centre, size exact |
| `CAMERA_EXTRINSICS_MISMATCH` | The camera to base transform (translation per axis, orientation) | `config/camera.yaml` | 0.02 m per axis, 1 degree |
| `CAMERA_FLOOR_MISMATCH` | The floor in the depth image against the transform | the world: the floor is flat at the base | 0.03 m height at the base, 2 degrees forward and sideways |

The floor test is the one that does not trust a stored copy. It takes the depth points between 0.5 and 3.0 m, puts them in
the base frame with the transform, finds the dominant near-level plane (RANSAC, then least squares on its points) and
reads off how high that plane is at the base and how it slopes. A correct transform puts the floor at height 0 with no
slope. If someone changed the stored mount and the transform together, the first test would pass and this one would not.

If the camera does not see enough floor (a wall in front, fewer than 400 floor points), the floor test is **skipped and
the result says so** (`floor_verified: false`). The check still passes on the other two questions: a transform cannot be
judged from a floor that is not there. The expected values and tolerances are in `src/vlm_nav_bringup/config/camera.yaml`.

## What a failure does

- The navigation launch runs the check once before Nav2 starts (`launch_navigation`, argument `camera_check`, default
  true; skipped when mapping). On a failure the depth layer is left out of both costmaps (`depth_layer.enabled: false`),
  the same way `DEPTH_LAYER=false` does. The lidar layer keeps working, so the robot still drives.
- The agent refuses to place a sighting: `look` raises the reason code (journal: rejected, with the message) before it
  asks the model. No result file (a mock run) means no refusal.
- The result is written to `/tmp/vlm_camera_check.json`, published on the latched topic `/vlm_nav/camera_check`, shown on
  the gateway status (`camera_check`) and kept in the run index (below).
- It does not make the robot "not ready": driving on the lidar is unchanged. The check is made at start only; restart the
  application to check again after fixing the camera.

## Run index (34-C.2)

The gateway keeps each start check as a file in `<store>/camera_checks/` and indexes it in the table `camera_checks`
(time, passed, reason code, floor height, pitch, roll, the list of problems with measured value, expected value and
tolerance). The index is made again from the files by `python3 -m vlm_nav.runindex rebuild`, and
`python3 -m vlm_nav.runindex camera-checks --store DIR` lists them, newest first. A mission does not carry the check; the
time of the check says which missions it covered.

## Fault injection (34-C.3)

The simulator can claim a camera mount the camera does not have: `CAMERA_TF_OFFSET=dx,dy,dz,droll,dpitch,dyaw` (metres and
degrees, in `.env` or the shell) changes the camera joint in the copy of the robot description that robot_state_publisher
publishes, never in Gazebo. Run `python3 scripts/runtime/camera_check_benchmark.py` to see all cases (it recreates the
simulation, the application and the gateway for each one, about 15 minutes).

## Results (2026-12-12, simulation)

Report: `artifacts/benchmark/camera-check-2026-12-12/camera_check.md`.

| Case (transform tree only) | Check | Reason code | First problem | Floor height (m) | Floor pitch / roll (deg) | Depth layers on | In the run index |
|---|---|---|---|---|---|---|---|
| no fault | passed | - | - | 0.0047 | -0.214 / -0.021 | yes | yes |
| mount 1.5 cm too high (inside the tolerance) | passed | - | - | 0.0197 | -0.214 / -0.021 | yes | yes |
| mount 5 cm too high | refused | `CAMERA_EXTRINSICS_MISMATCH` | mount z 0.0495 (tolerance 0.02) | 0.0547 | -0.214 / -0.021 | no | yes |
| mount 5 cm too far forward | refused | `CAMERA_EXTRINSICS_MISMATCH` | mount x 0.0504 (tolerance 0.02) | 0.0048 | -0.214 / -0.021 | no | yes |
| mount tilted 3 degrees (pitch) | refused | `CAMERA_EXTRINSICS_MISMATCH` | mount rotation 3.0 (tolerance 1.0) | 0.0011 | -3.113 / -0.016 | no | yes |
| mount tilted 3 degrees (roll) | refused | `CAMERA_EXTRINSICS_MISMATCH` | mount rotation 3.0 (tolerance 1.0) | 0.0043 | -0.215 / 2.979 | no | yes |

- All six cases gave the intended outcome, and the four refused cases left the depth layer off in both costmaps.
- With the roll fault still active, `POST /look` on the agent bridge answered `CAMERA_EXTRINSICS_MISMATCH: camera check
  failed ... mount rotation is 3.0, expected 0.0 within 1.0 deg off`; after a normal restart the same call was not
  refused.
- The floor fit measures the simulator's floor to 0.005 m and 0.2 degrees of pitch with no fault. The 0.2 degrees of pitch
  and 5 mm of height are what the simulated robot really has at rest, not noise: the check has no noise to be robust to
  in simulation.
- **The floor test sees only height, pitch and roll.** A 5 cm forward shift left the floor height at 0.0048 m: a floor does
  not show a shift along itself, nor a rotation about the vertical. Those two are caught only by the comparison with the
  stored mount (`CAMERA_EXTRINSICS_MISMATCH`), which is why both tests exist. The case where the stored mount and the
  transform drift together is covered by unit tests with synthetic floors (height 5 cm and tilts of 3 degrees are caught
  by the floor test alone), not in the live stack.
- The unit tests (46) render a floor for a known camera pose and also use four recorded simulator frames.

## Defects found on the way

1. `ros2 launch` refuses an empty argument (`camera_tf_offset:=`), and the simulation container crash-looped until the
   default was a zero offset. A unit test now checks that compose passes a non-empty default.
2. The report node died on the `--ros-args` that launch adds to its command line (the parser was strict); the check
   itself had run. A test now covers that command line.
3. My benchmark runner queried the run index without the ROS overlay sourced, which returned nothing, and showed every
   case as not indexed although the gateway had kept every check file.

## Limits

- **Simulation only.** The tolerances are chosen, not measured on a robot. A real depth camera has noise, a real
  floor is not flat, and the tolerances need reviewing with a recording (plan 10.5).
- **Checked once at start.** A mount that moves while the robot runs is not noticed.
- **The expected values are the simulated OAK-D's** (320 x 240, fx 221.765). Another camera needs its own `camera.yaml`.
- A wall in view at start skips the floor test (the result says so); only a recorded flag shows it.
- The agent is told by a file in the application container; a restart of the application makes a new check.
- Not shown in the web UI beyond the status API; the status bar does not display it.
