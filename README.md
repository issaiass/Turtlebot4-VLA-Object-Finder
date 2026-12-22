# VLA (VLM + AI Agent) object finder for TurtleBot 4

<p align="center">
  <a href="https://github.com/issaiass/Turtlebot4-VLA-Object-Finder/actions/workflows/ci.yml"><img src="https://github.com/issaiass/Turtlebot4-VLA-Object-Finder/actions/workflows/ci.yml/badge.svg?branch=main" alt="ci"></a>
</p>

**A robot that takes plain-language missions, using a local vision-language model, ROS 2 and Nav2, fully in Docker.**

Type an instruction such as **"go to the standing person"** in a browser. The
simulated TurtleBot 4 looks through its camera, a vision-language model
(Qwen3-VL 4B instruct, served by Ollama) finds the object, and Nav2 drives the robot to it.
Everything runs in Docker. You do not install ROS 2 or Gazebo on your PC.

> **Simulation only, not certified.** Nothing here has run on a physical robot, and no part of it is a safety-rated
> function or conforms to any safety standard. Do not use it to protect people. See [docs/safety.md](docs/safety.md).

<p align="center">
  <img src="docs/media/demo.gif" alt="A recorded mission in simulation: the Nav2 map and the robot camera while the agent finds a seated person, an orange cone and a green crate, then drives home">
</p>

**Benchmark in simulation: 18 of 18 trials passed** (2026-12-05, 6 scenarios, 3 trials each, on a local GPU), and
**18 of 18 again on 2026-12-07 after free-form instructions were added, on the second attempt after one fix**.
**The same 18 trials on the current code (2026-12-21) passed 11 of 18**: the cause is not settled, see
[the run of 2026-12-21](#run-of-2026-12-21-the-18-trials-on-the-current-code-11-of-18) and
[details and limits](#benchmark-results).

*One recorded run in simulation (2026-12-04), "find the person sitting, the orange cone and the green crate, and come
home": all three stored within 0.4 m of the truth, finished in 15 minutes, shown about 39 times faster. It is a single
run, not a success rate; the measured results are under [Benchmark results](#benchmark-results). Recorded with
`scripts/runtime/record_demo.py`.*

<p align="center">
  <img src="docs/media/web_ui.jpg" alt="Browser UI during a search: robot camera, instruction, progress and the VLM&#x27;s scene description">
</p>

*The browser during a search: camera view, instruction, progress, and the model's description of the scene.*

<p align="center">
  <img src="docs/figures/architecture.svg" alt="Architecture: browser, application container, simulation container, Ollama container">
</p>

For the design, interfaces, and the list of open items, read
[ARCHITECTURE.md](ARCHITECTURE.md). For measured timings and memory, read
[docs/validation.md](docs/validation.md).

## Not a VLA model: a vision-language model inside an AI agent

The folder is called `turtlebot4_vla_object_finder` because the system takes **vision** and **language** in and
produces robot **action**. It does **not** contain a Vision-Language-Action (VLA) model. No network here maps
camera images to motor commands, trajectories, or joint targets, and there is no learned System 1 / System 2 pair.
It is a general vision-language model (VLM) used as one component of an agent, with ordinary robotics software
doing the motion. Nothing was trained or fine-tuned for this project.

### How the two designs differ

| | VLA model (end to end, or dual system) | This project |
|---|---|---|
| What outputs motion | A learned policy outputs actions. In dual-system designs a slower reasoning model (System 2) guides a fast action model (System 1). | Nav2 plans and controls the motion. The VLM never outputs a velocity or a trajectory. |
| Link between reasoning and motion | Learned, internal to the model or between the two models | Explicit and readable: one JSON action per step, checked by code before anything runs |
| Training | Needs robot demonstration or simulation data | None: an off-the-shelf instruct VLM (`qwen3-vl:4b-instruct` on Ollama) |
| Why a motion happened | Hard to trace inside the network | Every decision, refusal, and reason is in the mission event log |
| Changing a behaviour | Usually retraining or more data | Change a prompt, a rule, or a parameter, then test it |
| Typical weakness | Opaque failures; data hungry | Hand-written rules cover only what was anticipated; slow searches |

Nav2's controller does run fast while the model answers slowly, but that is **not** a System 1 in the VLA sense:
it is a classical planner and controller that knows nothing about the image or the instruction.

### What the model does, and what code does

One model serves every request below. It is called with a separate, narrow question each time.

| Job | Done by | Notes |
|---|---|---|
| Read the instruction into targets and final actions | **VLM** (text) | `agent_goal.py`; the answer is validated, and you approve the goal before it runs. A posture word ("sitting", "standing") is added to what the robot looks for, as the 2026-12-07 benchmark showed it must be |
| Choose the next agent action | **VLM** (text) | `agent_actions.py`: only `look`, `search_step`, `goto_zone`, `goto_landmark`, `rotate`, `remember`, `ask_user`, `finish`, `stop`. The prompt includes a hint derived from the mission state, so the choice is strongly guided. |
| Find the target in a frame (bounding box) | **VLM** (image) | `perception.py` |
| Describe the cropped box without being told the target | **VLM** (image) | Avoids leading questions |
| Decide whether the description is the target | **Code**, helped by the VLM | Word rules for known classes, colours, and posture; a text comparison for other names; a similarity rating of 0.8 or more can approve a refusal, within limits |
| Class score shown on the box | **VLM** (image) | Does not approve a detection; it can trigger a second, better look |
| Turn the box into a map position | **Code** | Depth camera and transforms |
| Believe a sighting | **Code** | A gateway mission stores one confirmed sighting within 4 m. An experimental setting, `AGENT_TWO_SIGHTINGS=1` in `.env`, instead requires two agreeing sightings from places at least 1.5 m apart, from within 2 m, and drives to get the second one. It is off by default because it was much slower and less reliable in trials. |
| Choose where to search next | **Code** | Free viewpoints on the map; the model only picks the strategy |
| Turn, move closer, look from the side, step back | **Code** | Fixed rules with per-mission allowances |
| Plan and drive | **Nav2** | Costmaps, planner, controller |
| Limits and stop | **Code and you** | 40 steps and 40 minutes per mission, repeated-action refusal, Stop at any time |

### One agent step

```text
mission state ──▶ VLM: "which single action next?" ──▶ JSON {"action": ..., "args": ...}
                                                          │
                              code validates it ◀─────────┘   rejected ──▶ reason returned to the model
                                      │ accepted
                                      ▼
            look: VLM detects and describes ──▶ code checks identity, depth, and agreement
            move: Nav2 plans and drives
                                      │
                                      ▼
                       outcome recorded ──▶ next step, until finish, ask the operator, stop, or budget
```

The Navigator tab is simpler still: it runs a fixed search-and-approach sequence for one
instruction, without the model choosing actions. The agent loop (`agent_loop.py`) runs for missions created
in the gateway: from its web page, and through the agent API (`/api/agent/missions`) as the benchmark does.
Where no agent is connected (mock mode), the page creates fixed-route missions instead.

### What follows from this design

- The benchmark results below measure this whole pipeline. They say nothing about how a VLA policy would do.
- A wrong answer from the model can still cause a wrong result, for example a similar box stored as the target.
  The checks reduce that risk; they do not remove it.
- Most mission time is spent driving and looking from many headings. A model reply takes about 0.3 s on the test
  GPU, while far searches take more than 20 minutes.
- Comparing a VLA policy against this pipeline on the same scenarios is listed as an undecided option in
  [docs/plan.md](docs/plan.md). It has not been built or measured.

## At a glance

| | |
|---|---|
| **What it does** | You type or speak an instruction. A simulated TurtleBot 4 searches a Gazebo warehouse, a local vision-language model finds the object, and Nav2 drives the robot to it. |
| **Runs on** | Docker only. Host needs Linux, Docker Compose v2, and an NVIDIA GPU (or the CPU profile). |
| **Models** | Qwen3-VL instruct (`qwen3-vl:4b-instruct`) served by Ollama. Local only, no cloud keys. |
| **Interfaces** | One operator page on the mission gateway (PIN login, HTTPS, port 8443 at your LAN address) with four tabs: Mission, Navigator, Reports, Photos. Port 8000 stays on localhost, serves robot data to the gateway and redirects a browser to the Navigator tab. |

### Status of each part

| Part | Status | Evidence |
|---|---|---|
| Single instruction to the robot (navigator and search) | Validated in simulation, recorded 2026-10-04 | [docs/validation.md](docs/validation.md) |
| Changing the scene (objects, zones, map) | Guide checked 2026-12-07 | [docs/guide_changed_scene.md](docs/guide_changed_scene.md) |
| Detection box convention (0–1000 coordinates) | Measured on the pinned container, 2026-11-26 | [docs/validation.md](docs/validation.md) |
| Mission assistant: HTTPS login, plan, approve, run in simulation, PDF | Verified in the container on 2026-11-26 (both stops reached, photos saved, PDF written). Label defaults are a known defect. | [section 7](#7-test-the-mission-assistant), [docs/validation.md](docs/validation.md) |
| Email report (Gmail, port 465) | Test email delivered on 2026-11-26; a mission report was sent once after approval (plan section 17) | [section 7](#7-test-the-mission-assistant) |
| Agent: find, store, and return in simulation | Agent runs through the gateway; live red-chair run ended 0.3 m from the true position (2026-11-28). Trial set: 4 of 5 within 0.5 m on 2026-11-29. Benchmark on 2026-12-05 (scenarios version 2): 18 of 18 trials passed (see [Benchmark results](#benchmark-results)). | [docs/plan.md](docs/plan.md) section 17, [docs/validation.md](docs/validation.md) |
| Voice input and spoken replies | Spanish and English end to end on 2026-12-14: 40 synthetic clips, language right 40 of 40, word error 0 to 5.4%; through the gateway 20 of 20; browser capture with a fake microphone exact; 5.5 GiB of GPU memory with the vision model and speech together. The owner then tried the voice steps on a phone and reported that they worked (no transcripts or timings recorded). | [docs/voice_e2e.md](docs/voice_e2e.md) |
| Flow graph, handoff and replay (Mission tab) | Simulation, 2026-12-14: node shapes as well as colour, Approve and Deny beside the graph, and a replay of stored missions that matches the live list event for event. Checked on a mock robot in a browser and on a real simulator mission; the owner reported it worked on a phone (no details recorded). | [docs/flow_view.md](docs/flow_view.md) |
| Rosbag of the camera, recorded and replayed | Simulation, 2026-12-14: a bag of the simulated OAK-D at known distances, depth error and the camera check measured from the file alone. How to record on a real OAK-D is written, not run (no camera here). | [docs/rosbag.md](docs/rosbag.md) |
| Agent memory (landmarks, photos, notes) | Landmarks (exact pose, photo and SHA-256, used by `remember` and `goto_landmark` and in the report) and photo memory (CLIP vectors in a local Qdrant, the `search` service) are built and in use. Operator notes through Mem0 are only a configuration check; nothing runs them, because no embedding model is approved. | [docs/spikes.md](docs/spikes.md), `src/vlm_nav/vlm_nav/memory.py` |
| Run index (SQLite: missions, stops, photos, detections, landmarks) | Built; recording since 2026-12-05 (see [Search past runs](#search-past-runs)) | [docs/plan.md](docs/plan.md) section 20 |
| Index rebuild command (regenerates the index from the mission files; never changes a file) | Built (`rebuild`, see [Search past runs](#search-past-runs)) | [docs/plan.md](docs/plan.md) section 20.11 |
| Photo and mission search (command line, and the **Photos** tab behind the PIN, read-only) | Built; search quality measured on 18 queries over 233 simulator photos | [docs/plan.md](docs/plan.md) section 21, [docs/validation.md](docs/validation.md) |
| Single tabbed operator page (Mission, Navigator, Reports, Photos), status bar, read-only map in the Mission tab, navigator through the gateway, past detections, depth overlay, report preview, Space and Escape keys | Built and checked in a browser (mock gateway, and the live gateway for the tabs, the camera, the readiness list and the depth overlay) on 2026-12-07; not tried on a phone or with real detections in the strip. The Photos tab shows each result's verdict, reason, mission, report and SHA-256 (checked on the live gateway on 2026-12-07). The mid-run correction card (propose, Approve, Deny) is built; on the live simulator an approved `goto_zone` (2026-12-07) and `return_home` (2026-12-08) ran at the next safe point, after the action in flight. | [docs/plan.md](docs/plan.md) section 24, [docs/validation.md](docs/validation.md) |
| Free-form instructions and any object ("find the person sitting", "the box next to the shelf") | Built; 18 of 18 on the benchmark on 2026-12-07, second attempt after a posture fix | [docs/plan.md](docs/plan.md) section 36, [docs/validation.md](docs/validation.md) |
| Mid-run correction with approval ("go to the dock", "go home", "skip stop 2") | Built. The operator's words become one typed proposal by fixed rules; nothing moves until Approve; an approved change runs at the next safe point (after the action in flight, never by cancelling it) through the same checks as a model action, and expires after 5 minutes. Stop keeps it for Resume. Live on the simulator: `goto_zone` (2026-12-07) and `return_home` (2026-12-08, one earlier run failed in Nav2 and was reported correctly). Not tried on the real robot or a phone; spoken corrections (22-H.7) are optional and not built. | [docs/correction_design.md](docs/correction_design.md), [docs/plan.md](docs/plan.md) section 22, [docs/validation.md](docs/validation.md) |
| Manual takeover with a deadman ("Drive by hand" card) | Built: *Take over* pauses the mission and stops the robot; a hold-to-drive pad or the arrow keys send a heartbeat every 0.2 s; the robot stops by itself 0.5 s after the heartbeats stop; 0.15 m/s and 0.5 rad/s caps; forward or reverse blocked within 0.35 m on the lidar or the depth layer; operator role only; start and end audited. Tested with mock robots and in a browser (closing the page mid-hold stopped it). Driven on the simulator on 2026-12-08 (0.15 m/s held; speed zero about 1 s after the page was closed mid-hold). **Not driven on the real robot; the lidar block was not triggered live.** | [docs/manual_drive_design.md](docs/manual_drive_design.md) |
| Privacy of camera data | Built: faces are blurred in photos on the Photos page and in new reports (the operator can fetch an original; a reviewer cannot); `RETENTION_DAYS` (default 30) deletes old photos, reports, journals and records. Frontal-face detector only; recall on real faces not measured; 9 percent of simulator photos get a needless blur. | [docs/privacy.md](docs/privacy.md) |
| Tracing | Built: a span for each agent step, model answer, tool action and changing gateway request, written to `traces/<mission>.jsonl` and readable at `GET /api/missions/<id>/trace`; no prompt text or secret in spans. Tested on the mock world; no real mission traced yet; no OpenTelemetry exporter. | [docs/tracing_design.md](docs/tracing_design.md) |
| Update, rollback and config-change log | Built: `scripts/runtime/update_images.sh` keeps the images before a build and rolls back (tried on the gateway); `config.jsonl` records every setting and `.env` change with old and new value, secrets only as `[secret]`. Images can be signed and checked at start with `scripts/runtime/start_verified.sh` (2026-12-08); plain `docker compose up` does not check. | [docs/update_path.md](docs/update_path.md) |
| Safety statement | Written: simulation only, not certified; how Stop, pause, approval, manual drive and the watchdogs compare with ISO 3691-4 and ISO 10218 concepts, and every gap. Not reviewed by a safety engineer. | [docs/safety.md](docs/safety.md) |
| Foxglove reviewer layout | Built, off by default: read-only bridge on 127.0.0.1 and a saved layout. Opened in Foxglove Studio on 2026-12-12 with live camera, map, costmaps and pose: [screenshot](docs/images/foxglove_reviewer_layout.png). A 90-second GIF of a recorded mission played in it is shown below (2026-12-14). | [docs/foxglove.md](docs/foxglove.md) |
| Navigation practices (keep-out and slow areas, localization health, moving obstacle, project behaviour tree, parameter sweep) | Done in simulation 2026-12-10 to 2026-12-12; the sweep ran 63 live drives and the Nav2 baseline held (inflation 0.3 m failed on open floor) | [docs/navigation_sweep.md](docs/navigation_sweep.md), [docs/keepout_and_slow_areas.md](docs/keepout_and_slow_areas.md), [docs/moving_obstacle.md](docs/moving_obstacle.md), [docs/behavior_tree.md](docs/behavior_tree.md) |
| Localization practices (EKF fusion of odometry, IMU and AMCL; AprilTag pose correction) | Done in simulation 2026-12-12. The EKF is scored against the true pose and is not used by Nav2; a tag sighting corrected 6 of 6 injected drifts (median 1.24 s, within 0.124 m), stationary robot only | [docs/ekf_fusion.md](docs/ekf_fusion.md), [docs/tag_localization.md](docs/tag_localization.md) |
| Trajectory error (ATE and RPE against the true pose) | Simulation, 2026-12-14: SLAM and AMCL compared on nine drives; loop closing on versus off compared | [docs/trajectory_error.md](docs/trajectory_error.md) |
| Perception practices (camera check at start, confidence calibration, open-vocabulary detector comparison, synthetic partly hidden chairs) | Done in simulation 2026-12-12 and 2026-12-13; measured results in [Perception measurements](#perception-measurements) | [docs/camera_check.md](docs/camera_check.md), [docs/confidence_calibration.md](docs/confidence_calibration.md), [docs/open_vocabulary.md](docs/open_vocabulary.md), [docs/synthetic_occlusion.md](docs/synthetic_occlusion.md) |
| Recorded runs (one MCAP file per agent run: camera colour and depth, odometry, pose, TF, map, plan; its SHA-256 in the run index) | Built and run in simulation (2026-12-13: a 33 s mission gave 17.4 MiB, all topics present, hash verified; 2026-12-14: a 443 s mission with recording on at the 2 GiB limit peaked at 1.12 GiB and gave 238.7 MB). Opened in Foxglove Studio on 2026-12-14 and it plays (a 385 s mission, 213 MB); the steps are in the Foxglove guide. Frames are not blurred in it; deleted with the other data after `RETENTION_DAYS`. | [docs/run_recording.md](docs/run_recording.md), [docs/foxglove.md](docs/foxglove.md) |
| Depth tools for the agent (distance ahead, clearance, 3D objects), a size check before found, a depth-based side view | Simulation, 2026-12-13: 56 of 56 clearance answers and every distance (within 2 mm) matched the truth. The tools are off until the envelope lists them and the size check is off unless `DEPTH_SIZE_CHECK=1`; benchmark with the tools offered and the check on: 16 of 18 trials passed (the earlier run was 18 of 18), the model used no tool, and both failures are in one scenario, and a control with the tools off passed 3 of 3 there (too few trials to attribute them). | [docs/depth_tools.md](docs/depth_tools.md) |
| Depth error against known distances (panel at 0.3 to 7 m) | Simulation, 2026-12-13: square-on within 2 mm to 7 m and no noise between frames, since the simulated sensor is exact; slanted surfaces read short by the agent's nearest-20% rule. Real error needs the camera. | [docs/depth_accuracy.md](docs/depth_accuracy.md) |
| Detections as 3D objects (map position, height, size) | `GET /objects` on the agent bridge. One live look put the red chair 0.08 m from the truth (2026-12-13); repeated sightings are merged and checked by tests only. | [docs/objects3d.md](docs/objects3d.md) |
| Landmarks that remember and can move (sightings, last seen, moved flag with both positions) | Built and unit-tested 2026-12-13. No mission uses the landmark store yet, so it was not run in the simulator. | [docs/semantic_map.md](docs/semantic_map.md) |
| Test record (what was tested, where, run id, result) | A table in `docs/validation.md`, made from the result files: 60 rows, all simulation or mock; no run on the physical robot or the real camera (the real OAK-D recording is optional) | [docs/validation.md](docs/validation.md) |
| Base identification | Done in simulation: no speed cap up to 0.5 m/s and 2.0 rad/s; acceleration limit 0.4 m/s^2 and 0.6 rad/s^2 in the positive direction only; the envelope now holds the acceleration limits and Nav2's smoother was lowered to match. One run each; not hardware. | [docs/identification.md](docs/identification.md) |
| Mission journal in the index (every event and rejection, searchable) | Proposed, optional; not started | [docs/plan.md](docs/plan.md) section 23.1 |
| Position view (map of stops, landmarks, and path per mission) | Proposed, optional; not started | [docs/plan.md](docs/plan.md) section 23.2 |

<p align="center">
  <img src="docs/images/foxglove_reviewer_layout.png" alt="Foxglove Studio showing the reviewer layout on the running simulation" width="800"><br>
  <em>Foxglove Studio running the reviewer layout on the live simulation: camera, map with costmaps, and robot pose.</em>
</p>

<p align="center">
  <img src="docs/media/foxglove_mission_demo.gif" alt="Foxglove Studio playing back a recorded mission: depth and colour camera, topic list, message panels and the map" width="800"><br>
  <em>A recorded mission (find the blue barrel, 385 s, 213 MB MCAP) played back in Foxglove Studio, shown in 90 s (sped up about 1.5 times, 1.2 MB, 2 frames a second): camera colour and depth, the nine recorded topics, pose and plan messages, and the map.</em>
</p>

### Benchmark results

The CI badge at the top covers lint, unit tests, two whole missions on a mock warehouse with a scripted model
(gateway, agent bridge, agent loop, report), the C++ tests of `vlm_nav_costmap`, and the benchmark file checks. The simulation benchmark below runs on a
local GPU machine, not in CI.

Run of 2026-12-05 through the gateway on the robot software of commit `f1314af`, 3 trials per scenario
(`benchmark/scenarios.yaml` version 2), one session: **18 of 18 trials passed.** A trial passes when the stored position
is within 0.5 m of the truth. Report:
[benchmark-live-final.md](artifacts/benchmark/safety-final/benchmark-live-final.md).

| Scenario | Passed | Median time | Position error (m) | Model reply (mean) |
|---|---|---|---|---|
| blue-barrel-near | 3 of 3 | 68 s | 0.39, 0.32, 0.32 | 0.31 s |
| woman-sitting-on-chair | 3 of 3 | 673 s | 0.28, 0.32, 0.28 | 0.33 s |
| orange-cone-mid | 3 of 3 | 106 s | 0.32, 0.36, 0.45 | 0.30 s |
| yellow-box-far | 3 of 3 | 844 s | 0.22, 0.32, 0.32 | 0.34 s |
| green-crate-remote | 3 of 3 | 61 s | 0.43, 0.34, 0.47 | 0.31 s |
| red-chair-second-layout | 3 of 3 | 121 s | 0.22, 0.00, 0.28 | 0.34 s |

Limits of this run:

- Three trials per scenario do not establish a success rate, and some passes are close to the 0.5 m limit
  (green crate, up to 0.47 m).
- Times vary widely between trials of one scenario (blue barrel: 61 to 392 s; yellow box: 612 to 1040 s). They depend
  on how soon the model sees the object.
- Position errors come from coordinates the mission log rounds to 0.1 m, so each is only good to about 0.07 m.
- It does not measure distance to obstacles. The robot did not end any trial stuck, and the back-out never ran.
- Stop, the 3-minute search limit, an operating envelope refusal, and a login older than 30 minutes were not
  exercised. With no failed trial, the failure categories were not used.
- This run stored a single sighting within 4 m, the default.

### Run of 2026-12-21 (the 18 trials on the current code: 11 of 18)

The same six scenarios, 3 trials each, through the gateway on `main` at commit `fea3e0a` (images rebuilt that day, defaults
unchanged), after the changes since 2026-12-07: depth tools, two AprilTag boards in the world, the lidar-versus-map arrival
check, the arrival check of agent missions, Nav2 on the EKF (off), the controller switch (RPP), and the landmark store
(off). **11 of 18 trials passed**, against 18 of 18 on 2026-12-07.

| Scenario | Passed | Median time | Position error (m) |
|---|---|---|---|
| blue-barrel-near | 3 of 3 | 141 s | 0.39, 0.27, 0.32 |
| woman-sitting-on-chair | 3 of 3 | 756 s | 0.28, 0.30, 0.28 |
| orange-cone-mid | **0 of 3** | - | - |
| yellow-box-far | 2 of 3 | 739 s | 0.28, 0.32 |
| green-crate-remote | 2 of 3 | 156 s | 0.40, 0.39 |
| red-chair-second-layout | 1 of 3 | 131 s | 0.22 |

Report and data: [benchmark-live-2026-12-21.md](benchmark/mission-18-2026-12-21/benchmark-live-2026-12-21.md)
(the runner labels the 7 failures `not_found` 4 and `unreachable_target` 3; the journals say more).

- **What the journals show.** In all 7 failed missions a stop ended the mission: after a drive was refused, or once after
  the first look. In 5 of the 7 the refused drive says "the lidar does not match the map at the robot's position"
  (52 to 54% of the scan fits, 55% is the limit): the check of [docs/scan_map_check.md](docs/scan_map_check.md), which
  pauses an agent mission on that answer. At the dock itself, with the robot where the benchmark puts it, the check
  answers 52% against 55%, with and without tag board 0 in the world. The warehouse holds six objects and two tag boards
  that are not on the saved map; that document already listed a place with much that is not on the map as scoring lower.
- **Not shown.** That the check is the whole cause. It was not switched off for a second run (the safety check stayed
  on; running without it needs the owner's approval), so no run says the 18 return with it off. The other two failures
  have no such message: red chair trial 2 was refused with "navigation failed" only, and orange cone trial 3 stopped after
  its first look with no refused drive (a tag correction of 0.29 m had been applied at the start; whether that is related
  was not examined).
- **Not the changes of this week alone.** The last full run was 2026-12-07; the tag boards (2026-12-12), the check
  (2026-12-16 and 2026-12-17) and the rest were never run against all 18. Which change moved the result is not known.
- **A first attempt was stopped and is not in the table.** The first trial (blue barrel) ran 1690 s and found nothing: the
  first look at the dock saw the barrel half behind a shelf post, the identity check called it "a blue vertical panel",
  and the search went to far viewpoints. I stopped that attempt to look at it. The restarted run passed the same scenario
  3 of 3. Evidence: `benchmark/mission-18-2026-12-21/attempt0-aborted/`.
- Three trials per scenario, one machine, one session; with 3 trials a scenario's rate is not a success rate. The
  position errors are within the 0.5 m rule in every trial that stored a target.

### Run of 2026-12-14 (depth tools on and off, 10 trials each)

`yellow-box-far`, 10 trials per setting (docs/depth_tools.md): **tools off 9 of 10, tools on 3 of 10**. The model called no
depth tool in any trial and the size check refused nothing. Seven of the eight failures are one thing: the first look
reports a "yellow box" about 2 m from the start, the robot goes there and stores it (1 of 10 with the tools off, 6 of 10
with them on). Why it is more frequent with the tools on is not known, so the tools stay off and out of the approved
envelope. Results: [tools off](artifacts/benchmark/depth-tools-onoff-off-2026-12-14/),
[tools on](artifacts/benchmark/depth-tools-onoff-on-2026-12-14/).

### Run of 2026-12-15 (depth tools on and off, start heading fixed)

The same comparison with the robot turned to heading 0 after it gets home (`benchmark_live.py --start-heading 0`; the heading
is recorded in every trial), and the same restart before each arm (docs/depth_tools.md). `yellow-box-far`, 10 trials per
setting, through the gateway:

| | Passed | Failures | First look a false "yellow box" |
|---|---|---|---|
| Tools off | **8 of 10** | 2 wrong detections (6.8 and 6.9 m off) | 1 of 10 |
| Tools on, size check on | **5 of 10** | 4 wrong detections (7.8 to 7.9 m off), 1 paused | 3 of 10 |

- This run alone does not separate the settings (p about 0.35). With the first on/off run: off 17 of 20, on 8 of 20, false
  first look 2 of 20 against 9 of 20. The two runs controlled the start differently, so this pooling is rough.
- The start heading is not the cause: the effect stayed with the heading fixed. The model used no depth tool and the size
  check refused nothing, so the tools were not used. The mechanism is not known, and the tools stay off and out of the
  approved envelope.
- Probes without a mission found where false sightings come from: from the start pose, one of eight headings saw a
  yellow box 10 of 10 looks (the others 0 of 10), and 12 of 15 eight-heading sweeps placed one (a carton, yellow shelf
  uprights and a floor stripe look like one to the detector).
- The session was restarted after trial 2 of the on arm; the other 8 trials were run afterwards with the same setting.
  Trials 1 and 2 are in the run log only.

Results: [tools off](artifacts/benchmark/depth-tools-heading-off-2026-12-14/),
[tools on](artifacts/benchmark/depth-tools-heading-on-part2-2026-12-15/),
[probes](artifacts/benchmark/first-look-probe-2026-12-14/).

### Run of 2026-12-13 (depth tools offered, size check on)

The same 18 trials, with the three depth tools listed in the agent's envelope and the size check on (docs/depth_tools.md):
**16 of 18 passed** (position errors 0.10 to 0.42 m). Both failures are in `yellow-box-far`, which passed 1 of 3. The model
used no depth tool and the size check refused nothing, so this shows that offering them did not break the other five
scenarios, not that the tools help. A control of `yellow-box-far` with both off passed 3 of 3; the 10-trial comparison of
2026-12-14 above (9 of 10 off, 3 of 10 on) shows that scenario is worse with the tools on. The run needed the application container at 2 GiB (the earlier 1 GiB limit
got the agent bridge killed, so the default is now 2 GiB) and run recording off. A control trial of `blue-barrel-near` with
everything off also passed (0.27 m). Results:
[all scenarios](artifacts/benchmark/depth-tools-live-2026-12-13/),
[yellow box control](artifacts/benchmark/control-yellow-box-2026-12-14/),
[blue barrel control](artifacts/benchmark/control-2026-12-13/).

| Scenario | Tools offered, size check on | Control, both off |
|---|---|---|
| blue-barrel-near | 3 of 3 | 1 of 1 |
| woman-sitting-on-chair | 3 of 3 | not run |
| orange-cone-mid | 3 of 3 | not run |
| yellow-box-far | 1 of 3 | 3 of 3 |
| green-crate-remote | 3 of 3 | not run |
| red-chair-second-layout | 3 of 3 | not run |

### Run of 2026-12-07 (free-form instructions)

After free-form goals were added (plan section 36), the same 18 trials ran again through the gateway. **The first attempt failed
on the seated-person scenario** (two trials stored "nothing"): the model read "find the person sitting" as the label
"person" plus the word "sitting", and the robot's detection ignored the word, so it stored the standing person. The fix
adds a posture word (sitting, seated, standing, lying) to the query and to the landmark name. After it, **all 18 trials
passed on a second full run** (position errors 0.20 to 0.43 m; times from 31 s to 709 s). The 18 of 18 is therefore the
second attempt, not a clean first run. Other kinds of attribute are not folded into the query. Details and the table are
in [docs/validation.md](docs/validation.md).

### Navigation parameter sweep

Speed, costmap inflation and goal tolerance, one at a time around the Nav2 baseline, 63 live drives on two routes
([report](artifacts/benchmark/nav-sweep-2026-12-12/nav_sweep.md), [findings](docs/navigation_sweep.md)). The baseline
(0.20 m/s, 0.5 m, 0.25 m) succeeded 8 of 8. Inflation 0.3 m failed on open floor (0 of 4); no other setting showed a
consistent problem, and with 4 drives per route a single failure is not a conclusion.

| Setting | Values tried | Succeeded | Median time (s) |
|---|---|---|---|
| Speed (m/s) | 0.10 / 0.15 / **0.20** / 0.25 | 7 of 8 / 8 of 8 / **8 of 8** / 7 of 8 | 65.6 / 53.2 / **41.4** / 37.3 |
| Inflation (m) | 0.3 / **0.5** / 0.7 | 3 of 7 / **8 of 8** / 7 of 8 | 42.3 / **41.4** / 42.7 |
| Goal tolerance (m) | 0.10 / **0.25** / 0.40 | 7 of 8 / **8 of 8** / 8 of 8 | 49.1 / **41.4** / 39.5 |

### Localization error

ATE and RPE against the true pose, simulation ([method and limits](docs/trajectory_error.md)).

**SLAM and AMCL, six drives of 25 and 50 m** (2026-12-14, mean of three runs per route,
[report](artifacts/benchmark/slam-amcl-2026-12-14/slam_amcl.md)):

| Estimate | ATE RMSE (m) | ATE heading RMSE (rad) | RPE RMSE over 1 m (m) |
|---|---|---|---|
| SLAM (`slam_toolbox`) | 0.016 to 0.017 | 0.053 to 0.060 | 0.039 to 0.045 |
| AMCL | 0.069 to 0.074 | 0.020 to 0.021 | 0.067 to 0.071 |
| Wheel odometry | 0.48 (25 m), 0.94 (50 m) | 0.13, 0.24 | 0.042 to 0.044 |

SLAM's walls are a median 0.017 m from the reference map's. Its heading is worse than AMCL's because it publishes no pose
while the robot turns in place.

**Loop closing on and off**, two SLAM instances on the same three 50 m drives (2026-12-15,
[report](artifacts/benchmark/loop-closing-2026-12-15/slam_amcl.md)):

| SLAM | ATE RMSE (m), three runs | Heading RMSE (rad) | RPE over 1 m (m) | Map wall median / 95th pct (m) |
|---|---|---|---|---|
| Loop closing on | 0.016 / 0.017 / 0.019 | 0.056 | 0.040 to 0.042 | 0.016 to 0.018 / 0.070 to 0.079 |
| Loop closing off | 0.030 / 0.021 / 0.022 | 0.055 to 0.056 | 0.040 to 0.043 | 0.017 to 0.025 / 0.071 to 0.099 |

The effect is small: about 7 mm of position error on average, and only run 1 differs clearly (its map without loop
closing has 2803 wall cells against 2215, as doubled walls would give). Whether any loop closed was not logged, so this
is an indication, not proof.

**EKF, on the recordings of 2026-12-12** ([report](artifacts/benchmark/trajectory-error-2026-12-14/trajectory_error.md)):

| Recording | Estimate | ATE RMSE (m) | RPE RMSE over 1 m (m) |
|---|---|---|---|
| Normal drive, 24.2 m | AMCL / EKF / wheel odometry | 0.072 / 0.066 / 0.434 | 0.071 / 0.063 / 0.043 |
| AMCL frozen 3.5 s, three runs | AMCL | 0.114 to 0.142 | 0.192 to 0.265 |
| | EKF | 0.035 to 0.094 | 0.030 to 0.057 |

### Perception measurements

<p align="center">
  <img src="docs/media/rosbag_replay.gif" alt="Replay of a recorded rosbag: colour and depth images of a panel at 0.5 to 7 m, with the true and measured distance" width="480"><br>
  <em>Rosbag replay, sped up (about 12 s for a 90 s recording, 184 KiB): the simulated OAK-D sees a panel at 0.5 to 7 m, square-on and at 30 degrees; the bar shows the true distance and the one measured from the bag alone. Left colour, right depth (0 to 8 m).</em>
</p>

Simulation only; each result and its limits are in the linked document. None of these changed the agent's behaviour
except the camera check.

| Measurement | Result | Details |
|---|---|---|
| Camera and mount check at start (6 cases, transform perturbed in the simulator) | No fault and 1.5 cm passed; 5 cm up, 5 cm forward, 3 degrees pitch and 3 degrees roll were all refused with `CAMERA_EXTRINSICS_MISMATCH`, the depth layer went off in both costmaps and the agent refused a look. Tolerances are chosen, not measured on a robot. | [docs/camera_check.md](docs/camera_check.md), [report](artifacts/benchmark/camera-check-2026-12-12/camera_check.md) |
| Model confidence against truth (26 labelled frames, 78 answers) | The confidence takes three values (0, 0.85, 0.98): 0.98 was right 66% of the time, 0.85 never. Every threshold from 0.01 to 0.85 gives the same decisions, so the 0.75 threshold corresponds to no accuracy level; it was left unchanged. | [docs/confidence_calibration.md](docs/confidence_calibration.md), [report](artifacts/benchmark/confidence-2026-12-12/confidence.md) |
| OWLv2 against the VLM (same 26 frames) | 0.14 s against about 0.24 s per frame, but it passes 11 of 15 empty frames when it keeps every chair (AUC 0.73). Not adopted as a screen: it would make the search slower. | [docs/open_vocabulary.md](docs/open_vocabulary.md) |
| Model latency and memory (RTX 5070) | Detect 0.33 s, identity check 0.18 s, similarity 0.04 s (medians); 4.3 GiB of GPU memory for the model. | [docs/model_latency.md](docs/model_latency.md) |
| Depth error against known distances (panel, 0.3 to 7 m, 3 angles) | Square-on within 2 mm to 7 m, no noise between frames (the simulated sensor is exact); the agent's nearest-20% rule reads short on slanted surfaces; a floor in a centred box is refused at 4 m and more. | [docs/depth_accuracy.md](docs/depth_accuracy.md) |
| Depth tools against known distances | `measure_distance` within 2 mm; all 56 `check_clearance` answers right, including a low box. In a mission the model never called them, and `yellow-box-far` passed 3 of 10 with them on against 9 of 10 off. | [docs/depth_tools.md](docs/depth_tools.md) |
| Depth error from a recorded rosbag (9 distances, 2 angles) | The same as the live measurement: square-on within 2 mm to 7 m; slanted surfaces read short, up to 155 mm at 7 m. The camera check passed from the bag. | [docs/rosbag.md](docs/rosbag.md) |
| Relation accuracy of the vision model (60 scenes) | Which object is left or right: 84% right; nearer or farther: 77% right (chance 50%); the mirrored questions disagree in 19 and 10 scenes of 60. Depth and boxes get 57 and 59 of 60, so the agent does not ask the model for relations. | [docs/relation_accuracy.md](docs/relation_accuracy.md) |
| Second look at a refused partly hidden chair (26 real frames) | Recall unchanged at 0.55, one decoy accepted (precision 1.00 to 0.86). Not adopted. | [docs/synthetic_occlusion.md](docs/synthetic_occlusion.md) |
| Partly hidden chairs: 560 synthetic frames, and the 26 real frames, reported apart | Real: precision 1.00, recall 0.55 (6 of 11), unchanged by any depth-rule threshold. Synthetic: the 0.15 rule keeps wrong placements at 1, against 26 with the rule off. Recall is lost at the identity check, not the depth rule. | [docs/synthetic_occlusion.md](docs/synthetic_occlusion.md), [report](artifacts/benchmark/occlusion-2026-12-13/occlusion.md) |

### Earlier results

- 2026-12-04, commit `656f458`, same scenarios, with the depth obstacle layer on: **18 of 18** in one session
  ([report](artifacts/benchmark/depth-layer-final/benchmark-live-final.md)).
- 2026-12-03, commit `d44a2f6`, same scenarios: **16 of 18** over three sessions
  ([report](artifacts/benchmark/full-v2-2-final/benchmark-live-final.md)). Both failures were the robot getting stuck
  near an obstacle, one of them apparently against the orange cone's base, which is lower than the lidar.
  With only those two trials rerun on a newer build it counted 17 of 18, which is not the score of one build
  ([report](artifacts/benchmark/full-v2-2-reruns-counted/benchmark-live-reruns-counted.md)).
- The `656f458` build differs from the `d44a2f6` one in several changes (depth obstacle layer, seated-person
  perception, jam fixes, longer Nav2 waits), so the improvement is not attributable to any single change.
- Before that: 17 of 18 on version 2 with earlier code (2026-12-03, `artifacts/benchmark/full-v2-1/`), and 16 of 18
  on version 1 (2026-12-02), which had a different second scenario and is not comparable.

## Quick start: run the simulation

Run these from the repository root. Each command says what to expect.

```bash
# 1. Create your settings file once (never commit it)
cp -n .env.example .env                       # then fill in PIN_HASH and LAN_HOST

#    Create the HTTPS certificate in certs/ (needs openssl and LAN_HOST; the gateway refuses to start without it)
bash scripts/runtime/make_certs.sh

# 2. Build the images and download the model (first time only; slow)
bash scripts/runtime/workshop.sh setup gpu            # or: cpu

# 3. Start the simulation, the navigator, and the mission gateway
bash scripts/runtime/workshop.sh start gpu

# 4. Check that the robot is ready (wait for ready=true, idle, stationary)
curl -fsS http://127.0.0.1:8000/status

# 5. Open the pages
#    Mission gateway (PIN login):  https://<LAN_HOST>:8443   (the Navigator tab is https://<LAN_HOST>:8443/#navigator)
#    LAN_HOST is set in .env, e.g. 192.168.1.50. Accept the warning for the self-signed certificate.

# 6. Stop everything when finished
bash scripts/runtime/workshop.sh stop
```

**Where each thing runs:**

| Service | Container | Port | Purpose |
|---|---|---|---|
| `simulation` | Gazebo warehouse, TurtleBot 4 | none | Physics, camera, lidar, odometry |
| `application` | ROS 2 navigator, Nav2, web bridge | 8000 | Single-instruction navigation |
| `gateway` | ROS 2 image, Flask | 8443 (bound to `LAN_HOST`) | Missions, PIN login, reports |
| `inference` | Ollama 0.40.18 | 8081 (localhost) | Vision model |
| `search` (optional) | Python, CLIP, local Qdrant | none (no network) | Photo search over past sightings |

**Network:** ROS 2 and Gazebo traffic stay on this computer (`docker/fastdds_local.xml`, `GZ_IP`). The mission
gateway is the only service meant for the network. External mode is the exception: it joins a robot elsewhere, so
use it on a trusted network only.

**Before you start:** the gateway needs `PIN_HASH` in `.env`, and it exits with a message if it is
missing. Create the hash with `PYTHONPATH=src/vlm_nav python3 -m vlm_nav.auth` (type the PIN, copy the output). Use
`scripts/runtime/check_placeholders.py` to see which settings are still empty.

**Mock mode (no simulator, no model):** see [Other ways to run](#other-ways-to-run).

## Contents

- [Not a VLA model: a vision-language model inside an AI agent](#not-a-vla-model-a-vision-language-model-inside-an-ai-agent)
- [At a glance](#at-a-glance)
- [Quick start: run the simulation](#quick-start-run-the-simulation)
- [What you will reproduce](#what-you-will-reproduce)
- [Architecture diagrams](#architecture-diagrams)
- [1. Prerequisites](#1-prerequisites)
- [2. Set up once](#2-set-up-once)
- [3. Start the simulation](#3-start-the-simulation)
  - [Keep it running](#keep-it-running)
- [4. Give the robot an instruction](#4-give-the-robot-an-instruction)
- [5. Verify the result](#5-verify-the-result)
- [6. Stop](#6-stop)
- [Change the project](#change-the-project)
- [Reproduce the measurements](#reproduce-the-measurements)
- [Other ways to run](#other-ways-to-run)
- [7. Test the mission assistant](#7-test-the-mission-assistant)
- [Test the API (endpoints)](#test-the-api-endpoints)
- [Troubleshooting](#troubleshooting)
- [Repository layout](#repository-layout)
- [Provenance and licence](#provenance-and-licence)

## What you will reproduce

After setup and start, the robot is at its home position (−3, −1) in a warehouse,
facing the standing person near (1, −1).

- **Direct detection.** `go to the standing person` makes the robot approach the
  person and stop about 1 m away.
- **Search.** Turn the robot away first (step 5), then the same instruction makes
  it turn, look around, and move to other viewpoints until it finds the person.

The model can misidentify objects. The software checks each detection before it
sends a goal, which reduces false positives. It does not guarantee accuracy.

## How the application works

You type or speak an instruction, such as **"go to the standing person"**. A TurtleBot 4 in a Gazebo
warehouse looks through its camera. A local vision-language model finds the object in the
image. The navigator turns that finding into a map position, and Nav2 drives the robot there.
The browser shows each step as it happens.

> **Model in use.** The application uses the instruct tag `qwen3-vl:4b-instruct`. It is the default in
> `compose.yaml` and `.env.example`, set by `VLM_MODEL`, and exposed to the code as the alias `vlm`. Its boxes are on a
> 0–1000 scale, and the code parses that scale. The tag `qwen3-vl:latest` is a thinking model: on 2026-11-26 it
> returned no answer, so do not use it for detection. See [docs/plan.md](docs/plan.md) section 6 and
> [docs/validation.md](docs/validation.md). The steps below describe the intended behaviour.

### The parts

| Part | Runs in | Role |
|---|---|---|
| Browser page | `gateway` (port 8443), Navigator tab | Telemetry, readiness lights, Nav2 view with costmaps, scan, path and scored detections, camera with depth overlay, instruction box, Cancel. |
| Web bridge | `application` | Turns each browser request into one ROS action goal and streams progress back. |
| Navigator (`vlm_nav`) | `application` | Checks readiness, captures a synchronised colour and depth frame, asks the model, checks the answer, places the goal, searches. |
| Nav2 | `application` | Plans the route and drives the robot. |
| Inference (`inference`) | Ollama container | Serves the vision model `qwen3-vl:4b-instruct`, exposed as the alias `vlm`, on localhost port 8081. |
| Simulation (`simulation`) | Gazebo container | Warehouse, TurtleBot 4 with camera and lidar, clock, odometry. |

### What happens when you send an instruction

1. The browser posts the instruction to the web bridge.
2. The bridge sends one `VlmNavigate` goal to the navigator. A second goal is refused.
3. The navigator checks that the model, camera, depth, transforms, clock, and Nav2 are ready,
   and that the robot is stationary. Otherwise the request fails with the missing item named.
4. It takes one synchronised colour and depth snapshot and asks the model for a box around the
   target.
5. If the target is absent, it turns to the next heading. After the local headings, it visits
   up to three viewpoints on the known map. It repeats steps 3–4 until the search budget ends.
6. If a box is found, the navigator checks that it lies fully inside the frame, confirms identity
   with a second model call on a crop, reads the depth at the box to get a 3D point, and places
   a goal about 1 m in front of it.
7. Nav2 drives the robot to the goal. The browser shows progress and the result. Cancel stops the
   motion and reports the outcome.

The model's answer is a hypothesis. The checks in steps 3, 6, and 7 reduce false detections, but
they do not prove the object is the right one.

### Where to look in the code

| You want to change | Start at |
|---|---|
| Which containers run and how they start | `compose.yaml`, `scripts/runtime/workshop.sh`, `scripts/runtime/run_demo.sh` |
| The image contents and build | `docker/ros.Dockerfile`, `docker/entrypoint.sh` |
| How the robot decides and moves | `src/vlm_nav/vlm_nav/navigator.py`, `search.py` |
| How the model is asked and its answer read | `src/vlm_nav/vlm_nav/perception.py` |
| The web page and its routes | `src/vlm_nav_web/vlm_nav_web/web_bridge.py` (port 8000), `src/vlm_nav/vlm_nav/gateway.py`, `navigator_proxy.py` and `src/vlm_nav_web/web/` (operator page, port 8443) |
| Navigation and search settings | `src/vlm_nav_bringup/config/warehouse.yaml`, `nav2.yaml` |
| The world, robot, and sensor bridge | `src/vlm_nav_sim/` |
| Tests | `src/vlm_nav/test/` |

## Architecture diagrams

These diagrams show how the parts link together. Each block has a dropdown listing its
**inputs**, **outputs**, and **internal variables**, so you can open only the parts you need.
The sources are in `docs/figures/*.dot`; the images are rendered with Graphviz (`dot -Tsvg`).

### System blocks

<p align="center">
  <img src="docs/figures/system_blocks.svg" alt="System block diagram: operator page, gateway, mission service, ROS executor, planner, classifier, report, email gate, Ollama, Nav2, and Gazebo">
</p>

<details>
<summary><b>Mission page</b> (browser, LAN)</summary>

| Kind | Items |
|---|---|
| Inputs | PIN, mission text, language, approve / deny / run / stop / resume clicks, recipient, confirmation tick |
| Outputs | HTTP requests to `/api/*`; reads NDJSON events from `/api/missions/<id>/events` |
| Internal variables | `state.mission`, `state.seq` (last event number), `state.events`, `state.sent`, poll timer |

</details>

<details>
<summary><b>Mission gateway</b> (<code>vlm_nav/gateway.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | HTTP requests and the `vlm_session` cookie; `PIN_HASH`, `REVIEWER_PIN_HASH` (optional), `MISSION_STORE`, zones (YAML), `GMAIL_APP_PASSWORD` (environment) |
| Outputs | JSON responses with reason codes, NDJSON event stream, PDF file names, send results |
| Internal variables | `Sessions` (token → expiry, held while a mission runs), `RateLimiter` (failures per client, 5 per 60 s), `zone_poses`, `report_dir`, `send.log` path |

</details>

<details>
<summary><b>Mission service</b> (<code>vlm_nav/mission_service.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | Mission text, labels, executor results (plan text, photo, classification text, navigation success), operator corrections and their answers |
| Outputs | Mission state changes, events in the event log, PDF path, journal records |
| Internal variables | `missions` (id → `Mission`), `active` (id of the running mission, kept while paused), `Journal`, one correction slot per mission (proposed or approved, 5-minute expiry) |

</details>

<details>
<summary><b>Planner</b> (<code>vlm_nav/plan.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | LLM answer (JSON), zone table, occupancy grid (`/map`), clearance (`WAYPOINT_CLEARANCE_M`), start pose |
| Outputs | Validated stops, or a rejection with a reason code (`PLAN_SCHEMA_INVALID`, `WAYPOINT_*`, `WAYPOINT_UNREACHABLE`) |
| Internal variables | `OccupancyView` (grid, resolution, origin), `OCCUPIED_THRESHOLD` (65), `MAX_STOPS` (12) |

</details>

<details>
<summary><b>Classifier</b> (<code>vlm_nav/classify.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | VLM answer (JSON), requested labels |
| Outputs | `Finding` list with verdict `confirmed`, `unverified`, or `rejected` |
| Internal variables | `CONFIRM_THRESHOLD` (0.75), `MAX_OBJECTS` (16); the confidence is self-reported by the model |

</details>

<details>
<summary><b>Report</b> (<code>vlm_nav/report.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | Mission text, per-stop photo paths, findings, summary text |
| Outputs | PDF file (title page, one page per stop, summary page); SHA-256 of each photo printed on its page |
| Internal variables | Summary prompt text, generation timestamp |

</details>

<details>
<summary><b>Email gate</b> (<code>vlm_nav/email_report.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | PDF path, recipient, `confirmed` flag, sender, app password (environment) |
| Outputs | One message with the PDF attached; a line in `send.log` (`sent`, `failed`, or `refused`) |
| Internal variables | SMTP host `smtp.gmail.com`, port 587, STARTTLS; the password is never logged |

</details>

<details>
<summary><b>Settings and journal</b> (JSON files under <code>MISSION_STORE</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | Settings updates (`report_recipient`, `sender_address`); journal records (source, decision, reason code, hashed input) |
| Outputs | `settings.json`; one `<mission>.jsonl` per mission |
| Internal variables | Defaults; retention in days (`RETENTION_DAYS`) |

</details>

<details>
<summary><b>ROS executor</b> (<code>vlm_nav/ros_executor.py</code>, unverified)</summary>

| Kind | Items |
|---|---|
| Inputs | `/camera/color/image_raw` (colour frames), `/map`; results of `/compute_path_to_pose` and `/navigate_to_pose` |
| Outputs | `ComputePathToPose` and `NavigateToPose` goals; photo files; model requests to Ollama |
| Internal variables | Last frame and its time (`FRESH_SECONDS` 2 s), `OccupancyView`, current goal handle, lock |

</details>

<details>
<summary><b>Ollama</b> (inference container)</summary>

| Kind | Items |
|---|---|
| Inputs | `POST /v1/chat/completions` with text, or an image plus text |
| Outputs | Text answer (`content`) |
| Internal variables | Model tag from `VLM_MODEL` (instruct tag required for detection); one request slot (`OLLAMA_NUM_PARALLEL=1`) |

</details>

<details>
<summary><b>Navigator</b> (existing, <code>vlm_nav/navigator.py</code>)</summary>

| Kind | Items |
|---|---|
| Inputs | Colour, depth, camera info, odometry, map; `VlmNavigate` action goals |
| Outputs | `NavigateToPose` goals; action feedback and result; `/vlm_nav/target_pose` |
| Internal variables | Synchronised snapshot, TF buffer, lifecycle states, search state; one goal at a time |

</details>

<details>
<summary><b>Nav2 and simulation</b></summary>

| Kind | Items |
|---|---|
| Inputs | Goals (`NavigateToPose`, `ComputePathToPose`), `/map`, `/scan`, `/odom` |
| Outputs | `/cmd_vel` (remapped to `cmd_vel_nav` inside Nav2); simulated camera, depth, lidar, odometry, `/clock`, `/tf` |
| Internal variables | AMCL pose, costmaps, Gazebo differential-drive plugin state |

</details>

### Mission flow

The mission moves through these states. Stop can pause any active state; resume needs your confirmation.

<p align="center">
  <img src="docs/figures/mission_flow.svg" alt="Mission state machine: pending, planning, approving, running, paused, reporting, done, failed, cancelled">
</p>

### ROS graph

<p align="center">
  <img src="docs/figures/ros_graph.svg" alt="ROS graph: Gazebo, Nav2, the mission executor, and the navigator, with their topics and actions">
</p>

### Containers, profiles, and volumes

<p align="center">
  <img src="docs/figures/containers.svg" alt="Container layout: simulation, mock and external profiles, ports, and the two named volumes">
</p>

## 1. Prerequisites

| Requirement | Notes |
| --- | --- |
| Linux PC with Docker Engine and Docker Compose v2 | You need permission to run `docker`. |
| x86-64 CPU with AVX2 | Modern AMD Ryzen and recent Intel Core CPUs qualify. |
| NVIDIA GPU (optional, recommended) | Needs the NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). AMD and Intel GPUs are not supported. Without one, use CPU mode. |
| About 30 GB free disk space | For image builds, the warehouse assets, and the 3.2 GB model. |
| Internet access | Needed for the first setup only. Runtime uses files stored on your PC. |
| Ports 8000 and 8081 free | They bind to localhost. Change port 8000 with `WEB_PORT` in `.env`. |

Use one mode at a time. The modes share localhost ports.

**Tested environment** (GPU mode, run on 2026-10-25; see
[docs/validation.md](docs/validation.md) for the measurements):

| Component | Version |
|---|---|
| Host OS | Ubuntu 24.04.4 LTS, X11 desktop session |
| Host hardware | Intel Core i7-13650HX, 23 GB RAM, NVIDIA GeForce RTX 4060 Laptop GPU (8 GB) |
| NVIDIA | Driver 580.178.04, NVIDIA Container Toolkit 1.19.1 |
| Docker | Docker Engine 29.6.2, Docker Compose v5.3.1 |
| ROS 2 | Jazzy in `ros:jazzy-ros-base`, Fast DDS over UDP, `ROS_DOMAIN_ID` 77 |
| Simulation | Gazebo Harmonic 8.15.0, ros_gz 1.0.24, TurtleBot 4 Standard 2.1.1, Nav2 1.3.13 |
| VLM server | Ollama 0.40.18, model `qwen3-vl:4b-instruct` (about 3.3 GB), alias `vlm` |

The CPU path uses the same images and settings. Its timings are not measured yet.

Model latency and memory were measured again on 2026-12-13 on another host (Intel i7-9700F, 32 GB, RTX 5070): a look
takes about half a second, the model uses 4.3 GiB of GPU memory, and the inference container holds 8.5 GiB of RAM, so a
machine with 8 GB of RAM is not shown to fit ([docs/model_latency.md](docs/model_latency.md)).

## 2. Set up once

All commands in this README run from the repository root. Clone the repository,
then change into it:

```bash
cd /path/to/turtlebot4_vla_object_finder
```

Run setup for your device. Choose one line:

```bash
bash scripts/runtime/workshop.sh setup gpu   # NVIDIA GPU (recommended)
bash scripts/runtime/workshop.sh setup cpu   # no NVIDIA GPU
```

What setup does:

1. Checks that `docker`, `curl`, and `python3` are installed, and that `nvidia-smi`
   is available for GPU mode.
2. Creates `.env` from `.env.example` if `.env` does not exist.
3. Builds the ROS image `vlm-workshop-ros:local`. The build downloads the
   warehouse assets and compiles the ROS workspace. This takes a while the first time.
4. Starts the Ollama server and downloads `qwen3-vl:4b-instruct` (about 3.3 GB) into the
   Docker volume `vlm-workshop-ollama`.

**Check:** the command ends with `Setup complete for gpu mode` (or `cpu`). The
model download can take several minutes. Follow it with
`docker compose logs -f inference`.

Setup is safe to repeat. It reuses the downloaded model.

### Settings in `.env`

Every setting and what it does is in [docs/env_reference.md](docs/env_reference.md). The ones you must set before a first start are
`LAN_HOST`, `PIN_HASH`, `AGENT_TOKEN`, `VLM_MODEL` and `REASONING_MODEL`, plus the HTTPS certificate files (`TLS_CERT`, `TLS_KEY`).
Never commit `.env`.

### Image signing key (set a passphrase)

The signing key proves that the Docker images you run are the ones you built and signed (plan item 27-U.2, [docs/update_path.md](docs/update_path.md)).
The key is created once, outside the repository, and it should have a **passphrase**: without one, anyone who copies the file can sign images.

```bash
mkdir -p -m 700 ~/.config/vlm-release
ssh-keygen -t ed25519 -f ~/.config/vlm-release/id_ed25519 -C "vlm release key"   # only if no key exists yet; type a passphrase when asked
```

If the key already exists without a passphrase (as it did when first made on 2026-12-08), add one:

```bash
ssh-keygen -p -f ~/.config/vlm-release/id_ed25519     # type the new passphrase twice
```

- Keep the passphrase in a password manager. There is no way to recover a lost one: you would make a new key and replace `release/allowed_signers`.
- Signing asks for the passphrase each time: `PYTHONPATH=src/vlm_nav python3 -m vlm_nav.image_signing sign --key ~/.config/vlm-release/id_ed25519`.
- Checking does not need the passphrase: `scripts/runtime/start_verified.sh` only reads the public part (`release/allowed_signers`).
- The folder `~/.config/vlm-release` must stay mode 700 and the key file mode 600.

## 3. Start the simulation

```bash
bash scripts/runtime/workshop.sh start gpu   # or: bash scripts/runtime/workshop.sh start cpu
```

The command starts the Gazebo simulation and the application in the background,
then prints the URL to open. Starting does not reset the robot's pose if the
simulation is already running.

Open **https://<LAN_HOST>:8443/#navigator** and enter your PIN (`http://127.0.0.1:8000` on the same PC redirects there).

**Wait until the status shows _ready_, _idle_, and _stationary_.** Initialisation
can take a few minutes. You can also check from a terminal:

```bash
curl -fsS http://127.0.0.1:8000/status
```

If `ready` is `false`, the `reasons` field names what is missing, for example
the camera, the transform, or Nav2.

### Keep it running

`start` runs the containers in the background. You can close the terminal; the
demo keeps running. Each service has `restart: unless-stopped` in `compose.yaml`,
so Docker restarts a service that crashes, and restarts the services after a
Docker or PC reboot. Only `workshop.sh stop` shuts the demo down for good, because
it removes the containers.

Check that the services are up and healthy:

```bash
docker compose --profile simulation ps
```

The `inference`, `application`, and `simulation` services should show `Up`. The
`inference` and `application` services should show `(healthy)` once ready.

Follow the logs while it runs (Ctrl+C stops only the log view):

```bash
docker compose --profile simulation logs -f --tail 50 application inference
```

After a reboot, Docker restarts the containers. Confirm with the `ps` command
above and the `/status` check. If the containers are not running (for example,
after an explicit `stop`), run `bash scripts/runtime/workshop.sh start gpu` or `cpu` again.
To run the demo after every boot without a manual start, make sure Docker itself
starts at boot: `sudo systemctl enable docker`.

Restarting a crashed service also resets the robot's localization. Wait for
`ready`, `idle`, and `stationary` in `/status` before you submit an instruction.
Restarting the whole demo (`stop`, then `start`) returns the robot to its home pose.
Do not stop the demo while the robot is moving; cancel the request first.

## 4. Give the robot an instruction

1. Wait for the camera image and the ready status.
2. Type `go to the standing person` and submit.
3. Watch the progress: `searching`, `thinking`, `confirming`, then `navigating`.
   The result appears when the robot stops.
4. Type `home` and submit to return the robot to its start pose.
5. Use **Cancel** to stop a request at any time.

Submit one request at a time. The application rejects a second request while one
is running.

Each detection takes about 0.5 s on an RTX 4060 laptop. CPU timings for the 3B
model are not yet measured. Expect tens of seconds per image on CPU.

## 5. Verify the result

**Direct detection.** With the robot at home and the person visible, run:

```bash
python3 scripts/runtime/verify_demo.py --mode simulation --prompt 'go to the standing person'
```

This sends the instruction through the browser's HTTP API, the model, the ROS
action, and Nav2, and checks the result. The robot moves.

**Search.** First send `home` in the browser and wait until the application is
idle. Then turn the robot away from the person:

```bash
docker compose exec -T application /entrypoint.sh ros2 action send_goal \
  /navigate_to_pose nav2_msgs/action/NavigateToPose \
  '{pose: {header: {frame_id: map}, pose: {position: {x: -3.0, y: -1.0}, orientation: {z: -0.70710678, w: 0.70710678}}}}'
```

Wait for `SUCCEEDED`. Then run the search check:

```bash
python3 scripts/runtime/verify_demo.py --mode simulation --expect-search
```

The browser shows `searching_navigation` between camera checks, then
`navigating` once the person is found.

**Live sensors without moving the robot:**

```bash
docker compose --profile simulation exec -T application /entrypoint.sh ros2 run vlm_nav_demo check_ros
```

**Inspect the ROS graph:**

```bash
docker compose --profile simulation exec application /entrypoint.sh bash
# Inside the container:
ros2 topic list
exit
```

**Confirm the model backend:** `docker compose --profile simulation exec inference ollama ps`.
The PROCESSOR column shows `GPU` or `CPU`. Ollama falls back to CPU without an error
if it cannot reach the GPU, so check this column.

Run only one of the browser, curl, or verifier requests at a time. Use Cancel
to stop a long search.

### Search past runs

Each mission is saved as `records/<id>.json` in the mission store, and indexed in `runs.sqlite` beside it. Recording
started on 2026-12-05; earlier missions are not in the index. To list the confirmed finds of an object in the last 10
missions, with their photos and hashes:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation exec gateway \
  bash -c 'source /ws/install/setup.bash; python3 -m vlm_nav.runindex confirmed "blue barrel" --runs 10'
```

If the index is lost or damaged, make it again from the files with `rebuild` in place of `confirmed "blue barrel"
--runs 10`. A rebuild changes no mission file. Without a GPU, leave out `-f compose.gpu.yaml`.

The live benchmark (`scripts/runtime/benchmark_live.py`) also gives its result file to the index after every scenario;
`benchmarks` in place of `confirmed "blue barrel" --runs 10` lists them. To add an earlier result file, run from the
project folder:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation exec -T gateway \
  bash -c 'source /ws/install/setup.bash; python3 -m vlm_nav.runindex add-benchmark result.json -' \
  < artifacts/benchmark/<folder>/<result file>.json
```

Replace `result.json` with the name it should have in the store; the same name again replaces the earlier result.

### Score photo search

`benchmark/photo_queries.json` holds 18 search queries over 233 simulator photos. The photos are local
(`artifacts/search/corpus/`, not in git), so this runs only where they exist. The first run downloads the CLIP image
model (about 340 MB, into `/tmp/fastembed_cache`):

```bash
PYTHONPATH=src/vlm_nav ./.venv/bin/python scripts/dev/photo_search_baseline.py
```

The 2026-12-05 baseline is in `docs/validation.md`.

### Search past photos

The optional `search` service finds past sightings. It only reads the mission records and the robot photos, has no
network, and can run beside the stack or without it. The first build downloads the image model into the image
(about 340 MB; the image is about 1.1 GB). Memory in use was about 450 MB after indexing 207 photos.

```bash
S="docker compose --profile search"
$S build search && $S up -d search           # indexes the photos, then looks for new ones every 30 s
$S exec search python -m vlm_nav.photosearch text "blue barrel"
$S exec search python -m vlm_nav.photosearch label "forklift"          # "no matches for this label"
$S exec search python -m vlm_nav.photosearch image /ws/agent_photos/blue_barrel_0104.png --label "blue barrel"
$S cp my_photo.png search:/tmp/ && $S exec search python -m vlm_nav.photosearch image /tmp/my_photo.png
```

Each result shows its verdict (`CONFIRMED`, `unverified` or `REJECTED`), when and where it was taken, the mission and
its report, and the photo's SHA-256. A photo that no mission record mentions is `unverified`. `text` matches words in
the stored label and identity answer, and says when the matches are only partial. Image search has no similarity
cut-off: it always returns the nearest photos, even when none is a good match. The Photos tab searches by label, verdict and date; it does not run image similarity.

Past missions and photos are also in the **Photos** tab of the gateway page (the old `/photos` address redirects to `/#photos`): read only, same PIN login. Image similarity stays in the `search` container.

Past missions are searched in the same container:

```bash
$S exec search python -m vlm_nav.missionsearch list                                  # newest first
$S exec search python -m vlm_nav.missionsearch list --label "blue barrel" --verdict confirmed \
    --since 2026-12-01 --until 2026-12-31
$S exec search python -m vlm_nav.missionsearch list --mission "blue barrel"          # words of the text, or an id start
$S exec search python -m vlm_nav.missionsearch show e088                             # stops, photos and report
```

Only missions with a record are listed (recording started on 2026-12-05). The list says how many older journals are
left out.

## 6. Stop

```bash
bash scripts/runtime/workshop.sh stop
```

This stops the containers and the optional Gazebo GUI. It keeps the built image
and the model, so the next `start` needs no download.

## Change the project

This walkthrough changes the search settings. It is a small change you can
verify.

1. **Edit the file.** Open `src/vlm_nav_bringup/config/warehouse.yaml`. Under
   `vlm_navigator.ros__parameters`, find `search_headings: 36` (10° steps) and
   change it to `18` (20° steps).
2. **Rebuild the image.** Configuration files are copied into the image, so a
   restart alone does not apply the change:
   ```bash
   bash scripts/runtime/workshop.sh stop
   bash scripts/runtime/workshop.sh setup gpu   # or cpu
   ```
3. **Start and check the change.** Run `bash scripts/runtime/workshop.sh start gpu`, then
   `curl -fsS http://127.0.0.1:8000/status`. The search should turn in 20° steps.
   Run the search check in step 5 and look at the turns in the browser.
4. **Run the tests.** The image holds only the ROS packages, so mount the repository over `/ws`:
   `docker run --rm --network none --entrypoint bash -v "$PWD":/ws:ro vlm-workshop-ros:local -lc 'source /opt/ros/jazzy/setup.bash; cd /ws && PYTHONPATH=/ws/src/vlm_nav python3 -m pytest -q -p no:cacheprovider src/vlm_nav/test'`.
   Last run (2026-12-16): 1429 passed, 8 skipped (the browser tests are left out here). The 8 skip because the ROS image lacks `qdrant_client` (it is in the
   search image), an OpenCV with `ArucoDetector`, and `node` (the flow graph logic is tested with it); they run in the
   project `.venv` (1537 passed, 1 skipped, 1 expected failure there, browser tests included).

**Browser tests of the operator page.** `PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest src/vlm_nav/test/e2e`
starts the real gateway on a free port with the mock robot, opens the page in Chromium (Playwright) and tests the PIN
login and the reviewer role, a mission from text to the report preview, STOP, per-action approval, mid-run corrections,
manual drive, failures, voice with a fake microphone, the Navigator tab, tooltips, read aloud, photos, replay and phone width (68 tests, about
3 minutes). CI
runs them in the `browser` job. They are left out or skip when Playwright or Chromium is missing (`CHROMIUM` names a
binary). A failed test keeps a screenshot and a trace in `artifacts/e2e/<test name>/` (open the trace with
`python -m playwright show-trace <file>`).

Other common edits:

| To change | Edit | Then |
| --- | --- | --- |
| Search timeout, number of viewpoints | `warehouse.yaml`: `search_timeout`, `search_locations` | Rebuild (step 2 above) |
| VLM model | `.env`: `VLM_MODEL=…` | `setup` again |
| Browser port | `.env`: `WEB_PORT=…` | `stop`, then `start`. Use the new port in every URL. |
| Nav2 speed, costmaps | `src/vlm_nav_bringup/config/nav2.yaml` | Rebuild |
| Application code | `src/vlm_nav/vlm_nav/…`, `src/vlm_nav_web/…` | Rebuild |

Run the unit tests after a code change:

```bash
docker run --rm vlm-workshop-ros:local python3 -m pytest -q /ws/src/vlm_nav/test
```

## Reproduce the measurements

Record memory use while you submit several instructions, including a cancel:

```bash
python3 scripts/runtime/measure_resources.py --seconds 180 \
  --containers $(docker compose --profile simulation ps -q) \
  --output artifacts/resources.jsonl
```

Perception measurements (run on the host against the running stack, unless noted):

```bash
python3 scripts/runtime/camera_check_benchmark.py --out artifacts/benchmark/camera-check   # recreates the stack per case
python3 scripts/runtime/confidence_calibration.py --repeat 3 --out artifacts/benchmark/confidence
.venv-owl/bin/python scripts/runtime/owl_benchmark.py --out artifacts/benchmark/owl   # own venv: torch, transformers
python3 scripts/runtime/occlusion_eval.py infer --frames artifacts/labelled --out artifacts/benchmark/occlusion/real_infer.json
python3 scripts/runtime/model_latency.py --out artifacts/benchmark/model-latency   # model latency and memory
python3 scripts/runtime/depth_accuracy_report.py artifacts/benchmark/depth-accuracy-2026-12-13/depth_accuracy.json   # depth table (measure with scripts/dev/depth_accuracy.py in the simulation container)
python3 scripts/runtime/trajectory_error.py artifacts/fusion_drive.json --out artifacts/benchmark/trajectory-error   # ATE and RPE; needs a recording from fusion_benchmark.py
python3 scripts/runtime/trajectory_record.py --route loop   # MOVES THE ROBOT: record SLAM, AMCL and truth from the dock
python3 scripts/runtime/trajectory_record.py --route double-loop --compare-loop-closing --name double-lc-1   # MOVES THE ROBOT: two SLAM instances, loop closing on and off
python3 scripts/runtime/localization_report.py --reference artifacts/localization/warehouse.yaml --out artifacts/benchmark/slam-amcl loop   # report; the map comes from the application container
python3 scripts/dev/make_test_record.py   # rewrite the test record table in docs/validation.md
./.venv/bin/python scripts/runtime/relation_eval.py --frames artifacts/relation --out artifacts/benchmark/relation-accuracy   # scenes: scripts/dev/relation_scenes.py in the simulation container
./.venv/bin/python scripts/dev/voice_e2e.py --out artifacts/benchmark/voice-e2e [--gateway https://HOST:8443 --pin PIN]   # speech service up
./.venv/bin/python scripts/dev/voice_vram.py --out artifacts/benchmark/voice-e2e/voice_vram.json
BENCH_PIN=PIN ./.venv/bin/python scripts/runtime/benchmark_live.py --host https://HOST:8443 --trials 10 --only yellow-box-far --start-heading 0 --out artifacts/benchmark/NAME   # MOVES THE ROBOT; --start-heading turns it to that heading after it gets home and records it
./.venv/bin/python scripts/dev/first_look_probe.py --repeat 10 --out first_look.json   # MOVES THE ROBOT (turns in place); looks only, no mission
# rosbag: docs/rosbag.md (record in the simulation container, replay in the ROS container)
```

The synthetic frames come from `scripts/dev/synth_occlusion.py` (run in the simulation container); `occlusion_eval.py`
then scores them. The frames themselves are git-ignored, as are `artifacts/labelled/`.

The output file has host memory and swap snapshots, per-container usage, and
peak cgroup memory. Measurements on a development PC include other programs
running on it. To claim a result for a target PC, measure on that PC with its
usual programs and browser open. The results and conditions are in
[docs/validation.md](docs/validation.md).

## Other ways to run

**Mock mode.** Runs ROS and the web interface with synthetic images and a mock
Nav2 action. It needs only the ROS image, not Gazebo or the model. Use it to test
the wiring:

```bash
if [ ! -f .env ]; then cp .env.example .env; fi
docker compose --profile mock --profile simulation --profile external down
docker compose --profile mock build mock
docker compose --profile mock up -d mock
python3 scripts/runtime/verify_demo.py --mode mock
docker compose --profile mock down
```

Mock mode has no gateway, so it has no browser page: `verify_demo.py` above sends the instructions over the port 8000
API. Mock mode does not test model accuracy or motion.

**External stack.** Runs the application against a ROS stack you already have.
It needs registered RGB-D topics, camera info, odometry, a camera transform, and
active Nav2 lifecycle nodes, as listed in ARCHITECTURE.md Section 3.

```bash
docker compose --profile mock --profile simulation --profile external down
docker compose --profile external up -d
curl -fsS http://127.0.0.1:8000/status
docker compose --profile external down   # when finished
```

Topic names, frames, and lifecycle names are parameters in
`src/vlm_nav_bringup/config/low_memory.yaml`.

**Gazebo 3D window (optional).** Run this in a second terminal on the Linux
desktop while the simulation is running:

```bash
bash scripts/runtime/open_sim_gui.sh
```

Close the window or press Ctrl+C to stop the GUI. The simulation keeps running.
The GUI needs an X11 or XWayland desktop session. It adds CPU and memory use.

**Native ROS 2 Jazzy (development).** Docker is the supported path. For a native
install, see the section "Native build" in ARCHITECTURE.md Section 8.1.

## 7. Test the mission assistant

The mission assistant adds a gateway with a PIN login, mission planning, per-stop photos and
classification, PDF reports, and a confirmed email send. Test it in the order below. Each step
says what to expect and what a failure means. Steps 1–3 need no robot and no model.

**Status:** unit tests, compose validation, and the clean-checkout test pass (2026-11-29, see
`docs/validation.md`). Each new end-to-end run should be recorded in `docs/validation.md`.

### 0. Create the project virtualenv (once)

All Python commands in this project run from `.venv`, never from your system or user packages:

```bash
python3 -m pip install --user virtualenv                 # tool used only to create the venv
python3 -m virtualenv .venv
./.venv/bin/python -m pip install pytest numpy opencv-python-headless reportlab pypdf flask qdrant-client fastembed pyyaml
```

Then use `./.venv/bin/python` in place of `python3` in every command below.

### 1. Unit tests (no robot, no network)

```bash
PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest -q -p no:cacheprovider src/vlm_nav/test
```

Expected: 1537 passed, 1 skipped, 1 expected failure in about 8 minutes (last full run, 2026-12-16, in `.venv`, browser
tests included). The mission report now has one page per landmark, with the photo taken at the sighting. A failure names the module; run that file alone
with `-k` to see the reason.

### 2. Configuration

```bash
bash scripts/dev/cleanup.sh --dry-run                     # lists cleanup items; deletes nothing
python3 scripts/runtime/check_placeholders.py                  # names any missing .env value
docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation config -q && echo "config ok"
```

`check_placeholders.py` prints `All required placeholders are set.` when `.env` is complete.
If it lists a name, set that value in `.env` (copy from `.env.example`).

### 3. Create the operator PIN

```bash
PYTHONPATH=src/vlm_nav python3 -m vlm_nav.auth      # type the PIN, press Enter; copy the printed line
```

Put the printed value in `.env` as `PIN_HASH=`, with each `$` written as `$$`. The PIN must be
at least 6 characters. Never put the PIN itself in `.env`.

**Optional second PIN, read only.** Make a second hash the same way and put it in `.env` as `REVIEWER_PIN_HASH=`.
A login with that PIN is a *reviewer* session: it can read missions, photos, reports, the camera and the map, but every
request that changes anything (create, approve, run, stop, correct, end, send, settings, speech, navigator commands)
is refused with 403 `ROLE_FORBIDDEN`. The status bar shows `role: operator` or `role: reviewer`. Without
`REVIEWER_PIN_HASH` there is only the operator role. A reviewer cannot press STOP: keep the operator PIN for whoever
stands next to the robot.

Every changing request is recorded in `audit.jsonl` in the mission store: time, role, client address, a short hash of
the session (never the token), the route, the mission id and the result. Request bodies are never stored.
`GET /api/missions/<id>/audit` shows the lines of one mission.

A login lasts 30 minutes from the PIN entry. While a mission is running, a login that was valid when the run began
stays valid, so that Stop keeps working; after the run, an idle login has expired.

### 3b. Create the HTTPS certificate

The phone login needs HTTPS, because the session cookie is Secure. The certificate is self-signed
and is made once with `openssl` from `LAN_HOST` in `.env` (an IPv4 address):

```bash
bash scripts/runtime/make_certs.sh            # creates certs/lan.pem and certs/lan-key.pem (kept if they exist)
bash scripts/runtime/make_certs.sh --force    # replaces them; every phone must trust the new file again
```

- `certs/` is git-ignored. The private key `certs/lan-key.pem` must never be shared or committed.
- The certificate is valid for 365 days and for the IP in `LAN_HOST`, `127.0.0.1`, and `localhost`.
  Recreate it when the LAN IP changes or when it expires.
- The browser warning is expected for a self-signed certificate. Accept it once on each device, or
  import `certs/lan.pem` into the phone's trusted certificates.

### 4. Build and start the gateway in the container

```bash
bash scripts/runtime/workshop.sh setup gpu        # builds the ROS image (includes the gateway code)
bash scripts/runtime/workshop.sh start gpu
docker compose --profile simulation ps    # gateway should show Up
curl -fsS --cacert certs/lan.pem -o /dev/null -w "%{http_code}\n" https://$(grep ^LAN_HOST .env | cut -d= -f2):$(grep ^GATEWAY_PORT .env | cut -d= -f2)/
```

Expected: `200`. If the gateway exits, read its message with
`docker compose --profile simulation logs --tail 50 gateway`. A missing `PIN_HASH` is the most
common cause.

The gateway listens on the LAN address in `LAN_HOST`, over HTTPS only. Use it on a trusted network
and do not expose the port to the internet.

### 5. Browser test on this PC

Open `https://<LAN_HOST>:8443`, accept the certificate warning, and check each step. These steps drive the
simulated robot.

1. Enter the PIN. A wrong PIN is refused; six wrong attempts in a minute are throttled.
2. Type `find the blue barrel and come home`, press **Create**. *Proposed goal* lists what to find and what to do
   afterwards. Nothing moves yet. If the objects cannot be read from the sentence, a message says so.
3. Press **Approve goal**, then **Run mission**. The agent's steps appear in the timeline as they happen, and
   *Objects* shows each target with its position once stored.
   To approve the agent's actions one at a time, tick **Approve each action before the robot does it** before
   **Create** (off by default). See [Approving each action](#approving-each-action).
4. Press **STOP** during a run. The mission pauses. **Resume after stop** followed by **Run mission** continues,
   keeping the objects already found; **End mission** gives it up, so a new one can be approved.
5. A finished mission has written its PDF. Enter a recipient but leave the confirmation box unticked: **Send**
   must be refused.

In the GPU setup, **Run mission** is refused while the model is on the CPU (`MODEL_NOT_ON_GPU`); restart the
`inference` service. In mock mode there is no agent: the page proposes a route of stops instead
(**Approve route**, **Run mission**, **Build PDF**).

#### Approving each action

Without the box ticked you approve the goal once and the agent acts on its own. With it ticked, the agent shows each
action and waits: a look, a drive, a turn, or storing an object.

An approved look turns the robot. **Each drive it wants during a look** (closer to a possible target, up to 4 m for
one beyond the depth range, back, or to the side) is asked separately, while the look waits.

- **Approve** runs that action. **Approve all remaining** also runs every later one of this run without asking.
- **Deny** does not run it and pauses the mission. So does 5 minutes without an answer.
- **STOP** works while an action waits. After **Resume after stop** and **Run mission**, actions are asked again.
- Waiting does not count against the mission time or the search time limit.
- Recovery moves inside an approved drive (Nav2 recoveries and the back-out) are not asked either.

A long search takes about 20 to 25 actions, plus the drives inside looks. Besides unit tests and a browser check
against the mock warehouse, two missions ran this way on the simulated robot on 2026-12-05
([docs/validation.md](docs/validation.md)): nothing moved while an action or a drive inside a look waited, Deny and
STOP held, and **Approve all remaining** finished them.

### 5b. The tabs of the operator page

The page has four tabs; the tab stays in the address (`#mission`, `#navigator`, `#reports`, `#photos`), and a status bar
under the tabs shows the mode, whether the robot is ready, the mission state and the last event.

- **Navigator.** A readiness list (model, camera, depth calibration, transforms, clock, Nav2, odometry, start position,
  stationary), the live camera, an instruction box with **Navigate** and **Cancel**, what the model sees, **Recent
  detections** (the last 8 marked frames with their verdicts; tap one to enlarge it), and **Show depth over the camera**
  (blue near, red far, magenta where depth is not usable). The instruction is refused while a mission runs or is paused,
  while the start position is not confirmed, and after 6 per minute. **Cancel** always works. The camera and the status
  poll run only while this tab is open. Port 8000 is not opened to the network: the gateway passes the requests on.
- **Reports.** After a mission is done, a **Check before sending** block shows the recipient, the sender, the file and its
  size, the number of stops and the SHA-256, with a link to read the PDF. **Send by email** stays off until it has loaded,
  and asks once more with the file and recipient before it sends.
- **Keys.** Hold **Space** on the Mission tab to talk (it does nothing while you type or when a button has focus).
  **Escape** is STOP from any tab, and Cancel on the Navigator tab.
- The depth overlay is served by the `application` container, so after pulling this change rebuild that image too
  (`docker compose ... build application gateway`, then `up -d application gateway`). Recreating `application` restarts the
  navigator; wait for `ready` in `/status`.

### 6. Email (only with your approval)

Sending mail leaves the machine. Test it once, with the recipient you choose, after you have
checked the PDF in step 5:

1. Check the preview, enter the recipient and tick the confirmation box.
2. Press **Send by email**. The timeline shows `Report sent.` on success.
3. Check the send log in the volume (`send.log`). It records the recipient and the outcome, never
   the password.

### 7. Voice (optional, after approval of the speech model)

The audio container is tested with fake audio in the unit tests. The Whisper model is downloaded
and the audio service reports healthy. Spanish and English were run end to end on 2026-12-14 with synthetic speech
([docs/voice_e2e.md](docs/voice_e2e.md)). Run the audio contract tests alone with:

```bash
PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest -q -p no:cacheprovider src/vlm_nav/test/test_audio.py
```

### 8. Cleanup after the demo

```bash
bash scripts/dev/cleanup.sh          # asks about each item: y removes it, Enter keeps it
```

Mission reports may be deliverables; answer `N` to the mission data folder until you have copied
them out.

## Test the API (endpoints)

The mission gateway serves a JSON API on the LAN address (`LAN_HOST`, port `GATEWAY_PORT`). Every route is described in
[docs/openapi.yaml](docs/openapi.yaml) (OpenAPI 3.1: request and reply shapes, error codes, login and role of each route);
a test fails when a route is missing from the file or only in it.
Every route except login needs the session cookie from `/api/login`. Use `-k` with curl because
the certificate is self-signed. Set the variables once:

```bash
H=https://192.168.1.50:8443                      # your LAN_HOST and GATEWAY_PORT
JAR=/tmp/vlm_session.txt                           # cookie jar (keep it out of the repo)
```

### 1. Log in and check the session

```bash
curl -sk -c $JAR -H 'Content-Type: application/json' -d '{"pin":"YOUR_PIN"}' $H/api/login
#  200 {"ok": true}            the session cookie is saved in $JAR
#  401 {"error": {"code": "PIN_INVALID"}}      wrong PIN
#  429 {"error": {"code": "PIN_RATE_LIMITED"}} too many wrong PINs in a minute

curl -sk -b $JAR $H/api/status
#  200 {"ok": true, "active_mission": null, "missions": [...]}
#  401 without a valid cookie
```

### 2. Mission lifecycle (routes, in order)

| Step | Request | Expected result |
|---|---|---|
| Create | `POST /api/missions` `{"text": "check the home dock", "language": "en"}` | 201, `state: "pending"` |
| Plan | `POST /api/missions/<id>/plan` | `state: "approving"`, with `stops` and their checks |
| Approve | `POST /api/missions/<id>/approve` | `state: "running"` |
| Run | `POST /api/missions/<id>/run` | 202; the run continues in the background and builds the PDF at the end (`state: "done"`) |
| Read | `GET /api/missions/<id>` | current `state`, `stops`, `labels` |
| Preview the report | `GET /api/missions/<id>/report/preview` and `GET /api/missions/<id>/report.pdf` | recipient, sender, file, size, SHA-256, stops; the PDF itself. 409 `MISSION_STATE_INVALID` before the PDF exists |
| Events | `GET /api/missions/<id>/events?since=0` | NDJSON, one event per line, with `seq` |
| Stop | `POST /api/missions/<id>/stop` | `state: "paused"`; motion is cancelled |
| Resume | `POST /api/missions/<id>/resume` `{"confirmed": true}` | `state: "running"` |
| Correct (propose, then approve) | `POST /api/missions/<id>/correction` `{"text": "skip stop 2"}` | 201 with a `proposal` (`skip_stop`, `goto_zone` or `return_home`, with its effect in words). Nothing moves until approved. Then `POST /api/missions/<id>/correction/<proposal>/approve` or `/deny` (approve runs it at the next safe point, within 5 minutes). 409 `MISSION_STATE_INVALID` unless the mission is running or paused; 400 with `TASK_UNSUPPORTED`, `TOOL_ARG_OUT_OF_BOUNDS` or `TOOL_ARG_INVALID`; 429 after 6 a minute |
| Report | `POST /api/missions/<id>/report` | Not needed after a run: the PDF is built when the run finishes. Once the mission is `done`, this returns 409 `MISSION_STATE_INVALID` |
| Send | `POST /api/missions/<id>/send` `{"recipient": "...", "confirmed": true}` | `{"ok": true}`; without `confirmed` it is refused |
| Journal | `GET /api/journal/<id>` | every accepted and rejected input, with its reason code |

Example, creating and checking a mission:

```bash
ID=$(curl -sk -b $JAR -H 'Content-Type: application/json' \
     -d '{"text":"check the home dock"}' $H/api/missions | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
curl -sk -b $JAR -X POST $H/api/missions/$ID/plan
curl -sk -b $JAR -X POST $H/api/missions/$ID/approve
curl -sk -b $JAR "$H/api/missions/$ID/events?since=0"
```

### 3. Agent missions (natural-language goal)

| Step | Request | Expected result |
|---|---|---|
| Create and plan | `POST /api/agent/missions` `{"text": "find the red chair"}`, optionally `"approve_actions": true` and `"sighting_policy": "ask"` (default `"flag"`: a sighting whose identity the check did not name is used and marked in the report; `ask`: the operator is asked first, and a denied sighting is dropped) | 201, `targets: ["red chair"]`, `state: "approving"`; 503 if the agent is not connected |
| Approve | `POST /api/missions/<id>/approve` | `state: "running"` |
| Run | `POST /api/missions/<id>/agent/run` | 202; 409 if the goal is not approved yet |
| Answer an action | `POST /api/missions/<id>/actions/<request_id>` `{"decision": "approve"}` (or `approve_all`, `deny`) | 200; 409 if that action is no longer waiting. `GET /api/missions/<id>` gives `pending_action` with its `id` |

### 3b. Navigator through the gateway

All behind the session. They pass to the web bridge on localhost and change nothing there.

| Request | Expected result |
|---|---|
| `GET /api/navigator/status` , `/telemetry` | the navigator's readiness, and telemetry with the recent detections |
| `GET /api/navigator/detection/<n>.jpg` , `/depth.jpg` | a marked frame; the latest depth frame coloured by distance (404 until one exists) |
| `GET /api/navigator/map.png` , `/costmap/<global\|local>.png` | the occupancy map and a costmap as pictures (404 until the navigator has one; any other costmap name is 400); the map's size and origin, the pose, the path and the trail are in `/telemetry` |
| `GET /api/navigator/video_feed` | the camera as a multipart JPEG stream |
| `POST /api/navigator/infer` `{"prompt": "..."}` | NDJSON progress. 409 `MISSION_STATE_INVALID` while a mission runs or is paused; 409 `POSITION_UNCONFIRMED`; 429 `PIN_RATE_LIMITED` after 6 a minute. **The robot moves.** |
| `POST /api/navigator/cancel` | never refused |
| `POST /api/manual/start` , `/drive` `{"linear": 0.5, "angular": 0}` , `/end`; `GET /api/manual` | manual takeover (operator only, 403 for a reviewer). `start` pauses a running mission and stops the robot (409 while the agent still stops or the robot moves); `drive` is a heartbeat with shares of the caps from -1 to 1 (400 otherwise), and the robot stops 0.5 s after the last one; `end` gives control back (the mission stays paused). Start and end are audited, heartbeats are not |
| Any of them without a session, or when the navigator does not answer | 401; 502 `NAVIGATOR_UNREACHABLE` |

### 4. Settings

```bash
curl -sk -b $JAR $H/api/settings                                    # report_recipient, sender_address
curl -sk -b $JAR -X PUT -H 'Content-Type: application/json' \
     -d '{"report_recipient":"client@example.com"}' $H/api/settings  # 400 SETTING_INVALID for a bad address
```

### 5. Error format

Every error has the same shape: `{"error": {"code": "<REASON_CODE>", "message": "..."}}`. The code is
the reason from `src/vlm_nav/vlm_nav/reasons.py`, so a test can check the code and not the wording.

### 6. Tests without a robot, a browser, or a network

The API is tested in the unit suite with Flask's test client, so no server is needed:

```bash
PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest -q -p no:cacheprovider src/vlm_nav/test/test_gateway.py src/vlm_nav/test/test_agent_service.py
```

Expected: all pass. The sessions, PIN rate limit, mission routes, settings, and the agent routes are covered.

Do not put the PIN, the cookie file, or the Gmail password in a command you share.

## Troubleshooting

| Symptom | Check | Fix |
| --- | --- | --- |
| `Missing prerequisite: docker` (or `curl`, `python3`) | `which docker` | Install the missing tool. |
| `GPU setup requires NVIDIA drivers` | `nvidia-smi` | Install the NVIDIA driver and the Container Toolkit, or use `cpu`. |
| Status stays `ready: false` | `curl -fsS http://127.0.0.1:8000/status` and the `reasons` list | Wait a few minutes after start. If a reason persists, restart: `stop`, then `start`. |
| Model missing: `ollama show vlm` fails | `docker compose logs inference` | Run `bash scripts/runtime/workshop.sh setup gpu` (or `cpu`). |
| Port 8000 or 8081 already in use | `ss -ltnp \| grep -E ':8000\|:8081'` | Stop the other program, or change `WEB_PORT` in `.env`. |
| Start refused: another mode is running | the message names the mode | `bash scripts/runtime/workshop.sh stop`, then start again. |
| `Cannot confirm application idle; backend switch aborted` | `curl -fsS http://127.0.0.1:8000/status` | Wait for the current request to finish or cancel it. |
| `A demo operation is active or the robot is moving` | the browser status | Cancel in the browser, wait for `stationary`, then retry. |
| Detection never returns a box, or the model answers with empty text | `docker compose --profile simulation exec inference ollama ps`, then `curl -s http://127.0.0.1:8081/v1/models` | The tag `qwen3-vl:latest` is a thinking model and returns no answer. The app uses `VLM_MODEL=qwen3-vl:4b-instruct` (the default). See the note at the top of "How the application works". |
| Inference is slow or GPU is not used | `docker compose --profile simulation exec inference ollama ps` | Check the PROCESSOR column. Use GPU mode on NVIDIA hardware, or accept CPU timings. |
| Robot does not move, or sensors look stale | `docker compose --profile simulation logs --tail 100 simulation application` | Check the logs for errors. Then `stop` and `start`. |
| Out of memory, containers killed | `docker inspect` the container, or `dmesg \| tail` | Close other programs, or raise `SIMULATION_MEMORY` or `INFERENCE_MEMORY` in `.env`. An OOM kill is a failed run. |
| Robot agent stops with `HTTP Error 500` or `Connection refused` | `docker inspect -f '{{.State.OOMKilled}}' turtlebot4_vla_object_finder-inference-1` | The model server ran out of memory. Raise `INFERENCE_MEMORY` in `.env` (12g is the tested value), then `stop` and `start`. |
| Robot agent or trials never reach a goal; the robot is far from home | `docker compose --profile simulation exec -T simulation` and the robot pose in Gazebo | Restart the whole stack (`stop`, then `start`). Restarting only the navigator resets localization to home while the robot is elsewhere. |
| Changes do not take effect | Did you rebuild? | Configuration and code are copied into the image. Run `stop`, `setup`, `start`. |

**Logs.** Recent logs from the demo services:

```bash
docker compose --profile simulation logs --tail 100 inference simulation application
```

Follow the logs live with `-f`. Press Ctrl+C to stop viewing; the containers keep running.

**Cleanup.** `bash scripts/runtime/workshop.sh stop` removes the containers. Deleting the
volume `vlm-workshop-ollama` removes the model for every project that uses it.
Only do that when you want to free the disk space. To rebuild everything from
scratch, remove the ROS image with `docker image rm vlm-workshop-ros:local` and
run `setup` again.

## Repository layout

```text
turtlebot4_vla_object_finder/
├── README.md              # this guide
├── ARCHITECTURE.md        # design, interfaces, open items
├── compose.yaml           # services and profiles
├── compose.gpu.yaml       # NVIDIA GPU overlay for inference
├── .env.example           # settings; copied to .env by setup
├── docker/                # ROS image and entrypoint
├── audio/                 # speech service (Whisper, Piper)
├── foxglove/              # saved Foxglove layout
├── benchmark/             # scenario, sentence and navigation-sweep files read by the benchmark runners
├── scripts/runtime/       # workshop.sh (entry point), benchmark_live.py and the other measurement runners
├── scripts/dev/           # lint, test record and backlog generators, simulator scene scripts, page and voice checks
├── artifacts/benchmark/   # published results (JSON and Markdown only); frames, bags and recordings stay git-ignored
├── docs/                  # plan.md (agreed plan), validation.md (test record), backlog.md, one file per measurement, images/, figures/
└── src/                   # ROS 2 packages (colcon workspace)
    ├── vlm_nav_bringup/   # launch files and configuration (start here to tune)
    ├── vlm_nav/           # navigator, VLM adapter, search logic
    ├── vlm_nav_web/       # browser interface
    ├── vlm_nav_sim/       # warehouse world, robot, bridge
    ├── vlm_nav_msgs/      # action and service definitions
    ├── vlm_nav_costmap/   # C++ Nav2 costmap layer: low obstacles from the depth camera (DEPTH_LAYER)
    └── vlm_nav_demo/      # mock inference and check tools
```

### Measurements: script, result and document

Every result below is a file in `artifacts/benchmark/` (or `docs/images/`), written by the script named and explained in
the document named. All are simulation unless the document says otherwise. The table of every run with its date, environment
and result is in [docs/validation.md](docs/validation.md) ("Test record", made by `scripts/dev/make_test_record.py`).

| Measurement | Script | Result | Document |
|---|---|---|---|
| Agent benchmark, live (6 scenarios) | `scripts/runtime/benchmark_live.py` | `full-v2-2-final/`, `depth-tools-onoff-*-2026-12-14/`, `depth-tools-heading-*` | [validation.md](docs/validation.md) |
| Depth error against known distances | `scripts/dev/depth_accuracy.py`, `scripts/runtime/depth_accuracy_report.py` | `depth-accuracy-2026-12-13/` | [depth_accuracy.md](docs/depth_accuracy.md) |
| Depth error from a recorded rosbag | `scripts/dev/depth_bag_record.py`, `depth_bag_replay.py`, `depth_bag_gif.py` | `depth-bag-2026-12-14/` | [rosbag.md](docs/rosbag.md) |
| Depth tools, on and off | `scripts/dev/depth_tools_probe.py`; `benchmark_live.py --start-heading 0`; `scripts/dev/first_look_probe.py`, `scan_offset_probe.py` | `depth-tools-2026-12-13/`, `depth-tools-onoff-*-2026-12-14/`, `depth-tools-heading-*`, `first-look-probe-2026-12-14/` | [depth_tools.md](docs/depth_tools.md) |
| Camera and mount check | `scripts/runtime/camera_check_benchmark.py` | `camera-check-2026-12-12/` | [camera_check.md](docs/camera_check.md) |
| Model confidence | `scripts/runtime/confidence_calibration.py` | `confidence-2026-12-12/` | [confidence_calibration.md](docs/confidence_calibration.md) |
| Open-vocabulary detector | `scripts/runtime/owl_benchmark.py` | `owl-2026-12-12/` | [open_vocabulary.md](docs/open_vocabulary.md) |
| Model latency and memory | `scripts/runtime/model_latency.py` | `model-latency-2026-12-13/` | [model_latency.md](docs/model_latency.md) |
| Partly hidden chairs, second look | `scripts/dev/synth_occlusion.py`, `scripts/runtime/occlusion_eval.py` | `occlusion-2026-12-13/`, `second-look-2026-12-14/` | [synthetic_occlusion.md](docs/synthetic_occlusion.md) |
| Relation accuracy | `scripts/dev/relation_scenes.py`, `scripts/runtime/relation_eval.py` | `relation-accuracy-2026-12-14/` | [relation_accuracy.md](docs/relation_accuracy.md) |
| Voice, memory and latency | `scripts/dev/voice_e2e.py`, `voice_capture_check.py`, `voice_vram.py` | `voice-e2e-2026-12-14/` | [voice_e2e.md](docs/voice_e2e.md) |
| Flow graph, handoff, replay (page) | `scripts/dev/flow_view_check.py`, `a11y_audit.py` | screenshots in `docs/images/` | [flow_view.md](docs/flow_view.md) |
| Recorded runs, memory with recording on | (the gateway records each run); `scripts/dev/video_to_gif.py` makes the demo GIF | `recording-2gib-2026-12-14/`, `docs/media/foxglove_mission_demo.gif` | [run_recording.md](docs/run_recording.md), [foxglove.md](docs/foxglove.md) |
| Navigation sweep, EKF fusion, tag correction | `scripts/runtime/nav_sweep.py`, `fusion_benchmark.py`, `tag_benchmark.py` | `nav-sweep-`, `ekf-fusion-`, `tag-correction-2026-12-12/` | [navigation_sweep.md](docs/navigation_sweep.md), [ekf_fusion.md](docs/ekf_fusion.md), [tag_localization.md](docs/tag_localization.md) |
| Trajectory error (ATE, RPE), SLAM and AMCL | `scripts/runtime/trajectory_error.py`, `trajectory_record.py`, `localization_report.py` | `trajectory-error-2026-12-14/`, `slam-amcl-2026-12-14/`, `loop-closing-2026-12-15/` | [trajectory_error.md](docs/trajectory_error.md) |

Frames, bags (`*.mcap`), recordings and mission zips are not published: they hold camera images and mission data, and are
git-ignored and left out of the Docker build context.

## Provenance and licence

The workflow and action interface are adapted from
[metanav/VLM_ROS_2_Dragonwing_IQ-9075](https://github.com/metanav/VLM_ROS_2_Dragonwing_IQ-9075),
Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

The robot and warehouse come from the official
[TurtleBot 4 Jazzy simulator](https://github.com/turtlebot/turtlebot4_simulator/tree/jazzy),
[TurtleBot 4](https://github.com/turtlebot/turtlebot4/tree/jazzy), and
[iRobot Create 3](https://github.com/iRobotEducation/create3_sim/tree/jazzy)
packages. Warehouse asset versions and checksums are pinned in
`scripts/runtime/warehouse_assets.lock.json`. The runtime does not fetch these files.

The local CPU inference replaces the vendor runtime from the original project.
The ROS nodes, web UI, scripts, and deployment files are
written for this project.
