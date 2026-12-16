# One-page summary: VLA object finder for TurtleBot 4

**Author:** [your name] · **Repository:** https://github.com/issaiass/Turtlebot4-VLA-Object-Finder · **Status:** simulation only, as of 2026-12-14

## What it is

An operator types or speaks a task such as *"go to the standing person"* or *"find the person sitting, the orange cone
and the green crate, and come home."* A simulated TurtleBot 4 in a Gazebo warehouse looks through its camera. A local
vision-language model (Qwen3-VL 4B instruct, served by Ollama) finds the object. The navigator turns the detection into a map
position using the depth camera. Nav2 plans the route and drives the robot. Everything runs in Docker, with no cloud keys.

The model never outputs a velocity or a trajectory. It returns one JSON action per step, and code checks that action
before anything moves. Nothing was trained or fine-tuned for this project.

## Results (simulation)

| Measure | Result |
|---|---|
| Benchmark, 2026-12-05 | **18 of 18** trials passed: 6 scenarios, 3 trials each. A trial passes when the stored position is within 0.5 m of the truth. Errors 0.00 to 0.47 m. |
| Free-form instructions, 2026-12-07 | **18 of 18** again, on the second attempt. The first run failed on the seated-person scenario; one posture-word fix followed. |
| Depth tools offered and size check on, 2026-12-13 | **16 of 18** trials passed; both failures in one scenario (`yellow-box-far`, 1 of 3), which passed 3 of 3 in a control with both off. The model used no depth tool. Too few trials to attribute the failures. |
| Depth tools on and off, 2026-12-14 | `yellow-box-far`, 10 trials each: **tools off 9 of 10, tools on 3 of 10**. The model used no tool; 7 of 8 failures are a false first sighting of a yellow box 2 m from the start (1 of 10 off, 6 of 10 on). Repeated with the start heading fixed (2026-12-15): off 8 of 10, on 5 of 10; the heading is not the cause. Cause not found; the tools stay off. See [depth_tools.md](depth_tools.md). |
| Voice, relations, rosbag, 2026-12-14 | Spanish and English voice: language right 40 of 40, word error 0 to 5.4%, browser capture exact. Model relations right 84% (left or right) and 77% (nearer or farther), against 95 to 98% from depth and boxes, so relations come from geometry. A second look at refused partly hidden chairs did not help (recall 0.55, one decoy accepted). Depth error replayed from a rosbag equals the live result. See [voice_e2e.md](voice_e2e.md), [relation_accuracy.md](relation_accuracy.md), [rosbag.md](rosbag.md). |
| Earlier, 2026-12-03 | 16 of 18, both failures from the robot getting stuck near an obstacle. Later builds (depth obstacle layer and other changes) passed 18 of 18. |
| Model reply time | 0.30 to 0.34 s mean on the test GPU |
| Stop (drive at 0.2 m/s, 8 trials) | Stop latency 0.43 to 0.54 s; distance covered 0.05 to 0.07 m (simulation) |
| OpenAPI description of the gateway, 2026-12-15 | [openapi.yaml](openapi.yaml) (OpenAPI 3.1) describes all 56 operations of the gateway; a test fails when a route is missing from it or only in it, and checks roles, references, error codes and the statuses of 15 real answers. Not checked with an independent OpenAPI validator. |
| Browser tests of the page, 2026-12-16 | [validation.md](validation.md): 49 Chromium tests of the operator page against the mock robot (48 pass, 1 expected failure); three page findings recorded; the CI job has not run yet |
| Tests | About 950 test functions (1,436 cases with the parametrised ones, 2026-12-15). CI runs lint, unit tests, two full mock missions, C++ costmap tests and benchmark file checks. |
| Depth error against known distances | Square-on within 2 mm to 7 m in simulation (the simulated sensor has no noise); real camera error is not measured. |

## Engineering highlights

- **Clear split of roles.** The model reasons and reads images. Code validates its actions and checks each detection.
  Nav2 controls motion. Every decision and rejection is in the mission log, so a motion can be traced.
- **Human in the loop.** The operator approves each goal and plan before a mission runs. Mid-run corrections also need
  approval and take effect at the next safe point. Stop is available at all times.
- **Manual drive with a deadman.** Hold-to-drive pad or arrow keys, a 0.15 m/s cap, a heartbeat every 0.2 s, and the robot
  stops 0.5 s after the heartbeats end. Forward and reverse are blocked within 0.35 m of an obstacle.
- **Security and privacy.** PIN login with rate limiting, HTTPS, operator and reviewer roles, audit log, and a config
  change log. Faces are blurred in stored photos, and data is deleted after 30 days by default.
- **Observability.** Run index in SQLite, photo search over past sightings (CLIP vectors in Qdrant), per-step tracing,
  a Foxglove reviewer layout, and PDF and email reports sent only after approval.
- **Safety written down, not claimed.** A safety document compares the stop, approval, pause and watchdog functions with
  ISO 3691-4 and ISO 10218 concepts, and lists each gap.

## Stack

ROS 2 Jazzy · Nav2 · Gazebo Harmonic · TurtleBot 4 simulator · Python (Flask, pytest) · C++ (Nav2 costmap plugin) ·
Ollama · Qwen3-VL 4B instruct · CLIP · Qdrant · Whisper (speech input) · Docker Compose · GitHub Actions

## Limits, stated first

- **Simulation only.** Nothing has run on a physical robot. The project is not certified and not safety-rated. Its Stop
  is software, not an emergency stop that removes power.
- **Small sample.** Three trials per scenario do not give a success rate. Some passes are close to the 0.5 m limit.
- **Variable times.** Across trials, mission times ranged from about 1 to 17 minutes. Within one scenario they varied
  widely (blue barrel: 61 to 392 s). Time depends on how soon the model sees the object.
- **Model errors.** The model can misidentify an object. The checks reduce false detections; they do not remove them.
- **Not yet tested.** Real Spanish speech with recorded transcripts and timings (the owner reported that voice worked on a
  phone), manual drive on the real robot, and the depth-based obstacle stop on the real robot.

## Next steps

1. A recorded run on a physical TurtleBot 4, or a written test plan for one.
2. Confidence intervals and more trials for the benchmark.
3. Finish one pending item, for example using the stored landmarks in missions (task 29-M.4), so that moved objects are remembered.
