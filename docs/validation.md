# Runtime validation

> **Inference backend changed.** This document describes the llama.cpp server with
> Qwen2-VL-2B. The project now runs `qwen3-vl:4b-instruct` (alias `vlm`) in the official Ollama
> container (see `compose.yaml` and the README); interfaces, search, and
> navigation are unchanged, but model, latency, and memory figures here are for
> the earlier backend.

## Current status (2026-12-01)

This summary points to the dated entries below and to `docs/plan.md` section 17, which holds the full status.

| Area | Status | Where |
|---|---|---|
| Agent through the gateway (red chair, 0.3 m) | Done (2026-11-28) | 2026-11-28 entries |
| Fair trial set from home | 5 of 5 within 0.5 m (2026-11-28); 4 of 5 after the explorer change (2026-11-29) | 2026-11-28 and 2026-11-29 entries |
| Attribute accuracy on labelled frames | Precision 1.00, recall 0.64; relation accuracy not measured | 2026-11-29 entry |
| Second chair layout (-1, 4.5) | Fixed in the sim: 5 of 5 pass after the far-sighting fix (first layout: 4 of 5) | 2026-12-01 entries |
| Plain-HTTP refusal, settings panel, clean-checkout test | Done (2026-11-29) | 2026-11-29 entries |
| Speech output in the web page | Done (2026-11-29); end-to-end Spanish and English tests recorded 2026-12-14 (docs/voice_e2e.md) | Whisper and speech entries |
| Reason codes | All five wired and tested (2026-11-28) | 2026-11-28 entries |
| Planned, not started | Depth upgrade (plan epic 10), benchmark and CI (epic 11), run index (section 20), photo and mission search (section 21), mid-run correction (section 22) | `docs/plan.md` |

The benchmark numbers in this file are hand-measured. The CI-run benchmark (epic 11) will replace them
when it exists.

The default demo now uses TurtleBot 4 Standard in the official warehouse.
The earlier small-room results below are retained as historical evidence.

## Test record (plan 29-V)

What was tested, where, and under which run id. The table is made by `scripts/dev/make_test_record.py` (`--check` says
whether it is out of date): benchmark rows are read from the result files, so a row's run id is the file that holds its
numbers. **Every row is simulation or a mock; no run on the physical robot or the real camera exists yet.** A file that says some trials were "not started" is one session of a run that was finished in other files; the
combined result is the file named `-final` or `-reruns-counted`. Older
checks that have no result file (navigation, control and search items of sections 20 to 33) are in the dated entries
below and are not carried into this table yet.

<!-- test-record:start (made by scripts/dev/make_test_record.py) -->
| Date | Test | Environment | Run id (file or mission) | Result |
|---|---|---|---|---|
| 2026-12-01 | Agent benchmark, spec v1, mock warehouse | mock | `artifacts/benchmark/benchmark-20261201T162042Z.json` | 0 of 1 trials passed |
| 2026-12-01 | Agent benchmark, spec v1, mock warehouse | mock | `artifacts/benchmark/benchmark-smoke.json` | 0 of 1 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/crate-block/benchmark-live-20261202T200542Z.json` | 3 of 3 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/crate-fix/benchmark-live-20261202T192453Z.json` | 2 of 3 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/full-live-3/benchmark-live-20261202T145005Z.json` | 12 of 18 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/full-live-4-final/benchmark-live-final.json` | 16 of 18 trials passed; Combined from two sessions of the same build with a simulation and application restart between them |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/full-live-4/benchmark-live-20261202T203201Z.json` | 7 of 10 trials passed (8 not started) |
| 2026-12-02 | Benchmark scenarios_green_object.yaml, spec v1, live (gateway path) | simulation | `artifacts/benchmark/green-object/benchmark-live-20261202T201103Z.json` | 2 of 3 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/smoke-live/benchmark-live-20261202T125935Z.json` | 0 of 1 trials passed |
| 2026-12-02 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/smoke-live/benchmark-live-20261202T134459Z.json` | 1 of 1 trials passed |
| 2026-12-03 | Agent benchmark, spec v1, live (gateway path) | simulation | `artifacts/benchmark/full-live-4-rest/benchmark-live-20261203T000328Z.json` | 9 of 9 trials passed |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-1/benchmark-live-20261203T103356Z.json` | 17 of 18 trials passed |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2-final/benchmark-live-final.json` | 16 of 18 trials passed; Robot software of commit d44a2f6, three sessions |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2-reruns-counted/benchmark-live-reruns-counted.json` | 17 of 18 trials passed; Not a single-build score |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2/benchmark-live-20261203T233914Z.json` | 4 of 5 trials passed (13 not started) |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/person-sitting/benchmark-live-20261203T041219Z.json` | 2 of 3 trials passed |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/single-sighting-check/benchmark-live-20261203T230201Z.json` | 2 of 2 trials passed |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/two-sighting-short-2/benchmark-live-20261203T214706Z.json` | 1 of 2 trials passed |
| 2026-12-03 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/two-sighting-short/benchmark-live-20261203T203524Z.json` | 2 of 2 trials passed |
| 2026-12-04 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-1/benchmark-live-20261204T181309Z.json` | 18 of 18 trials passed |
| 2026-12-04 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-layer-final/benchmark-live-final.json` | 18 of 18 trials passed; One session, depth obstacle layer on |
| 2026-12-04 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2-failed-rerun/benchmark-live-20261204T051746Z.json` | 1 of 2 trials passed |
| 2026-12-04 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2-rest-a/benchmark-live-20261204T020957Z.json` | 1 of 1 trials passed |
| 2026-12-04 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/full-v2-2-rest-b/benchmark-live-20261204T023534Z.json` | 11 of 12 trials passed |
| 2026-12-05 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/safety-1/benchmark-live-20261205T023127Z.json` | 18 of 18 trials passed |
| 2026-12-05 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/safety-final/benchmark-live-final.json` | 18 of 18 trials passed; One session |
| 2026-12-06 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/decoy-2026-12-06/benchmark-live-20261206T235500Z.json` | 6 of 6 trials passed |
| 2026-12-07 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/e3-2026-12-07-rerun/benchmark-live-20261207T153554Z.json` | 18 of 18 trials passed |
| 2026-12-07 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/e3-2026-12-07/benchmark-live-20261207T150818Z.json` | 3 of 3 trials passed |
| 2026-12-07 | Benchmark scenarios_heldout.yaml, spec v1, live (gateway path) | simulation | `artifacts/benchmark/heldout-2026-12-07/benchmark-live-20261207T122611Z.json` | 16 of 18 trials passed |
| 2026-12-12 | Camera and mount check, transform perturbed (6 cases) | simulation | `artifacts/benchmark/camera-check-2026-12-12/camera_check.md` | 6 of 6 outcomes as expected (4 refused, 2 passed) |
| 2026-12-12 | Model confidence against truth (26 frames, 78 answers) | simulation | `artifacts/benchmark/confidence-2026-12-12/confidence.md` | 0.98 right 66%, 0.85 right 0%; threshold 0.75 kept |
| 2026-12-12 | EKF fusion against AMCL and odometry (normal drive, 3 AMCL freezes) | simulation | `artifacts/benchmark/ekf-fusion-2026-12-12/ekf_fusion.md` | EKF 0.060 m mean on the normal drive, AMCL 0.066 m |
| 2026-12-12 | Navigation parameter sweep (63 drives, two routes) | simulation | `artifacts/benchmark/nav-sweep-2026-12-12/nav_sweep.md` | baseline 8 of 8; inflation 0.3 m 3 of 7 |
| 2026-12-12 | OWLv2 against the VLM (26 frames) | simulation | `artifacts/benchmark/owl-2026-12-12/owl.json` | 0.14 s against about 0.24 s, AUC 0.73; not adopted |
| 2026-12-12 | AprilTag pose correction (6 injected drifts) | simulation | `artifacts/benchmark/tag-correction-2026-12-12/tag_correction.md` | 6 of 6 corrected, median 1.24 s, within 0.124 m |
| 2026-12-13 | Depth error against known distances (panel, 10 distances, 3 angles) | simulation | `artifacts/benchmark/depth-accuracy-2026-12-13/depth_accuracy.md` | square-on within 2 mm to 7 m; no frame noise; slanted surfaces read short |
| 2026-12-13 | Depth tools against known distances (2 objects, 7 distances, 4 lengths) | simulation | `artifacts/benchmark/depth-tools-2026-12-13/depth_tools.md` | 56 of 56 clearance answers right; distance within 2 mm |
| 2026-12-13 | Model latency and memory on the development machine (RTX 5070) | simulation | `artifacts/benchmark/model-latency-2026-12-13/model_latency.json` | detect 0.33 s, identity check 0.18 s, similarity 0.04 s (medians); GPU 4.3 GiB for the model |
| 2026-12-13 | Partly hidden chairs, real and synthetic reported apart | simulation | `artifacts/benchmark/occlusion-2026-12-13/occlusion.md` | real: precision 1.00, recall 0.55; synthetic 110 right, 1 wrong |
| 2026-12-13 | MCAP recording of one agent run (blue barrel) | simulation | `mission 88cd82561999 (docs/run_recording.md)` | done in 33 s; 17.4 MiB, 2404 messages, hash verified |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/control-2026-12-13/benchmark-live-20261214T001731Z.json` | 1 of 1 trials passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/control-yellow-box-2026-12-14/benchmark-live-20261214T041732Z.json` | 3 of 3 trials passed |
| 2026-12-14 | Depth error from a recorded rosbag alone (9 distances, 2 angles), and camera check | simulation | `artifacts/benchmark/depth-bag-2026-12-14/depth_bag.json` | square-on within 2 mm to 7 m, the same as live; camera check passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-tools-heading-off-2026-12-14/benchmark-live-20261214T211148Z.json` | 8 of 10 trials passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-tools-live-2026-12-13/benchmark-live-20261214T003752Z.json` | 16 of 18 trials passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-tools-onoff-off-2026-12-14/benchmark-live-20261214T132347Z.json` | 9 of 10 trials passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-tools-onoff-on-2026-12-14/benchmark-live-20261214T151419Z.json` | 3 of 10 trials passed |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/recording-2gib-2026-12-14/benchmark-live-20261214T124036Z.json` | 1 of 1 trials passed |
| 2026-12-14 | Relation accuracy of the vision model (60 scenes, 4 questions) | simulation | `artifacts/benchmark/relation-accuracy-2026-12-14/relation_accuracy.json` | left or right 101 of 120, nearer or farther 92 of 120; geometry 57 and 59 of 60 |
| 2026-12-14 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/replay-real-2026-12-14/benchmark-live-20261214T182430Z.json` | 1 of 1 trials passed |
| 2026-12-14 | Second look at a refused partly hidden chair (26 real frames) | simulation | `artifacts/benchmark/second-look-2026-12-14/real_infer.json` | recall unchanged 0.55, one decoy accepted (precision 0.86); not adopted |
| 2026-12-14 | SLAM and AMCL against the true pose (6 drives of 25 and 50 m), and SLAM map error | simulation | `artifacts/benchmark/slam-amcl-2026-12-14/slam_amcl.md` | ATE RMSE SLAM 0.014 to 0.022 m, AMCL 0.058 to 0.086 m |
| 2026-12-14 | Trajectory error, ATE and RPE, on the EKF recordings of 2026-12-12 (no SLAM pose) | simulation | `artifacts/benchmark/trajectory-error-2026-12-14/trajectory_error.md` | normal drive ATE RMSE: AMCL 0.072 m, EKF 0.066 m |
| 2026-12-14 | Voice end to end, Spanish and English (40 clips, gateway route, browser capture) | simulation | `artifacts/benchmark/voice-e2e-2026-12-14/voice_e2e.json` | language right 40 of 40; word error 0 to 5.4%; browser capture exact |
| 2026-12-14 | GPU memory and latency, vision model and speech engine loaded together | simulation | `artifacts/benchmark/voice-e2e-2026-12-14/voice_vram.json` | 5.5 GiB of 12 in use; vision 0.22 to 0.37 s, speech 0.12 to 0.20 s when both run |
| 2026-12-15 | Agent benchmark, spec v2, live (gateway path) | simulation | `artifacts/benchmark/depth-tools-heading-on-part2-2026-12-15/benchmark-live-20261215T124125Z.json` | 5 of 8 trials passed |
| 2026-12-15 | SLAM with and without loop closing, 3 double-loop drives, plus map error | simulation | `artifacts/benchmark/loop-closing-2026-12-15/slam_amcl.md` | SLAM ATE 0.017 m with loop closing, 0.024 m without |
| - | Depth error on real OAK-D frames | hardware | - | not run: needs the camera (plan 10.5) |
| - | Any benchmark scenario on the physical TurtleBot 4 | hardware | - | not run |
<!-- test-record:end -->

## TurtleBot 4 warehouse validation (2026-10-04)

The robot geometry, mass/inertias, collision meshes, wheel separation/radius,
OAK-D camera frames, warehouse object layout, and navigation map come from
the official Jazzy TurtleBot 4/Create3 packages. Sensor rates are reduced to
RGB-D 2 Hz and RPLIDAR 5 Hz/180 samples. A single Gazebo differential-drive
plugin owns motion; docking and hardware-status emulation are omitted.
The spawn/home pose is (-3, -1), facing the standing person.

Completed on the same 24 GB Intel x86-64 development host:

- Docker image build and geometry regression suite: 13 tests passed.
- Final mock integration passed, including missing-object failure, concurrent
  request rejection, and confirmed cancellation.
- Live RGB-D calibration/frame alignment, TF, and advancing clock passed;
  optical frame is oakd_rgb_camera_optical_frame, 320x240 RGB/32FC1 depth.
  A rendered robot-camera image was inspected.
- Real Qwen request `go to the standing person` returned bbox
  [449,166,519,562] in the normalized 0-1000 coordinate convention. Depth/TF
  produced approach goal approximately (-0.082, -0.933), and real Nav2
  succeeded (status 4). Inference took about 54 seconds with four threads.
- Real cancellation confirmed CANCELED (status 5), and a subsequent return
  home succeeded. Gazebo ground-truth pose after home was about
  (-2.790, -0.935), within the configured 0.25 m goal tolerance; the robot
  remained upright.
- Gazebo real-time-factor samples during inference were 1.0008 and 1.0000.
  These are samples, not a sustained target-hardware performance benchmark.
- The GUI-only Docker launcher connected to the warehouse, resolved its
  assets, and rendered both TurtleBot 4 and the warehouse. Exported GUI
  viewport images were visually inspected. The compact GUI used about
  666 MiB working memory; its measured cgroup peak and events are saved in
  warehouse-gui-memory.txt. The GUI cgroup reached its 768 MiB limit and
  reported reclaim events during repeated screenshots, with no swap or OOM.

The original 1 GiB simulation allocation failed during full-warehouse startup:
Gazebo was killed, with cgroup oom=1 and oom_kill=1. The revised warehouse
allocation is 1.5 GiB, alongside 3 GiB inference and 768 MiB application/Nav2
(5.25 GiB combined limits). Those running containers reported zero swap and
zero OOM/OOM-kill events after the successful tests. The earlier 1 GiB
small-room allocation is not claimed to pass this warehouse configuration.

A 240-second diagnostic recording includes the failed initial allocation and
the later warehouse trials. The largest simultaneous Docker working-memory
sum across the warehouse trials was 4.251 GiB. The final spawn/configuration
interval in that recording sampled up to 3.726 GiB; charged/reclaimable model
cache varied during the build and trials. Use 4.25 GiB as the observed
conservative working-memory figure, not as a whole-PC requirement.
Final-container cache-inclusive cgroup peaks were approximately 3.000 GiB
inference, 1.188 GiB simulation, and 0.580 GiB application. Their sum is
4.768 GiB; individual peaks are not necessarily simultaneous. Inference
had limit-reclaim events, but no OOM.

The first close-up object request failed safely for insufficient valid depth.
Moving the initial robot pose farther back gave a full-body view and the
subsequent real task passed. General VLM accuracy and arbitrary warehouse
objects remain unbenchmarked; these earlier results validated visible-object navigation before search was added.

The complete 8 GB AMD PC acceptance test is still outstanding. Host-wide
usage reached 15.130 GiB with unrelated workloads/builds and pre-existing
swap, so this host cannot prove that the entire application, OS, browser,
and optional GUI fit an 8 GB physical machine. GUI usage was measured
separately from the headless three-container recording.

Evidence in ignored artifacts/: warehouse-verification-final.log,
warehouse-sensors-final.log, warehouse-camera-final.jpg, warehouse-home.json,
warehouse-cancellation.json, warehouse-poses.txt, warehouse-stats.txt,
warehouse-resources.jsonl, warehouse-inference.log,
warehouse-final-mock-verification.log,
warehouse-gui-delivery-screenshots/, and warehouse-gui-memory.txt.

## Earlier small-room validation

Validated on 2026-10-04 in this checkout using Docker on an Intel Core
i7-13650HX x86-64 development host with approximately 24 GB installed RAM.
The intended deployment remains an AMD x86-64 PC with 8 GB RAM and AVX2.
The physical 8 GB AMD machine acceptance test has not been performed.

## Completed checks

- Native Jazzy colcon build: all six packages passed. Both Docker images built.
- Geometry regression suite: 13 tests passed inside the ROS image. Includes
  calibration, box bounds, valid depth, hollow chair/table foreground selection,
  sparse noise, mixed-depth rejection, projection, and stand-off geometry.
- Model files downloaded at a pinned revision and SHA-256 verified.
- Mock HTTP → ROS action → navigation integration passed, including a missing
  object, concurrent-request rejection (HTTP 409), and confirmed cancellation.
- Real Gazebo sensors delivered RGB, registered depth, calibration, odometry,
  scan, TF, and advancing simulated time. A rendered camera image was inspected.
- Mesa reported llvmpipe and no acceleration. No GPU devices were requested;
  llama.cpp ran with zero GPU layers and vision-projector offload disabled.
- Real Nav2 reached the manual map goal (1.0, 0.0).
- Real Qwen inference located the red chair and blue table in separate requests;
  depth and TF produced approach poses, and Nav2 returned SUCCEEDED (status 4)
  for both. Return-home navigation also passed.
- Cancellation of a real return-home Nav2 goal returned CANCELED (status 5)
  and the application reported confirmed cancellation.
- Compose configuration, browser JavaScript syntax, and robot/world XML passed
  static checks. Camera and HTTP integration were exercised; interactive browser
  clicks and browser layout were not tested because no browser was available.

The original robot tipped during turns. Front and rear caster supports and
bounded drive acceleration corrected that behavior. Regulated Pure Pursuit
with rotate-to-heading reached the tested goals. AMCL uses base_footprint and
Nav2 servers receive the complete nested costmap configuration as standalone
processes. These results use real simulation odometry and localization.

## Memory and latency

Limits stayed at 3 GiB inference, 1 GiB simulation, and 768 MiB application/Nav2;
combined limits are 4.75 GiB. Swap limits equal memory limits, disallowing
container swap. Each container reported zero swap usage, zero OOM events,
zero OOM kills, and OOMKilled=false after the object-navigation tests.

A 240-second recording spanning real chair navigation, return home, and table
inference observed a maximum simultaneous Docker working-memory sum of
**3.666 GiB**. Docker's reported working memory excludes reclaimable file cache.
Individual cgroup lifetime peaks, which include charged cache, were:

- Inference: 3.000 GiB.
- Simulation: 0.647 GiB.
- Application/Nav2: 0.372 GiB.

Their sum is 4.019 GiB; these individual peaks need not occur simultaneously.
Inference reported memory-limit reclaim events (`memory.events max = 1774`),
but no OOM. Its cache-inclusive peak reached the configured ceiling; it does
not have demonstrated cache-inclusive headroom under that ceiling.

Chair inference took approximately 47 seconds with four inference threads
on this host. This is a latency sample, not an AMD CPU performance guarantee.
Allow time for image inference before expecting navigation to start.

Host-wide usage peaked at 13.647 GiB with approximately 3.6 GiB of pre-existing
host swap in use. This host runs unrelated applications and containers; those
numbers cannot establish that the whole demo PC fits within 8 GB. The project
containers ran without swap, but the OS, browser, Docker overhead, cold model
loading, and sustained simulation performance must still be measured together
on the target 8 GB AMD machine. Simulation real-time factor was not benchmarked.

## Local evidence and reproduction

Generated logs and model assets are ignored by Git. Evidence from this run is
in `artifacts/`: `simulation-verification.log`, `table-verification.log`,
`home-after-chair.ndjson`, `real-cancellation.json`, `manual-nav.log`,
`mock-verification.log`, `camera-later.jpg`, and `resources-final.jsonl`.

Follow the commands in [README](../README.md) to rebuild, run the mock checks,
launch the simulation, verify real navigation, and measure the target machine.
These historical runs required visible targets. The new bounded search is described
in README; two successful objects are not an accuracy benchmark.


## Bounded object search (2026-10-04)

The navigator now checks the current view, scans eight headings while stopped,
then visits up to three connected, clearance-safe map viewpoints. Nav2 owns all
motion. Each view requires a new stationary RGB-D frame. A fully framed candidate
requires a separate cropped-image identity confirmation before depth projection
and approach. Its final form describes the crop without naming the target, then
normalizes common object-class synonyms and checks requested attributes. Unknown
classes fall back to a short text-only comparison. The 900-second search budget
reserves both visual-call timeouts plus the optional 15-second text comparison.

- All 22 geometry, map-connectivity, clipped-box, and identity-contract tests passed
  in the rebuilt ROS image.
- Final mock HTTP → ROS integration passed: a hidden fixture was found after
  turning; an absent object exhausted eight views across two configured viewpoints;
  concurrent requests returned HTTP 409; approach and search cancellation returned
  action status 5. Mock configuration uses four headings and one map location.
- The real CPU model/Gazebo search test, before the final identity-check refinement, began with TurtleBot 4 facing away from the person.
  The first two views produced boundary-clipped shelf detections, which were
  skipped. The third view showed the actual person, produced normalized box
  `[343,161,420,562]`, and passed cropped identity confirmation. Nav2 succeeded
  with action status 4 at target `(-0.0843, -0.8152)` metres after 224.4 seconds.
  Saved third-view and arrival images were inspected and show the person.
- The final rebuilt application also passed the real HTTP → RGB-D detection →
  independent crop description → class/attribute check → Nav2 pipeline at home:
  normalized person box `[451,161,519,562]`, target `(-0.0816,-0.9332)`, and
  successful action status 4. This final run validated the revised checker
  integrated with navigation; the preceding rotated-view search run validated
  search motion, with the earlier checker.
- The final identity checker was tested directly on saved real camera crops:
  floor markings were labelled "yellow pen" and rejected as a person; the actual
  person was labelled "man in purple shirt and khaki shorts standing in front of
  an orange door" and accepted. This tests the same model and crop-check function
  used by the navigator. Descriptions themselves can still be wrong.
- A map-selected viewpoint at `(-5.9950, -0.7450)` was reached by real Nav2 in
  Gazebo, followed by a successful return home. This was an isolated Nav2 action
  test of viewpoint reachability; the automatic transition to mapped search was
  covered by the mock integration.
- Earlier trials exposed shelf/floor false positives. Navigation success alone
  was insufficient evidence that the requested object had been found; these trials
  motivated the framing and identity checks. The small VLM can still misidentify
  objects, and this is not an accuracy benchmark.

Evidence: `artifacts/search-real-verification.log`, `search-view-1.jpg` through
`search-view-3.jpg`, `search-person-arrival.jpg`, `search-final-mock-verification.log`,
`search-identity-verification.log`, `search-map-navigation.log`,
and `search-confirmed-resources.jsonl`. The initial failed trials are retained in
`search-initial-false-positive.log` and `search-clipped-only-verification.log`.

Whole-warehouse coverage and a physical 8 GB AMD PC remain unvalidated. This is
bounded search on an existing map, not SLAM or an exhaustive search guarantee.


During a 120-second measurement of the deployed preset, the three demo containers
peaked at a sampled combined Docker usage of 4.131 GiB. Cgroup peaks were about
3.000 GiB inference, 1.218 GiB simulation, and 0.450 GiB application (individual
peaks are not necessarily simultaneous). Each reported zero OOM/kill events and
zero container swap. Inference reclaimed memory at its 3 GiB limit. The host also
ran unrelated applications and an isolated mock-test container during part of the
measurement, so host-wide figures do not validate an 8 GB PC. See
`search-deployed-resources.jsonl` and `search-delivery-memory.json` for the raw data.

## CPU/GPU selection (2026-10-04)

The CUDA image was built and tested on an NVIDIA RTX 4060 Laptop GPU (8 GB
VRAM), driver 580.173.02, compute capability 8.9. Both inference images use the
same pinned llama.cpp revision and Qwen2-VL model/projector files.

- `bash scripts/runtime/run_demo.sh --device gpu` started CUDA inference. The model
  process used 2,518 MiB VRAM after loading and 2,614 MiB during the test.
- With the robot first rotated away from the standing person, the HTTP/ROS
  verification required search motion and multiple camera checks. Detection,
  cropped identity confirmation, and Nav2 approach completed with action status
  4. The resulting approach target was approximately `(-0.071, -0.834)`.
- A CPU switch attempted during that request exited with the active/moving
  guard message, without replacing inference.
- After completion, `--device cpu` replaced inference with the CPU image and
  removed Docker GPU device reservations. Simulation and application container
  IDs stayed identical, the application remained ready, and a subsequent home
  request succeeded with action status 4.
- The CPU image rejects GPU mode without a CUDA device. The CUDA image started
  without Docker GPU access also exited unsuccessfully (missing host
  `libcuda.so.1`); it did not fall back to CPU inference.
- Shell syntax and resolved CPU/GPU Compose configurations passed validation.

During the GPU portion of the resource capture, 15 samples peaked at a combined
Docker memory usage of 2.147 GiB across the three services, in addition to GPU
VRAM. The capture then includes the switch back to CPU; its final cgroup peaks
must not be interpreted as GPU-only measurements. This was a 24 GB Intel host,
so it does not validate a physical 8 GB AMD PC.

Evidence: `artifacts/gpu-search-verification.log`, `gpu-inference.log`,
`gpu-turn-away.log`, `gpu-vram.txt`, `gpu-mode-resources.jsonl`,
`gpu-active-switch-guard.log`, `gpu-no-device-guard.log`, `cpu-mode-switch.log`,
`gpu-ros-container-ids.txt`, `cpu-ros-container-ids.txt`, and
`cpu-switch-home.jsonl`. The demo was stopped after verification.

## Phase 1 measurement: VLM coordinate convention (2026-11-26)

Environment: host GPU NVIDIA GeForce RTX 5070, 12 GB (the earlier runs above used an
RTX 4060 with 8 GB). Pinned container `ollama/ollama:0.40.18`; `ollama --version` reports
`ollama version is 0.40.18`. Models in the volume: `qwen3-vl:latest`, `qwen3-vl:4b-instruct`,
`qwen2.5vl:3b`.

Method: `scripts/spikes/measure_image_factor.py` draws six white rectangles at known pixel positions
on a 320x240 frame (the size the navigator sends) and asks the model for each box with the
navigator's prompt.

Findings:

- `qwen3-vl:latest` (thinking model): the response `content` stayed empty at 128 and at 1024
  tokens; all output went to a `reasoning` field. The navigator would receive no box from this
  tag. This contradicts the earlier validation runs, which must have used a different tag.
- `qwen3-vl:4b-instruct`: returns a JSON box at once. Its boxes match **0-1000 normalized**
  coordinates of the image: mean error 3.7 px, maximum 9 px. Interpreting them as pixels of the
  resized frame (factor 28 or 32) gives a mean error of about 62 px, so the resize factor is
  not the dominant effect for this tag.
- The measured factor does not decide the constant. The coordinate convention depends on the
  model tag.

Open: the convention of `qwen3-vl:latest`, which returns no content. Recheck it once its
reasoning can be disabled or its token budget is large enough. The application does not use this
tag: `compose.yaml` and `.env.example` default to `qwen3-vl:4b-instruct`, and detection stays on that tag.

## Mission assistant in the container (2026-11-26)

Environment: host GPU RTX 5070 12 GB; `application`, `gateway`, `simulation`, `inference` running with `workshop.sh start gpu`.

| Check | Result |
|---|---|
| HTTPS login (self-signed certificate for 192.168.1.50), wrong PIN 401, right PIN 200, plain HTTP refused | Pass |
| Create mission and plan two stops (Nav2 path check per stop, `/map` latched QoS) | Pass after fixing the map subscription QoS |
| Approve, run in simulation, both stops reached | Pass (`navigate_to` ok for stop 1 and stop 2) |
| Photos saved from the camera at each stop | Pass |
| Classification | Runs, but the default label is `red chair` because the mission text does not name labels: defect, to fix |
| PDF report written (hash printed) | Pass |
| Test email (port 465, implicit TLS) to the sender address | Pass. Port 587 is blocked from this host. |


## 2026-11-28 simulation checks (rebuilt image, warehouse only)

- Rebuilt the ROS image after moving scripts, removing the room scene, and the direct-path change.
- `verify_demo --mode simulation`, blue barrel: pass ("Navigation complete.").
- `verify_demo --mode simulation`, red chair (about 11 m from home): first run failed with "Insufficient valid depth" (depth is accepted to 8 m). After the closer-approach change, pass.
- A malformed model answer during search ended the whole search; it now skips that view. Covered by a unit test.
- Agent trial, red chair, one trial: done, error 0.288 m, 497 s.
- Simulated mission through the gateway: done, PDF 4 pages with 2 photos; emailed once after approval.
- Partly mapped exploration (offline): full coverage of the unknown east half, 137–158 viewpoints (downsampled map, simplified sensing).


## 2026-11-28 agent through the gateway (epic 2.3)

- Gateway to agent bridge: reachable; a call without the token returns 401.
- Live mission "find the red chair and come home": created (goal: red chair; home dock as the final zone step),
  approved, run. Done. Red chair stored at (7.8, -1.6); truth (8, -2): about 0.3 m. Missions that ended before
  this run are kept in the gateway's journal.
- Earlier failed attempts on this path, fixed in code: the zone table was missing in the client (agent thread
  crashed silently); robot errors were reported as 400; scans failed when the chair was beyond the depth range.


## 2026-11-28 agent trial set through the gateway (5 missions, "find the red chair")

| Trial | State | Stored position | Error (m) | Coded rejections | Note |
|---|---|---|---|---|---|
| 1 | done | (5.6, -1.0) | 2.6 | DEPTH_INVALID | 441 s, full search |
| 2 | done | (5.5, -1.2) | 2.6 | none | first look at the start pose |
| 3 | done | (5.5, -1.2) | 2.5 | none | same |
| 4 | done | (5.5, -1.2) | 2.4 | none | same |
| 5 | done | (5.5, -1.2) | 2.4 | none | same |

Result: 0 of 5 within 0.5 m. Failure: the detector labelled a background object next to the yellow box
(6, -1) as the red chair, and the identity check accepted it. The saved photo shows no red chair in
frame. The two-sighting rule does not catch it, because a static false object agrees with itself.
Earlier live runs of the same path stored (7.8, -1.6) and (7.8, -1.7). The cause of the change is not
yet identified; the identity check and detector prompt were not changed today.

Fixed today on this path: the agent lock stayed held after an agent mission finished (the next mission
was refused with 409). Whisper (faster-whisper, small) downloaded and loaded in the audio container; transcription
of real speech is not yet tested.


## 2026-11-28 agent trial set after the close-range rule (option 2)

Rule: on the robot, a sighting is stored only from within 2.0 m. A farther sighting makes the robot move to
1.5 m in front of it and look again (once). Earlier set (same path, before the rule): 0 of 5 within 0.5 m.

| Trial | State | Error (m) | Coded rejections | Note |
|---|---|---|---|---|
| 1 | done | 0.283 | DEPTH_INVALID | full search from the previous end pose, 471 s |
| 2 | done | 0.447 | none | started next to the chair, 30 s |
| 3 | done | 0.510 | none | started next to the chair, 30 s; misses the gate by 0.01 m |
| 4 | done | 0.316 | none | started next to the chair, 30 s |
| 5 | done | 0.412 | none | started next to the chair, 30 s |

Result: 4 of 5 within 0.5 m. Caveat: only trial 1 exercised the search; trials 2 to 5 measure the store step
from a short distance, not the search. Set-up for a fair set: each trial should start from home.

Identity check on saved photos (before the rule): the saved photos carry the detection box, so the confirm step
rejects them ("red rectangular frame"). They cannot be used as evidence of identity. A clean frame from the
robot's pose at the time showed no red chair, and the model answered "not found" correctly.


## 2026-11-28 fair trial set (from home) and the decoy diagnosis

- Trial 1: done, error 0.361 m (pass). Trial 2: done, 2.417 m (fail). Trial 3: done, 2.508 m (fail).
  Trials 4 and 5 were not run: the test script's gateway session expired (30 min). Fixed: the script renews it per trial.
- Diagnosis, from a clean colour and depth frame at the end pose of trial 3: the identity check is right. A red
  chair is in view, partly hidden by the yellow box in front of it. The box's nearest depth is 2.61 m (the yellow
  box); the chair's back is at 4.96 m. The stored position is the yellow box's, so the error is about 2.4 m.
- Tried: reject a view when a box contains a far depth layer. It also rejects hollow chairs, whose background
  shows through the gaps (the existing test `test_hollow_object_uses_foreground_instead_of_background_at_box_centre`
  encodes that case). Reverted. A fix needs a labelled set of partly hidden and hollow-chair frames.


## 2026-11-28 labelled frames around the red chair (sim)

Collected with the robot's own camera (colour and aligned depth) at 16 positions; labels by eye from the
contact sheets, plus the agent's detect and confirm steps. Files: `artifacts/labelled/` (git-ignored).

| Label | Frames | Detected and confirmed | Far share in the box (behind the nearest surface) |
|---|---|---|---|
| visible, unhidden | f01, f02, f09, f10, g05, g06 | 6 of 6 | 0.055 to 0.127 |
| partly hidden by the yellow box | g02, g03, g04 | 0 of 3 (no box) | not measured (no box) |
| partly hidden, detected (trial 3 end) | identity_check/depth_trial3_end.npy | yes, box 191..227 | 0.41 (nearest 2.61 m, far 4.96 m) |
| not in view | f04, f05, f07, f08, g01 | none | not applicable |
| partly in view at the frame edge | f03, f06 | f06 box touches the edge (rejected by the complete-box rule) | not applicable |

Reading: a far share threshold of 0.25 separates the visible frames (max 0.127) from the one detected occluded
frame (0.41). Only one occluded, detected frame exists, and the synthetic test "hollow object" uses 0.52, which
no real frame shows. Not shipped: needs more detected occluded frames to set the threshold, and the synthetic test
must then be reconsidered.


## 2026-11-28 fair agent trial set (5 missions, each from home, full search)

Changes in this set: close-range storing (2.0 m, approach to confirm far sightings) and the partly-hidden
rule (refuse a box with more than 20% of its pixels behind the nearest surface).

| Trial | State | Error (m) | Time (s) | Coded rejections |
|---|---|---|---|---|
| 1 | done | 0.316 | 547 | DEPTH_INVALID |
| 2 | done | 0.447 | 502 | DEPTH_INVALID |
| 3 | done | 0.316 | 546 | DEPTH_INVALID |
| 4 | done | 0.412 | 555 | DEPTH_INVALID |
| 5 | done | 0.424 | 518 | DEPTH_INVALID |

Result: 5 of 5 within 0.5 m (mean 0.39 m). Limits: simulation only, one set of five, the agent sees the chair at
about 0.3 to 0.45 m with a systematic offset of the same sign. Threshold 0.2 is set between labelled groups (visible
0.055 to 0.127; hidden 0.28 and 0.41); it needs more labelled frames to confirm.
Regression fixtures: `src/vlm_nav/test/fixtures/` (visible chair, partly hidden chair).

## 2026-11-28 packages on CMake (setup.py removed)

- vlm_nav, vlm_nav_web, vlm_nav_demo and vlm_nav_bringup now build with CMakeLists.txt (ament_cmake with
  ament_cmake_python). Their console scripts are files in scripts/ and install as before.
- Image build: all packages built (colcon). `ros2 pkg executables` lists agent_bridge, navigator, web_bridge,
  check_ros, fixture, mock_inference.
- Stack: ready, all checks true; the agent bridge refuses calls without the token (401).


## 2026-11-28 agent PDF report

- A finished agent mission now builds its PDF from its landmarks (one page each, with the photo and the SHA-256).
- Live run "find the red chair": PDF written (3 pages, 87 KB, photo on page 2). Landmark at (8.32, -1.98), about 0.33 m from (8, -2).
- The photo was not reachable from the gateway before: the application and gateway now share the `agent-photos` volume
  (read-only in the gateway). The report now says "not readable" instead of "no photo was taken" when a path exists but the file does not.
- Confidence is shown as "-" for agent landmarks: the agent confirms by two sightings and measures no score.


## 2026-11-28 speech transcription (generated samples)

- Samples made with Piper (en_US lessac, es_ES davefx) in `artifacts/speech/`.
- Defect found: faster-whisper 1.2.1 failed (HTTP 500) with PyAV 19 (`av.open(metadata_errors=...)` removed).
  Fixed by pinning `av==13.1.0` in `audio/requirements.txt`; audio image rebuilt.
- Results via `/transcribe`: English "Find the red chair and come home." -> exact (0.996 confidence).
  Spanish "Busca la silla roja y vuelve a casa." -> "busca la silla roja y vuelve a casa." (0.999; lowercase only).
- Not yet: real human speech, noisy speech, and the gateway/page path (no voice input route exists yet).


## 2026-11-28 voice: real human speech, noise, and the page

Test set: 10 public recordings (VoxForge "mfread" English prompts, GPL, kept local in `artifacts/speech/human/`,
not redistributed). Each clip also made as white noise at 10 dB, fan-like noise at 5 dB, three speakers as babble
at 5 dB and at 0 dB. Reference text from the PROMPTS file; word error rate (WER).

| Condition | Direct to audio service | Through the gateway route |
|---|---|---|
| clean | 0.008 | 0.008 |
| white noise, 10 dB | 0.013 | 0.013 |
| fan-like noise, 5 dB | 0.013 | 0.013 |
| babble (1 speaker), 5 dB | 0.132 | 0.132 |
| babble (3 speakers), 0 dB | 0.658 | 0.672 |

Page (headless Chromium, fake microphone fed with clean clip cc001): hold the mic button, release; transcript
"Well, here's the story for you. Sarah Perry was a veterinary nurse." in the box. The fake device loops the file,
so the recording repeats a phrase at the end; the real microphone does not.

Defect found and fixed: audio image failed with PyAV 19 (pinned av 13.1.0); GPU start switched speech to CUDA, which
the image cannot load, so speech stays on the CPU in GPU mode (`compose.gpu.yaml`).

Demo start: `run_demo.sh` now starts the speech service with the rest of the stack.


## 2026-11-28 speech on the GPU (with CPU fallback)

- Audio image now carries the CUDA 12 libraries (nvidia-cublas-cu12 12.9.3.13, nvidia-cudnn-cu12 9.28.1.4) and the
  loader path. `AUDIO_DEVICE=cuda` loads on the RTX 5070; `/health` reports `device`, `requested_device` and `fallback_reason`.
- If CUDA cannot load, the service runs on the CPU and says why (unit test with a stand-in engine).
- Timing, one 6.6 s clip: GPU 0.41 s, CPU 2.8 s. Same transcript on both.
- Default (no overlay) stays on the CPU; `compose.gpu.yaml` sets `cuda`.


## 2026-11-28 speech output (Piper) round trip

- `/speak` in the audio service now uses Piper (piper-tts 1.8.0). Voices: en_US lessac medium, es_ES davefx medium,
  downloaded on first use into the `vlm-workshop-piper-voices` volume.
- Round trip: "Find the red chair and come home." -> speech -> transcript "Find the red chair and come home." (0.994).
  "Busca la silla roja y vuelve a casa." -> speech -> transcript "busca la silla roja y vuelve a casa." (0.997).
- A voice that cannot be loaded returns HTTP 503 `SPEECH_UNAVAILABLE` (unit test), instead of a crash.
- Not yet: the web page does not speak answers aloud; the gateway has no speak route.


## 2026-11-28 goal planning: 4B against 8B on ten phrasings

Same goal prompt, temperature 0, scored against the expected targets and final steps.

| Model | Parsed | Correct | Mean time |
|---|---|---|---|
| qwen3-vl:4b-instruct | 9 of 10 | 9 of 10 | 3.7 s |
| qwen3-vl:8b-instruct | 9 of 10 | 9 of 10 | 2.3 s |

"find the red chair and come home" is correct with both models (the worked example and the zone repair fixed the
earlier refusal). The one refusal on both: "go home" with no object, which is refused by design (a mission must name an object).
Decision: keep qwen3-vl:4b-instruct for planning. The 8B model (6.2 GB) gives no gain here; it can be removed with
`ollama rm qwen3-vl:8b-instruct`.


## 2026-11-29 mapping mode (epic 5.3 preparation, no robot motion yet)

- `MAPPING=true` starts slam_toolbox (its own launch file, active), skips the fixed map and AMCL, and uses
  `warehouse_mapping.yaml`. `/map` is published from the laser.
- The earlier "nav2 not ready" was not a discovery problem: the navigator required the AMCL node, which mapping mode
  does not run. With the mapping parameter file the status reports ready (nav2 true).
- Not yet run: the exploration itself (the robot moves through the unmapped area; needs the operator's confirmation).


## 2026-11-29 exploration on a live SLAM map (epic 5.3): result and status

- Run: slam_toolbox in mapping mode, robot at spawn, agent "find the red chair". The run did not explore:
  one "move", then "no unexplored viewpoints left". Map stayed at 287 cells (0.7 m^2). Odometry: the robot did not move.
- Found: the explorer accepted frontier targets next to the robot (a move there covers no new ground), and the
  one-metre spacing then ran out. Fixed: frontier targets closer than 1.5 m are skipped on the robot (unit test).
  Side effect: this rule also applies in normal mode; the warehouse trials must be repeated to confirm.
- Not solved: slam_toolbox does not process the laser scans. Checked: scans valid (125 returns, 1.3 to 12 m),
  frames right (rplidar_link, base_link, odom), QoS compatible, parameters right. Its scan visualisation topic is silent,
  and debug logging shows no scan processing. Cause not found.
- Stack returned to normal mode (MAPPING=false): ready, no SLAM node.
- The three exploration trials were not completed; no exploration result is claimed.


## 2026-11-29 regression: fair five-mission set from home (normal mode, after the explorer change)

| Trial | Error (m) | Time (s) | Note |
|---|---|---|---|
| 1 | 0.300 | 548 | |
| 2 | 0.412 | 534 | |
| 3 | 0.300 | 580 | |
| 4 | 0.361 | 530 | |
| 5 | 2.126 | 486 | stored the yellow box region (6.4, -0.6) as the red chair |

Result: 4 of 5 within 0.5 m (the 2026-11-28 set was 5 of 5). Trial 5: the partly-hidden rule refused the first view
(42% of the box farther), then a later look matched the yellow box as the red chair. The rule reduces the decoy
errors but does not remove the identity error. Open.


## 2026-11-29 identity diagnosis: clean frames and decision records

- Each sighting now writes three files: `<name>.png` (boxed, as before), `<name>_clean.png` (the frame the model saw,
  no drawing) and `<name>.json` (label, box, the identity answer, robot pose). Module: `vlm_nav/photos.py`; test added.
- Offline check on the labelled frames (before this change): true chairs are confirmed as "red chair"; partly hidden
  chair confirmed; three non-chair detections rejected. The yellow-box decoy of trial 5 is not in that set.
- The stricter identity check is not changed yet: the evidence for it is the next decoy frame, which the new files will hold.


## 2026-11-29 settings panel (web page)

- Card on the page: report recipient and sender address; loads the saved values on sign-in and saves them with a confirmation.
- Refuses a bad address (400, the saved value stays). Gateway test added.
- Browser check at 390 px: loads, saves, no horizontal overflow.


## 2026-11-29 plain HTTP refusal (epic 8.5)

- Live: plain `http://192.168.1.50:8443/api/status` gets no HTTP response (curl exit 56, code 000); the same port over
  HTTPS answers 401 without a session.
- Launcher: `tls_context` allows plain HTTP only on loopback; a LAN address without the certificate and key exits with
  "Refusing plain HTTP". Test added (404 tests pass).


## 2026-11-29 clean-checkout test

- Copy of the repo without git-ignored files (no .env, certs, data, artifacts, .venv, build output): 160 files.
- Compose config valid with `.env.example` copied to `.env`. Every Dockerfile COPY source exists. Every script and
  source path named in the docs exists.
- Fresh virtualenv from `scripts/dev/setup_venv.sh`: lint passes and 404 tests pass.
- Gap found and fixed: `scripts/dev/requirements-dev.txt` did not list the lint tools (pyflakes, pycodestyle, black).


## 2026-11-29 speech output in the web page

- `/api/voice/speak` (session required; text and language checked; WAV returned; nothing stored) and a "Read latest aloud"
  button under the timeline. Page test: 200, audio/wav, 73 KB, the audio plays.
- Round trip through the page: transcribed as "Find the rich here and come home." Direct speech output for the same
  sentence transcribed as "rich heir", "red chair" on separate runs. The synthesis varies between runs (Piper's
  random voice noise); the page path is not the cause. Open: fix the voice noise setting for repeatable output.
- Gateway test added (405 tests pass).


## 2026-11-29 decisions and the identity run

- Explorer rule (frontier targets at least 1.5 m from the robot): kept. Effect on the warehouse set recorded above (4 of 5, decoy).
- qwen3-vl:8b-instruct: nothing in the code or config used it; removed from the inference server.
- Voice: Piper with `noise_scale=0` and `noise_w_scale=0` gives identical audio on repeat runs; service rebuilt; transcripts
  "Find the red chair and come home." (exact, 3 repeats) and "Busca la silla roja y vuelve a casa." (correct).
- Identity run (normal mode, five missions from home): 5 of 5 within 0.5 m (0.28 to 0.32 m). No decoy this time, so
  8 sightings have a clean frame and a decision record (`*_clean.png`, `*.json`); no evidence yet for a stricter check.


## 2026-11-29 attribute accuracy on labelled frames (epic 4.2)

Question per frame: is the red chair in view? Decision: the agent's detect and confirm steps (colour and class).
Truth: from the labelled contact sheets. 26 frames: 11 with a red chair (6 clear, 5 partly hidden or at the edge),
15 without (no chair, blue chair, red object that is not a chair, yellow box).

| | Truth: red chair | Truth: none |
|---|---|---|
| Decision: accepted | 7 (TP) | 0 (FP) |
| Decision: refused | 4 (FN) | 15 (TN) |

Precision 1.00, recall 0.64, accuracy 0.85. Misses: partly hidden chairs (g02, g03, g04) and one at the frame edge (f03).
f06 (chair at the frame edge) counts as accepted here because this check skips the complete-box rule; the robot applies
that rule and would refuse it, which would lower recall to 0.57. Relation accuracy ("on", "near"): geometric rules,
covered by unit tests; not measured on perception. Scores saved in `artifacts/labelled/attribute_eval.json`.


## 2026-11-29 second chair layout (sim): red chair at (-1.0, 4.5), behind the start

- Spawn checked in the simulator: demo_red_chair at (-1, 4.5). Open floor, 0.5 m clearance on the warehouse map.
- Trial 1 (from home): paused after 1537 s with no chair found. The robot made about 25 viewpoint moves; many looks
  reported DEPTH_INVALID and some navigation failed; the chair was never seen. Second trial stopped by the lock (409),
  because a paused mission keeps it. The gateway was restarted to clear the lock (missions are held in memory).
- Open: why the search did not look toward the chair (coverage or visibility of the viewpoints near it). Not diagnosed.


## 2026-11-29 search coverage for the second layout (offline, no robot motion)

- Search viewpoints on the warehouse map (spacing 3.0 m, clearance 0.45 m, from the start (-3, -1)): the first points are
  (-3.1, 2.0), (-6.1, 2.0), (-6.1, -1.0). Raising the viewpoint limit from 3 to 12 adds no point nearer the chair.
- The nearest viewpoint is (-3.1, 2.0), 3.26 m from the chair, with a clear line of sight on the map, inside the 4 m range.
- So the plan covers the chair. The miss is one of: the robot never reached that viewpoint, or it reached it and the
  detector did not find the chair (many DEPTH_INVALID looks in the trial). Which one is not yet known; a robot check
  from that viewpoint would tell.


## 2026-11-29 robot check at the viewpoint (-3.1, 2.0), second layout

- The robot reached (-3.03, 1.79). A single frame faced away from the chair.
- A scan at eight headings (45 degrees apart): heading 1 detects the red chair and the identity check confirms it. The
  other seven headings show no detection.
- So the viewpoint sees the chair and the detector finds it when the robot looks in the right direction. The missed trial
  likely did not reach or scan from this viewpoint (the trial had navigation failures and does not record positions).
  Next: record the robot's pose with each move in the mission log, then repeat the trial.


## 2026-11-29 cause of the second-layout miss (partly-hidden rule)

- At the heading where the red chair is detected and confirmed (scan heading 1), the partly-hidden rule refuses the box:
  30% of the box is behind a nearer surface; the threshold is 20%. So the chair is never stored from this viewpoint.
- The same rule that refused the decoy in the first layout also refuses this real chair. The threshold trades decoy
  errors against missed partly hidden chairs. Decision needed: threshold, or a closer look before refusing.


## 2026-11-29 second layout with the closer look (option 3)

- Change: a partly hidden sighting makes the robot move 1.5 m toward it and look again, once.
- Trial 1 (from home): paused after 1522 s, chair not found (same as before). The closer look is not logged, so it is
  not known whether it ran. Trial 2 stopped by the lock (409); the gateway was restarted to clear it.
- Result: the closer look did not solve the second layout. Next step is to log each closer look (its position, the
  answer and the result) to find out why the chair is still not stored.


## 2026-11-30 second layout, five-mission set after the footprint fix (0.33 m)

- Changes in this set: footprint radius 0.28 -> 0.33 m (both costmaps, collision monitor no longer blocks turns);
  partly-hidden rule counts the largest far region (threshold 0.15); closer look logs and saves frames.
- Result: 0 of 5 found the red chair. Each mission paused after about 1,500 s, with DEPTH_INVALID,
  TASK_NAVIGATION_FAILED and TASK_TARGET_NOT_FOUND as the rejections. Trial 3 start_home_ok was false.
- Trial 1 of the set was not retried; trials 2 to 5 ran with a gateway restart before each (lock).
- The navigation to the viewpoint (-3.1, 2.0) works (checked by hand). The rest of the search does not yet.
  Cause not established.


## 2026-11-30 second layout: approach step for beyond-range sightings (one trial)

- Change: a DEPTH_INVALID sighting makes the robot move 4 m toward it, once, then look again.
- Result: 0 of 1 found. The depth rejections are gone from this run (no DEPTH_INVALID), but the run ended with
  "I have searched all viewpoints but couldn't" after 15 viewpoint moves and 16 looks, each reporting "no target in view".
- So the chair was never accepted at any viewpoint in this run. Looks that see nothing are not saved, so the cause
  (detection, identity check, or the complete-box rule) is not yet known. Next: save a frame for looks with no target
  near the second layout's chair direction.


## 2026-11-30 second layout: first success (one trial, not yet a set)

- Build: approach step for beyond-range sightings (4 m), no-target frames saved. Mission c80e2e2893f7: state done,
  error 0.224 m from the chair (pass limit 0.5 m), 44 decisions, one TASK_NAVIGATION_FAILED.
- Caveat: the previous trial with the same approach step (83c9501fae77) found nothing. The difference is not explained
  by the logging, which does not change behaviour. Run-to-run variation is the likely reason; a five-trial set is needed.
- No-target frames: 140 saved. Mostly "red chair" boxes that touch the image edge (partly visible objects) and
  ObjectNotFound at far viewpoints. Stored in the application container, diagnostics folder.


## 2026-11-30 second layout: five-mission set (fair, from home)

- Build: footprint 0.33 m, beyond-range approach (4 m), no-target frames saved, closer look, region-based partly-hidden rule.
- Results: 2 of 5 pass (pass limit 0.5 m). Pass: error 0.316 m and 0.412 m (both done). Miss: 3 missions paused
  without finding the chair.
- Status: the second layout is partly solved. Not yet reliable: 2 of 5 pass across one set, and the passes are
  close to the limit. The misses are not yet explained.


## 2026-11-30 why three missions paused (second layout, five-mission set)

- Missions 4 and 5 of the set started with start_home_ok false: the robot could not navigate home and started at about
  (0.85, -0.61), where an earlier mission left it.
- From (0.83, -0.64) the explorer finds 0 reachable viewpoints (from home it finds 107), so the search reports
  "no unexplored viewpoints left" after one look. This is the cause of those two pauses.
- Mission 3 started at home; its record was lost to a gateway restart, so its cause is not known.
- Not yet established: why the home navigation fails from that spot. The footprint was enlarged to 0.33 m, which may
  close a passage out of that area. Checking needs robot motion.


## 2026-11-30 second layout: five-mission set repeated (after the backing-out move)

- Start: robot backed out of the pocket by hand (0.5 m), home drive then succeeded. Footprint 0.33 m kept.
- Results: 4 of 5 pass (errors 0.316, 0.300, 0.200, 0.224 m). Trial 3 paused after 2059 s, not found.
- Three passes finished in 310 to 357 s with 11 to 13 decisions, so the chair was seen early.
- Gateway restarts between trials cleared the debug records again; the paused trial's cause is not in the records.


## 2026-11-30 second layout: second five-mission set, with debug records saved before restarts

- Results: 3 of 5 pass (errors 0.316, 0.400, 0.224 m). Trial 4 paused after 39 decisions, not found.
- Trial 5 is not a fair test: it started at (0.85, -0.76), the pocket, so the home drive failed (start_home_ok false)
  and the search found no viewpoints. The pocket was reached by the end of trial 4, which is not cleared automatically.
- Debug records for all five missions are saved in /tmp/claude-1000/debug_records/ (not in the repo).
- Open: the automatic back-out from the pocket is not in the code yet (it was done by hand once).


## 2026-11-30 second layout: five-mission set with the back-out in navigate (0 of 5)

- Trial 1 started at home and paused after 40 decisions, not found.
- Trials 2 to 5 started in the pocket (start_home_ok false): the home drive failed even with one back-out and retry,
  and each paused after 27 decisions with no viewpoints left. The back-out did not get the robot out of the pocket.
- Not yet known: whether back_out moved the robot at all (it logs nothing), and why the drive home still fails.


## 2026-12-01 corrected diagnosis of the "pocket" (read-only checks, no robot motion)

- Live read with the robot parked after the last set: lidar pose (0.73, -0.48), yaw 19.8 deg. The nearest lidar returns are
  0.192 m away and project to map points (0.71..0.74, -0.29): a face of the cardboard box (sim model at (0.5, 0.0)).
  So the robot is parked against the box. The "robot's own body" explanation in earlier entries was wrong.
- Why back_out never moved the robot: it stops at once when any lidar return is closer than stop_range (0.2 m), and the
  box is at 0.192 m. The start pose of trials 2 to 5 is identical to 15 digits, which fits (no motion at all).
- The footprint change (0.28 -> 0.33 m) did not fix the blocked turns. The turn test that passed ran after a redeploy,
  and a redeploy resets the whole stack including the simulation, so the robot was at home, not at the box.
  0.33 m is not shown to be needed; with 0.33 m the robot at 0.19 m from the box is also inside the footprint.
- How the robot ends up against the box is not yet known (last viewpoint, closer look or approach step).
- Fair-trial rule: a trial whose start_home_ok is false is not a valid start and should not count as a miss.


## 2026-12-01 rear-arc back-out test (box spot)

- Robot driven to (0.68, -0.69) against the box, then home drive: ok false, robot ended at (0.98, -0.93), 0.38 m away.
  The planner still reports it cannot plan from (0.98, -0.93) to home, so the retry also failed.
- Not confirmed whether back_out moved the robot (it logs nothing) or the drive moved it partway before failing.
- The step-1 change is deployed, lint and tests pass. The test did not show it clears the spot.


## 2026-12-01 back-out 1.0 m with logging: box spot test (one test)

- From (0.62, -0.62) against the box: the first drive home failed, back_out moved 1.00 m (logged, stopped by distance
  reached), the retry succeeded, and the robot finished at (-2.84, -1.00), 0.16 m from home.
- One test only. Repeat before relying on it.


## 2026-12-01 back-out repeats from the box spot (1.0 m, with logging)

- Repeat 1: from (0.47, -0.69) the drive home ended at (-2.81, -0.95). No back_out log line, so the first drive worked.
- Repeat 2: from (0.58, -0.68) the first drive failed, back_out moved 1.00 m (logged, distance reached), and the retry
  ended at (-2.83, -0.96).
- Across the three tests (1 + 2 repeats): home reached every time, with the back-out needed in two of three.


## 2026-12-01 box-spot test and benchmark smoke invalid: two Nav2 clients at once

- What happened: a three-run box-spot test (drive to (0.62, -0.62), then home) failed every drive, and the robot moved
  from (-1.45, 2.40) to (3.20, 4.44). The benchmark smoke trial earlier the same afternoon aborted with "could not return home".
- Cause (from the logs): a gateway agent-mission trial loop from another session (missions every ~34 min, latest
  9457970fb7f5) was sending Nav2 goals at the same time. bt_navigator logged "Received goal preemption request" before
  almost every goal, so each client cancelled the other's goals. Each failed drive then triggered a 1 m back-out; six
  back-outs in one heading explain the ~5 m drift. Nav2 itself did not drive the robot in that test.
- Ruled out: localization. AMCL (-8.75, -0.77) against Gazebo ground truth (-8.81, -0.84), about 0.09 m. Nav2 reached
  the other client's goals.
- Result: both tests are not valid evidence for or against the back-out. The earlier repeats in this file still stand.
- Actions: the trial loop was stopped (confirmed by the other session); robot motion stopped through the agent bridge
  /stop (the last goal was cancelled at 15:59:10). The container's installed robot_agent.py was restored to the image
  version, and escape.py removed from the install, so the running stack uses the image code again.
- Code changes (source only, not deployed):
  - `navigate` backs out only after a stuck start: a rejected or aborted drive during which the robot moved less than
    0.3 m, at most once per mission. A canceled drive never backs out (`vlm_nav/escape.py`, `should_back_out`).
  - `back_out` chooses the clear side: reverse when the rear is clear, forward when only the front is clear, and logs a
    reason when it does not move (`escape_direction`).
  - Benchmark preflight: refuses to start when another client has an active navigate_to_pose goal (NAV2_BUSY) or the
    AMCL x+y variance is above 0.25 m2 (LOCALIZATION_UNCERTAIN). Live read: 0 active goals, variance 0.048 m2.
- Checks: 12 escape tests pass in the container; lint and the call-style check pass in the .venv; preflight logic checks pass.
- Still to do: deploy the code with an image rebuild, then repeat the box-spot test three times with the robot to itself,
  then the benchmark smoke trial. Not yet shown: that the new rule still clears the box spot.


## 2026-12-01 box-spot repeats with the robot to itself (rebuilt image)

- Setup: image rebuilt with escape.py, the stuck-start back-out rule and the benchmark files; simulation, application and
  gateway containers recreated from it; preflight ok (0 active goals, AMCL variance ~0). No gateway missions during the run.
- Result: 3 of 3 repeats reached the spot beside the box (0.42 to 0.46, -0.74 to -0.78) and then home
  (-2.75 to -2.80, -0.94 to -1.06). Six Nav2 goals in total and no preemption.
- Limit of this result: no drive failed, so no back-out ran. It shows the exclusive-access test passes and the new rule
  does not get in the way. It does not show the back-out clearing the spot; the earlier repeats (2 of 3 needed a back-out)
  remain the only evidence for that.


## 2026-12-01 benchmark smoke trial on the rebuilt stack (blue-barrel-near, one trial)

- Preflight ok (0 active goals, AMCL variance 0.018). The robot had the stack to itself; no gateway missions.
- Result: not found. Status "budget" after 40 steps and 1403 s; no landmark, no position error. 0 of 1.
- From the log lines that were kept: the first look from home (-2.99, -1.01) saw no target; two later drives ended by the
  120 s timeout after the robot had moved 21.4 m and 20.8 m. Neither drive backed out (the new rule: a timeout is not a
  stuck start). The blue barrel is 3.4 m from home, so the search went far from it and never saw it.
- Not known: why the first look from home did not see the barrel. Earlier verify_demo runs found it in the same layout.
  The full decision log was not saved: the runner dropped each trial's log. It now writes it to a .logs.json file beside
  the result. Rerun one trial to capture it before changing any search code.
- Status: one trial, not a baseline. It is the first benchmark data point and it is a failure.


## 2026-12-01 box-spot runs after coordination (three runs, deployed rear-arc code)

- Robot first driven home from (-11.86, 2.22) (far west, after earlier back-outs). Then three runs: drive to the box
  spot (stopped at about (0.53..0.58, -0.73..-0.79), about 0.25 m short of the target), then drive home.
- All three drives home succeeded on the first try (ok true); final positions (-2.79..-2.87, -0.97..-1.00).
- No back_out log line in any run, so the rear-arc back-out was not exercised. Still untested.


## 2026-12-01 second layout: five-mission set (rear-arc back-out code, after the box-spot runs)

- Results: 2 of 5 pass. Trial 2 done, 0.316 m; trial 3 done, 0.224 m. Trials 1 and 4 paused, not found.
- Trial 5 is not a fair start: start_home_ok false, so the home drive failed and the search had no viewpoints.
  By the fair-start rule it does not count as a miss. Its start position was not recorded in this log.
- Trial 1 started at home and paused after a full search; its cause is not in the records (gateway restarts).


## 2026-12-01 second layout: five-mission set with the home-drive retry (trial script)

- Trial script change (scratch script, not in the repo): before each trial, retry the drive home up to twice more
  if the robot is not within 0.5 m of home. All four trials that ran started at home.
- Results: 3 of 4 valid trials pass. Trial 2 done, 0.300 m; trial 4 done, 0.412 m; trial 5 done, 0.316 m.
  Trial 3 paused: 20 moves and 21 looks, every look "no target in view", stopped at the 40-step limit (27 min).
- Trial 1 did not run: HTTP 409, the previous set's paused mission still held the gateway lock (the script restarted
  the gateway only from trial 2). Fixed in a copy of the script that restarts it before every trial. One extra
  trial replaces it.
- Diagnostic gaps found (code not changed; that code is being edited in another session):
  - The no-target frames stop at a cap of 200 per bridge process; the cap was reached before trial 3, so its looks
    were not saved.
  - Two /scan calls failed with HTTP 500. The bridge returns the cause in the response body, but the agent client
    does not read it and nothing logs it, so the cause is unknown. The agent retried and went on.
- Replacement trial for trial 1 (gateway restarted first): done, 0.316 m, 11 decisions, 354 s, started at home.
- Set total: 4 of 5 pass (0.300, 0.412, 0.316, 0.316 m); one miss (trial 3, step limit, chair never seen).

## 2026-12-01 far sightings were dropped on the live path; five-mission sets on both layouts

- Correction to the 2026-11-30 note above: agent_client does read the error body. The two /scan 500s were Ollama failing
  on a frame (HTTP 500 after about 115 generated tokens); a repeat at temperature 0 fails the same way.
- Detection range, robot facing the second-layout chair (4 looks per spot, results identical per spot): 4 m and 6 m
  stored on every spot (3 of 3 each); 8 m on 2 of 3 spots; 2 m on 1 of 3 (edge-clipped box, one 500). From home
  (5.6 m, chair 70 degrees off the start heading) the chair is detected on the 2 to 3 headings that face it. Frame width
  320, 480 and 640 gave the same result on the home frames, so detection range was not the cause.
- Cause of the misses: agent_loop stored or approached only sightings within 4 m. The far-sighting approach ran only
  when executor.confirm_sightings was true, and the gateway's RemoteAgentExecutor has no such flag, so on the live path
  any sighting beyond 4 m was dropped and the log said "no target in view". From home the chair is 5.6 m away.
- Fix: FAR_SIGHTING_M = 8.0. A sighting beyond the store range (2 m with confirm_sightings, 4 m without) and within
  8 m is approached and looked at again. Tests: a chair at 6 m in the non-confirm mode, and the too-far test uses 20 m.
- Also deployed: perception retries a failed model call once at temperature 0.3 and skips that view if it still fails
  (InferenceUnavailable); the no-target frame cap is 200 per mission; diagnostics record the heading.
- Results (rebuilt, gateway restarted before every trial, all trials started at home):
  - Old build, second layout: 0 of 2 (both paused after 39 decisions, about 27 minutes); set stopped.
  - Far-sighting fix that only touched the confirm branch: 0 of 1 (46 decisions); no effect, as expected.
  - Live-path fix, second layout: 5 of 5, errors 0.300 to 0.400 m, 307 to 414 s each.
  - Live-path fix, first layout (8, -2): 4 of 5 (0.224, 0.200, 0.300, 0.283 m). The miss reached a viewpoint 0.7 m from
    the chair, where the detector returned not found or edge-clipped boxes.
  - Two earlier first-layout trials right after the rebuild stopped after 2 to 4 decisions with "no unexplored
    viewpoints left"; search_step returned targets when called by hand from home. Not explained; not seen again in 5 trials.
- Open: a coverage viewpoint can land within 1 m of an object that is not on the map, where the chair is not detected.


## 2026-12-02 navigation dashboard, live-path benchmark runner, and blue-barrel smoke runs

- Page on port 8000 rebuilt as a navigation dashboard: telemetry tiles, readiness lights, agent step strip,
  Nav2 view (static map, global and local costmaps, lidar scan, footprint, particles, planned path, travelled
  trail, detections), camera with the marked frames. It fills the browser window. The step strip and the
  mission chip follow only instructions sent from this page, not gateway missions. Viewed with headless
  Chromium; wheel zoom, drag and full screen were not exercised.
- Dashboard server load: the 320 Hz `/clock` subscription and the multi-threaded executor caused most of it.
  Measured in test copies, one core: original page 47%, new dashboard 70%, single-threaded 36%, without
  simulation time 14%, both 6%. After the rebuild: 5% with no page open, 9% with one page open.
- New runner `scripts/runtime/benchmark_live.py`: scenarios through the HTTPS gateway (the product path),
  gateway restart and drive home before each trial, pass when the stored position is within 0.5 m. VLM latency
  is not recorded. Output under `artifacts/benchmark/`.
- Smoke run 1 (blue-barrel-near, mission 80f3f5238040): failed. Paused after 1447 s and 46 decisions. Replay
  of saved frames: the detector box was on the barrel from about 3.5 m, but the identity check described the
  half-hidden barrel as a panel or door; at 1.2 m the check passed, and the box touched the top edge, so the
  edge rule discarded it.
- Changes (agent path): a box cut only at the top or bottom is used (the navigator keeps the old rule); after
  a refusal farther than 2 m of a candidate with every requested colour, one closer look (at most 3 per
  mission, one per place). The identity check is unchanged.
- Smoke run 2 (mission eaa1eeef62d2): passed. Done in 377 s, 15 decisions, position error 0.25 m. The winning
  box touched the top edge ("blue barrel with black bands"). The closer looks after refusals ran and were still
  refused ("blue cylindrical object with horizontal stripes"). One trial of one scenario; the chair was not
  re-tested.
- Detection marks: one dot per object at the median of marks within 0.5 m, with name, count and best class
  score; red below 0.3, yellow 0.3 to 0.8, green above 0.8 (`vlm_nav/detection_marks.py`). The score is the
  model's answer-letter probability for the class in a multiple-choice question on the crop, averaged over two
  option orders (position bias: the same crop scored 0.99 listed first and 0.11 listed tenth). It is for
  display only, is not calibrated, and does not score colour. On nine saved crops: barrel at 1.2 m 1.00, half
  hidden 0.27 to 0.52, five other objects 0.00 to 0.02; about 0.2 s per score.

## 2026-12-02 detection changes during the first full benchmark attempts

- Full run 1: stopped during trial 2. Trial 1 (31 s) was the unexplained "no unexplored viewpoints left" after the
  home scan right after a rebuild. Trial 2 saw the barrel with score 1.00 in two frames where it was cut at the
  left and at the right edge, and searched on.
- Added (agent path): for a likely candidate that was not used, turn to centre it or drive closer (at most two
  steps per candidate; 10 turns and 5 approaches per mission). A log line records the pose and map when a
  search step finds no viewpoint; the cause is still unknown.
- Full run 2, without similarity: stopped after two trials for a rebuild. blue-barrel-near trials 1 and 2 passed
  (407 s, 0.269 m; 362 s, 0.25 m). Log: `artifacts/benchmark/full-live-2/partial-run-before-similarity.log`.
- Added: similarity between the target and the model's description (its 0 to 9 rating over digit
  probabilities). A description the word rules refuse is approved at 0.8 or more (`SIMILARITY_APPROVE`),
  never against a wrong colour, scenery, "background", or a sitting person for a standing one. This accepts
  more than before. Checked on a handful of phrases only: "blue cylindrical object with horizontal bands" 0.89,
  "blue vertical structure with horizontal lines" 0.78, "blue storage box" 0.61, a yes/no variant scored the box
  1.00 and was not used. Marks show score and similarity; red up to 0.3, yellow up to 0.8, green above.

## 2026-12-02 full live-path benchmark (6 scenarios, 3 trials each)

- Run: `scripts/runtime/benchmark_live.py` through the gateway, with similarity approval active. 12 of 18 trials
  passed (stored position within 0.5 m). About 3.25 hours of trial time. Results and debug archives:
  `artifacts/benchmark/full-live-3/`.

| Scenario | Passed | Trial seconds | Position error, m |
|---|---|---|---|
| blue-barrel-near | 3 of 3 | 61, 407, 347 | 0.32, 0.25, 0.25 |
| cardboard-box-centre | 0 of 3 | 404, 332, 588 | 5.50, 5.58, 9.94 |
| orange-cone-mid | 3 of 3 | 407, 452, 958 | 0.45, 0.32, 0.22 |
| yellow-box-far | 3 of 3 | 603, 1145, 798 | 0.36, 0.32, 0.41 |
| green-crate-remote | 0 of 3 | 1491, 1443, 1443 | nothing stored |
| red-chair-second-layout | 3 of 3 | 152, 422, 249 | 0.22, 0.28, 0.45 |

- cardboard-box-centre: each trial stored a box far from the scenario's one. The warehouse holds many boxes and the
  instruction does not name a unique one. Earlier logs show the central box refused as "brown rectangular object"
  and "two beige panels".
- green-crate-remote: all three ran out of the 40-step budget with nothing stored (task TASK_TARGET_NOT_FOUND).
  Each had 20 looks with no target in view, 17 viewpoint moves and 2 unreachable viewpoints; the application log
  shows navigate timeouts after about 21 m of travel. Whether any viewpoint could see the crate was not checked.
- Three trials per scenario do not establish a success rate. The better-look moves and similarity approval were
  both active; their separate effect was not measured. VLM latency was not recorded.

### Follow-up diagnosis (same day, no robot motion)

- Reset bug: `clear_stop` was never called on the gateway path (only by `run_trials`). Since the application start,
  one back-out, 10 better-look turns, 5 better-look approaches and 200 no-target frames were shared by all missions;
  dashboard marks were not cleared between missions; an operator stop stayed set on the robot side. The application
  log holds exactly 5 approach and 10 turn messages (blue barrel, cardboard box, orange cone, yellow box). So the
  later trials, including all of green-crate-remote and red-chair-second-layout, ran without better looks. This
  corrects the statement above that the moves were active throughout. Fixed: `run_agent` calls `clear_stop` at the
  start of each run. Unit-tested; not yet re-run in simulation.
- green-crate-remote: the model `demo_green_crate` is in the simulator at (-5.0, -0.75). Navigation logs show that
  each of the three trials drove to (-6.00, -0.75) and (-9.03, -0.75), whose goals face east, toward the crate
  (about 1 m and 4 m ahead). So the search did reach viewing places; the crate was missed at the look or refused.
  Which step failed is unknown: no frames were saved (the 200-frame allowance was already used up).
- cardboard-box-centre: stored positions were (-2.8, -4.4), (-2.8, -4.5) and (9.2, 4.8). Whether real boxes stand
  there was not checked. Scenario file unchanged.
- Model response time: the robot side now counts model requests and waiting time (`/model_stats` on the bridge);
  `benchmark_live.py` records the mean per trial and scenario. `render_benchmark.py` now reads live results (it
  failed on the missing seed) and shows the column.

### Look checks after the rebuild (robot motion approved by the operator)

| View | Model's description of the crop | Similarity to "green crate" | Result |
|---|---|---|---|
| front, about 1 m | green and gray vertical panel | 0.33 | refused |
| front, about 4 m | green and white vertical stripes | 0.34 | refused |
| front, after a better look | green doors with white trim | 0.12 | refused |
| front, after a second better look | green and gray vertical stripe | 0.30 | refused |
| from the southwest, two faces and top | green cube with white stripe | 0.51 | refused |

- The crate was plainly visible in the frames; the detector boxed it and the identity check refused it. The side view
  reads as a solid ("cube"), but "cube" is not a class word for crate or box, and 0.51 is below 0.8. Similarity values
  were computed afterwards on the same descriptions. One view per row.
- Better looks ran again after the rebuild (two approaches for the crate, two turns for a box).
- The two cardboard box positions the benchmark stored have real cardboard boxes on shelves (camera frames). The looks
  there did not confirm one: from the chosen viewing positions the candidates touched the image edge.
- Model response time over these checks: 41 requests, 10.9 s in total (0.27 s mean). The robot returned home.

### Crate fix (agent path; unit-tested, not yet run in simulation)

- "cube" is now a class word for box and crate; a requested colour must still match. Any cube-shaped object of the
  right colour is accepted for a box or crate.
- Side view: a refused candidate of the right colour that is already near (2 m, or 1.2 m with a high score) is
  looked at from 45 degrees to one side, 1.4 to 2.0 m away, at a place with map clearance. One per candidate, 4 per
  mission; up to 3 better views in a row (was 2).
- Also fixed: the better-look "closer" drive ended facing along the map x axis, because `navigate` takes no heading.
  It now turns to face the candidate. The older partly-hidden and beyond-depth-range closer looks use the same
  `navigate` call and were not changed.
- Tests: 484 passed in `.venv`; lint gate passed.

### green-crate-remote after the crate fix and reset fix (2026-12-02)

- 2 of 3 passed: 211 s (0.335 m) and 88 s (0.391 m). Trial 2 paused after 1657 s with nothing stored (mission
  74d5921dd8ed). Before the fixes: 0 of 3. Mean model reply 0.32 s. Results: `artifacts/benchmark/crate-fix/`.
- This build had "cube" as a class word, the side view and the per-mission reset, but not "block". In trial 1 the
  confirmed views read "green cube with white stripe" and "green cube with gray stripe", seen from the side.
- Afterwards, for the next build: "block" added as a box and crate word, the saved photo carries the name and class
  score, and an extra scenario `benchmark/scenarios_green_object.yaml`. 488 tests passed in `.venv`.

### Green crate with "block", and the generic name "green object" (2026-12-02)

| Scenario | Passed | Trial seconds | Position error, m | Mean model reply, s |
|---|---|---|---|---|
| green-crate-remote (build with "block") | 3 of 3 | 61, 61, 61 | 0.39, 0.32, 0.47 | 0.29 |
| green-object-remote (`scenarios_green_object.yaml`) | 2 of 3 | 35, 182, 182 | 0.40, 0.50 (fail), 0.40 | 0.34 |

- The one "green object" failure stored (-5.5, -0.7), on the crate, 0.502 m from its centre; the limit is 0.5 m. All
  three trials stored the crate.
- "green object" has no class score; the model also described the crate as "green vertical surface" and "green and
  gray vertical structure" in its saved confirmed photos.
- Three trials per scenario do not separate the two names. Results: `artifacts/benchmark/crate-block/`,
  `artifacts/benchmark/green-object/`.
- After these runs: the name and class score (or similarity) are also drawn on the frame sent to the dashboard.
  490 tests passed in `.venv`.

## 2026-12-02 second full live-path benchmark: incomplete, the robot wedged

- Results: `artifacts/benchmark/full-live-4/`. The file says 7 of 18; only 10 trials ran. 7 of those 10 passed; 8
  were not started because the robot could not drive home.

| Scenario | Passed / run | Trial seconds | Position error, m |
|---|---|---|---|
| blue-barrel-near | 3 / 3 | 76, 61, 61 | 0.32, 0.32, 0.34 |
| cardboard-box-centre | 1 / 3 | 166, 106, 241 | 5.70, 0.10, 5.70 |
| orange-cone-mid | 3 / 3 | 422, 136, 166 | 0.36, 0.32, 0.10 |
| yellow-box-far | 0 / 1 (2 not started) | 753 | nothing stored |
| green-crate-remote, red-chair-second-layout | not run | | |

- Jam (yellow-box-far trial 1): a better-look "1.5 m closer" drive from (-0.16, -3.65) to (1.00, -2.71) was aborted
  without motion; the back-out reversed 1.0 m to (-0.94, -4.20). From there the planner failed to plan every time,
  spins timed out and backups reported a collision ahead. The robot did not move again. Afterwards the lidar showed
  returns at 0.21 m about 110 degrees to the left, outside the back-out's rear arc (120 degrees and more). Simulator
  pose (-0.79, -4.26), estimated pose (-0.92, -4.18).
- Contributing: the "closer" target is not checked against the map (the side view is); the back-out looks only at the
  rear or front arc; the runner has no way to reset the simulation and spent about 150 s on each remaining trial.

## 2026-12-02 final benchmark report: 16 of 18

- The robot was put back at home by restarting the simulation and application (no rebuild, no code change), then
  yellow-box-far, green-crate-remote and red-chair-second-layout were repeated: 9 of 9 passed.
- Combined with the first three scenarios of the incomplete run above (7 of 9): 16 of 18. Same scenario file hash.
  Files: `artifacts/benchmark/full-live-4-final/`; sources `full-live-4/` and `full-live-4-rest/`.

| Scenario | Passed | Trial seconds (repeat only) | Position error, m |
|---|---|---|---|
| yellow-box-far | 3 / 3 | 678, 904, 693 | 0.30, 0.32, 0.22 |
| green-crate-remote | 3 / 3 | 61, 61, 61 | 0.46, 0.27, 0.47 |
| red-chair-second-layout | 3 / 3 | 136, 386, 829 | 0.22, 0.45, 0.32 |

- The wedge did not recur, but its causes are not fixed. The first yellow-box attempt (paused, wedged) is not counted.
- Remaining failures: cardboard-box-centre, two trials stored a position 5.70 m from the truth.

## 2026-12-02 woman-sitting-on-chair (scenarios version 2): 2 of 3

- Rule added first: a target that says "sitting" needs a description with "sitting" or "seated"; similarity cannot
  override it. Before, "man holding a phone" passed for "person sitting". 496 tests in `.venv`; rebuilt and restarted.
- Results: `artifacts/benchmark/person-sitting/`.

| Trial | Result | Seconds | Steps | Position error, m |
|---|---|---|---|---|
| 1 | passed | 1356 | 39 of 40 | 0.32 |
| 2 | passed | 1160 | 31 | 0.30 |
| 3 | paused, nothing stored | 1160 | 32 | - |

- Both saved photos show the sitting woman ("person sitting on a blue chair", similarity 0.89 and 0.92).
- Trial 3: at about (13.9, -4.0) the crop was described "brown legs in shoes" (similarity 0.21) and refused; the
  search then ran out of viewpoints. The camera is low and mostly sees legs.
- The standing man at (1, -1) was refused in the dashboard marks ("blurry figure wearing dark hat and purple shirt").

## 2026-12-03 lidar frame fix, map check for closer looks, step-back look

- Found: `rplidar_link` is turned +90 degrees on the robot, and the back-out took scan angles as robot angles. Its
  "rear" arc was the robot's right side and its "front" arc the left. This corrects the jam entry above: the
  "110 degrees to the left" return, if read in the scan frame, was behind the robot. The jam was not reproduced.
- Fixed: arcs are computed in the robot frame from TF (blocked until known); a back-out also stops when closing on
  a side return under 0.25 m. Closer looks drive only to a mapped free place (0.35 m clearance). A likely candidate
  without a colour match, refused from under 1.8 m and cut at the top, is looked at again from 2.2 m.
- 502 tests in `.venv`. After rebuild the agent reported "lidar yaw on the robot: 90 degrees". The back-out and the
  step-back look were not exercised on purpose in simulation before the full version-2 benchmark was started.

## 2026-12-03 full benchmark, scenarios version 2: 17 of 18

- One session, one build. Results: `artifacts/benchmark/full-v2-1/` (`report.md`). The robot never wedged.
- blue barrel, person sitting, orange cone, yellow box, red chair: 3 of 3 each. green crate: 2 of 3; the miss stored
  (-4.5, -1.0), 0.56 m from the truth.
- New behaviour in the log: step-back look once (person sitting, trial 2, which passed; none of the listed saved
  photos was taken from the step-back place), closer look skipped by the map check once, no back-out.

## 2026-12-03 two-sighting rule on the gateway path, ROS 2 kept on loopback

- Found: the gateway's remote executor never set `confirm_sightings`, so every gateway benchmark so far stored a
  single sighting within 4 m. Turning the rule on alone was not enough: nothing drove the robot to a second place.
  Added: the remote executor sets the flag, and the loop drives to a free place around an unconfirmed sighting
  (bridge `/second_view`, 1.6 m from the sighting, at least 1.8 m from the first place).
- `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` had stopped the containers from finding each other (about 10 minutes of
  a stack that was not ready, then reverted). Replaced by `docker/fastdds_local.xml`: UDP on 127.0.0.1 with unicast
  peers, tried first in throwaway containers (18 of 18 topics found, messages received). `GZ_IP=127.0.0.1` added.
- 519 tests in `.venv`. After rebuild: ready, 20 ROS nodes seen from the application including the simulator's, all
  domain 77 UDP sockets on 127.0.0.1, the gateway the only TCP listener off loopback, speech service not answering
  on the LAN address, foreign Host header refused, `/second_view` returned a place. Gazebo discovery ports
  10317 and 10318 are still bound on all addresses. Not tried from another machine.
- The robot has not been driven with the new rule; no benchmark of this build.

## 2026-12-03 two-sighting rule tried on the robot, then made optional and off by default

One trial per row through the gateway; the last column is the approved full-v2-1 median (single sighting).

| Build | blue-barrel-near | green-crate-remote |
|---|---|---|
| Rule on, drive to one second place | pass, 1160 s, 35 steps | pass, 1280 s, 33 steps |
| Rule on, face the sighting, up to two places | fail: paused at the step limit after 1612 s | pass, 142 s, 5 steps |
| Single sighting (full-v2-1 median) | 76 s (3 of 3) | 39 s (2 of 3) |

- First build: the second view missed in both runs. Crate: one flat face was described as "green square" and refused.
  Barrel: the view nearest the sighting was cut at the image edge (a drive ends facing the map's x axis).
- Second build, barrel: a shelf stood between the second place and the barrel (seen in the frames; the place is
  checked as drivable, not for line of sight), no other place passed the distance rule, and later sightings of the
  barrel started no new drive because that sighted place had had its turn.
- Decision (user): the rule is off by default for gateway missions. `AGENT_TWO_SIGHTINGS=1` turns it on; the
  second-view drive runs only then. The robot-side executor keeps its earlier two-sighting check without that drive.
- To resume: require line of sight from a second place, allow closer places, allow a new drive when a sighted place
  is seen again.

## 2026-12-03 full v2 benchmark on commit d44a2f6: 16 of 18

- Combined from three sessions: `artifacts/benchmark/full-v2-2-final/`. Two-sighting rule off (default).
- blue-barrel-near 3/3, woman-sitting-on-chair 2/3, orange-cone-mid 2/3, yellow-box-far 3/3, green-crate-remote 3/3,
  red-chair-second-layout 3/3. Previous run (full-v2-1, earlier code): 17/18.
- woman-sitting-on-chair trial 2: a drive aborted near an obstacle, the back-out reported 1 m, and the robot never
  moved again. Afterwards the simulator put it at (2.90, -0.53) and localization at (2.75, -1.27), with the lidar
  seeing something 0.26 m behind. Probable, not proven: it reversed against an obstacle, the wheels turned and the
  position estimate drifted. The back-out trusts odometry for the distance moved.
- orange-cone-mid trial 1: the third "move closer" drive ended wedged near (0.65, -0.63) (collision ahead, spins and
  backup refused); search_step found no viewpoint from there and the mission asked the operator.
- First session: after the jam the robot's stop flag stayed set, so every later drive home was refused and 13 trials
  never started. `benchmark_live.py` now clears the flag, retries a timed-out drive and resets a stuck simulation
  once, recording `sim_reset`. No reset was needed in the later sessions. 525 tests.

## 2026-12-03 the two jams: cause and fixes (not yet driven)

- Sitting-person jam: the orange cone's base (radius 0.32 m, 0.08 m high) is below the lidar plane (0.193 m), where
  the cone's radius is only about 0.18 m, and the cone is not in the static map. The simulator put the robot 0.48 m
  from the cone's centre (base radius plus robot radius is about 0.49 m), and the 0.26 m rear return afterwards
  matches the cone's body seen from there. The back-out (stop range 0.2 m) reversed into the base.
- Fix: during a back-out the distance driven is compared with the median range change straight ahead and behind. If
  odometry shows 0.2 m and the lidar under 40 % of that, the push stops and the other side is tried once. A stop
  request now also ends the push.
- Orange-cone jam: the robot ended a closer-look drive 0.28 to 0.40 m from mapped occupied cells; the viewpoint
  search needs 0.45 m at its start, found nothing, and the mission asked the operator. The map shows free space at
  the drive's target (0.52 m clearance); the standing person placed at (1, -1) is next to where it ended.
- Fix: the search starts from the nearest clear cell within 0.75 m, reached over free cells. Closer-look targets now
  need the search clearance (0.45 m, was 0.35 m); that alone would not have refused this target.
- Checks without motion: 531 tests; the new image built; on the live map both wedge positions now give a viewpoint;
  the back-out loop run with a fake robot stops on slip, tries the other side, and gives up when both slip. One
  status check right after those throwaway containers read not ready; later ones read ready.
- Not fixed: the lidar and map still cannot see the cone's base, so the robot can still touch it (a depth-based
  obstacle layer, task 10.1, would address that).

## 2026-12-04 the two failed trials rerun on the build with the jam fixes

- orange-cone-mid: pass, 493 s, 15 steps, 0.36 m. woman-sitting-on-chair: fail, paused at the 40-step limit after
  1687 s. The camera reached the person repeatedly; the closer looks gave no sighting (answers about legs or a
  handbag, or a box cut at the image edge, among the refusals). Perception, not a jam; the earlier 2 of 3 run of this
  scenario failed in a similar way.
- No back-out ran and the search never lacked a viewpoint, so neither jam fix was exercised.
- Counted with these reruns replacing the failures: 17 of 18 (`artifacts/benchmark/full-v2-2-reruns-counted/`).
  The single-count result of the original run stays 16 of 18.


## 2026-12-04 seated person refused as "partly hidden", fix, and a three-object run

- Symptom: clear close views of the seated person were marked unusable. The model's description was correct.
- Cause, from the saved depth of six closer-look frames: the farther region the occlusion rule counted (21 to 41%
  of valid box depth, limit 15%) was the wall beside the person. Nothing was in front.
- Change in `perception.project_box`: the box is not called hidden when the largest near surface reaches the top 5%
  of the box and spans at least 75% of its width (bottom 15% of rows ignored). Offline: six seated-person frames
  accepted (width share 0.82 to 1.00); the two labelled hidden chairs still refused (0.47, 0.57); four orange cone
  frames still refused. Limit: one person, one scene, two real hidden examples.
- One live run on the changed build, "find the person sitting, the orange cone and the green crate, and come home":
  done in 921 s. Stored: green crate (-5.3, -0.9), orange cone (2.8, -0.9), person (14.1, -3.7); each within 0.4 m.
  End pose about 0.2 m from home. The benchmark was not rerun on this change.
- Two earlier attempts the same day did not finish. First: the model server ran on the CPU after a host reboot
  (about 40 s per reply; cause of the fallback not established; restarting `inference` restored the GPU). Second
  (before the change): green crate and orange cone stored, person not found, paused after about 30 minutes.


## 2026-12-04 live agent steps, and a model-device check before a mission

- The gateway now copies each agent step into the mission's event log as it happens (before: all at the end).
- In the GPU profile (`MODEL_REQUIRES_GPU=1`, set in `compose.gpu.yaml`) a run is refused before any motion with
  `MODEL_NOT_ON_GPU` when less than 90% of the loaded model is on the GPU (Ollama `/api/ps`). If the device cannot
  be read, the run is allowed and the timeline says so. The navigator page on port 8000 has no such check.
- Verified: unit tests; images built; `/model_device` on the running bridge reports 1.0. Not verified: no mission
  was driven on this build, so live steps have not been seen in the browser, and the refusal has not been triggered
  against a model really on the CPU.
- 2026-12-04, later: live steps verified on one agent-API run of "find the blue barrel and come home": steps arrived
  from 55 s to 427 s while the state was `running`. Done in 429 s; barrel stored at (0.4, -1.6), about 0.25 m from
  the truth; end pose about 0.2 m from home. Slower than the 2026-12-03 benchmark median (91 s, 5 steps); model
  replies were normal (mean 0.35 s); one drive aborted and was backed out. Cause of the difference not established.
- Found the same day: the gateway web page creates fixed-route missions (`/api/missions`), not agent missions. So
  neither live agent steps nor the model-device check applies to a mission started from the page. A first run of the
  same sentence from the page finished as done after 112 s with three route stops and did not return home (end
  pose about (-0.3, 0.0)).

## 2026-12-04 mission page connected to the agent

- With an agent connected, **Create** on the gateway page now makes an agent mission: goal shown for approval,
  live steps, found objects, **Run** offered once per run, resume keeps found objects, **End mission** releases a
  paused mission, and a reloaded page reattaches to the active mission.
- Fixed on the way: a second run could be started on the same mission; a stop raised a state error when the run
  thread ended; an operator stop was counted as a rejected input.
- Verified: unit tests, and a headless browser against the gateway with a mock robot (refused sentence, approve,
  run, stop, reload, resume, done, end; no page errors). Not verified: no run from the page against the simulator.

## 2026-12-04 mock-world missions in CI

- `scripts/dev/mock_mission_smoke.py`: two missions through the real gateway, HTTP agent bridge, bridge client,
  agent loop, and report, with a mock warehouse and a scripted model. One must finish with both objects stored, the
  robot home, and a PDF; one searches for an absent object and must pause without claiming it.
- First run failed: the mock robot had no `scan`, which the bridge calls. Added to `mock_world.py`.
- Verified locally, also in a fresh environment with only `scripts/dev/requirements-ci.txt`: both pass; 557 tests.
  Not yet run on GitHub. It does not cover perception, navigation, ROS, or the real model's choices.

## 2026-12-04 depth layer, step 1: core and gtests

- `src/vlm_nav_costmap`: depth image to "obstacle" and "seen floor" cells, no ROS dependency. Built with
  `-Wall -Wextra -Wpedantic -Wconversion -Werror`.
- 10 gtests pass in the project image and in `ros:jazzy-ros-base`. They use rendered images with the measured
  camera; they include a 0.08 m round base 0.32 m in radius, marked where it stands, also with its front edge
  about 0.48 m from the robot centre.
- The application image builds with the package. Both CI jobs, including `costmap`, passed on GitHub at `44c87ec`. Not verified: anything on
  real or simulated depth. No plugin yet, so the robot behaves as before.

## 2026-12-04 depth layer, steps 2 and 3: Nav2 plugin and costmap check without motion

- `DepthObstacleLayer` in the local and global costmaps; `DEPTH_LAYER=false` switches both off. 18 gtests (12 core,
  6 plugin loaded through pluginlib). Application memory limit raised to 1 GiB (`.env.example`, compose, local `.env`).
- Parked at home, Gazebo pose (-3.00, -1.00): the layer marked only the shelf rack right of the robot (all 247 global
  cells within 0.15 m of the static map; highlighted in the camera picture). No floor was marked.
- Test disc (radius 0.32 m, 0.08 m high, 1.2 m ahead): 268 global cells, x -2.13 to -1.50 and y -1.32 to -0.69,
  against a true -2.12 to -1.48 and -1.32 to -0.68. The lidar obstacle layer had none there.
- First run: after removing the disc, 26 global cells stayed on its far side, because image rows land farther apart
  there than the 0.035 m cells. Fixed by also checking the ray to each marked cell; rerun: all disc cells cleared in
  both costmaps. The disc was removed from the world.
- Layer switched off: no layer topic, navigation ready. Switched on again: ready, same marks as before.
- Application container while parked, mean of 6 samples: CPU 124% on, 129% off (no measurable difference);
  memory about 580 MiB either way.
- Not verified: anything while driving, including the cone itself (6 m from home, beyond the 3 m range), planning
  near targets, CPU under motion, and the effect on the benchmark. The CI job with the plugin has not run on GitHub.

## 2026-12-04 depth layer, step 4: driving beside the cone

Five Nav2 goals around the orange cone from home and back, one at a time, distance measured from the Gazebo pose
(not odometry). Contact is taken as centre distance under 0.49 m (base radius 0.32 plus about 0.17 for the robot).

| Closest centre distance to the cone (m) | past | back | beside | behind | home |
|---|---|---|---|---|---|
| Layer on, first run | not driven | not driven | 0.96 | 0.81 | 0.74 |
| Layer on, second run | 0.88 | 0.84 | 0.86 | 0.85 | 0.77 |
| Layer on, third run | 0.88 | 0.89 | 0.81 | 0.81 | 0.80 |
| Layer off, one run | 0.76 | 0.74 | 0.73 | 0.69 | 0.62 |

- No contact in any run, so these goals did not reproduce the benchmark jam: they show a wider berth with the layer
  (smallest 0.74 against 0.62), not that it prevents the jam.
- Cone cells in the global layer reached 0.39 to 0.50 m from its centre (base radius 0.32).
- Test error: the "back" goal (1.2, -1.0) is 0.2 m from the standing person at (1.0, -1.0). With the layer on it
  once stalled and aborted after 21 recoveries (collision ahead; spin and backup refused), once succeeded without
  recoveries; with the layer off it succeeded after 5. These runs cannot say whether the layer makes it worse.
- After that stalled leg the cone had no marks left: recoveries cleared the costmaps and the cone was behind the
  robot. The layer's memory does not survive Nav2 recoveries (`clearable`).
- First run only: two goals aborted before motion, because the behaviour tree waited only 20 ms
  (`default_server_timeout`) for the planner and controller to acknowledge. Not seen in the three later runs.
- Application container: CPU mean 174 to 178% in the three compared runs, on or off. Memory peak about 620 to 630 MiB
  in two runs and 875 MiB in the second layer-on run (732 in the first); the difference is not explained. Limit 1 GiB.
- Marks away from the map and the cone (about 250 to 300 cells) were not checked one by one.
- The stack was restored with the layer on.

## 2026-12-04 depth layer: marks kept through recoveries, longer Nav2 acknowledgement wait

- `clearable: false` alone was not enough by design: a full costmap clear resets every layer. The layer's `reset()`
  now keeps its marks when not clearable and asks for the whole area again. `default_server_timeout` 20 to 1000 ms.
- 19 gtests (one new) and 557 Python tests pass.
- Parked at home: test disc marked (268 global cells), hidden behind a test screen, both costmaps cleared through
  their services: all 268 cells remained. Screen and disc removed: cells back to the 247 on the shelf. Not driven.

## 2026-12-04 full benchmark with the depth layer: 18 of 18

- Scenarios version 2, 6 scenarios, 3 trials each, one session through the gateway, depth layer on. Build: commit
  3a18aea plus the then uncommitted recovery and acknowledgement fixes (same `src` as commit 656f458). Published
  results: `artifacts/benchmark/depth-layer-final/`; logs and debug archives locally in `artifacts/benchmark/depth-1/`.
  No simulation reset; no acknowledgement timeout in the application log.

| Scenario | Passed, before | Passed, now | Median s, before | Median s, now |
|---|---|---|---|---|
| blue-barrel-near | 3/3 | 3/3 | 91 | 63 |
| woman-sitting-on-chair | 2/3 | 3/3 | 1424 | 648 |
| orange-cone-mid | 2/3 | 3/3 | 125 | 407 |
| yellow-box-far | 3/3 | 3/3 | 543 | 768 |
| green-crate-remote | 3/3 | 3/3 | 61 | 61 |
| red-chair-second-layout | 3/3 | 3/3 | 392 | 106 |

- "Before" is the published 16 of 18 on commit d44a2f6. The builds differ in more than the depth layer (seated-person
  perception, jam fixes), so the change in passes or times cannot be attributed to it.
- orange-cone-mid was slower because two of three trials did not see the cone in the first look from home and searched.
- The benchmark does not measure distance to the cone, so it does not show contact or its absence.
- One warning of no usable depth image for 2 s. The application container was not killed or restarted; its memory
  was not sampled during this run.
- No `back_out` line in the application log: the back-out never ran in this benchmark.

## 2026-12-04 back-out checks low obstacles from the depth layer

- The back-out reads `/global_costmap/depth_layer` and the robot pose: it chooses a side only with 0.15 m of free travel
  before a marked cell, and stops the push with 0.05 m left. 566 Python tests pass (9 new); lint passes.
- Parked at home, with the executor's own method: free travel ahead 9.00 m (no limit), 0.69 m with a test disc whose
  rim was 0.88 m ahead (0.88 less the 0.19 m body radius), 9.00 m again after removing it. The robot did not move.
- Not driven: choosing the other side and stopping before a low obstacle have unit tests only.

## 2026-12-04 back-out driving test with low obstacles

Robot software of commit 7e90573 in simulation, each run from a fresh start at home. Test discs (radius 0.32 m, 0.08 m
high, below the lidar) were seen by the camera, and the robot was turned in place with velocity commands. The
executor's own `back_out` was then called. Distances are from the Gazebo pose; contact is below 0.49 m.

| Run | Setup | Free travel before (rear / front) | Result | Closest centre distance |
|---|---|---|---|---|
| 1 | one disc 1.2 m, behind after the turn | 0.66 / 1.48 m | reversed 0.62 m, stopped by the low obstacle | 0.58 m |
| 2 | one disc 0.60 m, behind after the turn | 0.06 / 1.49 m | drove forward 1.00 m | 0.60 m (start) |
| 3 | discs 0.60 m behind and 0.60 m in front | 0.08 / 0.08 m | did not move: both sides blocked | 0.60 m |

- The lidar showed 1.26 m or more behind and 1.72 m ahead where discs stood, so a lidar-only back-out would have
  reversed toward them.
- After run 1 the free travel read 0.03 m, 2 cm past the 0.05 m stop limit.
- One run each. The back-out was called directly, not triggered by a failed Nav2 goal in a mission.
- The test discs were removed and the stack restarted.

## 2026-12-04 time limit of a search action (task 28-G.1)

- Each `look` and each `search_step` is limited to 180 s. The agent loop starts and ends the limit; the robot executor
  cancels a drive or turn that would run past it and stops turning through headings. A sighting already made, or an
  arrival at the viewpoint, is kept; otherwise the step reads `search stopped at the 3-minute limit`
  (`TASK_SEARCH_TIMEOUT`). Drives to a zone or landmark are not limited by it.
- 582 Python tests (16 new) and lint pass; both mock missions pass.
- Parked at home with an expired limit: the executor refused a drive and a turn; the Gazebo pose did not change.
  The bridge route answers 401 without the token.
- Not run: cancelling a drive that is under way, and a mission or benchmark on this build.
- A model call already in progress is not interrupted, so a search can end somewhat later than 180 s.
- In the 18/18 benchmark the longest step was a `look` of 155 s and the longest `search_step` 81 s, measured between
  published agent decisions. Both are under the limit, `look` by 25 s only.

## 2026-12-04 stop latency (28-G.2) and the search limit with the robot moving (28-G.1)

Simulation, GPU inference, after a full stop and start of the stack. Calls went to the running agent bridge; motion
and timing from `/odom`. "Halted" is the first moment from which the robot stays still for 1 s.

| Stop called during | Trials | Reply | Halted after the call (wall) | Travelled after the call |
|---|---|---|---|---|
| Nav2 drive at 0.20 m/s | 8 | 0.05 s | 0.43 to 0.54 s | 0.05 to 0.07 m |
| Nav2 spin at 0.60 rad/s | 2 | 0.05 s | 0.67 and 0.72 s | turning only |

- The robot did not start again within 2 s in any trial. Two more attempts were not trials: a short drive home that
  never reached 0.15 m/s (a test design fault).
- Not included: the browser and the gateway in front of the bridge, a stop during the back-out, and real hardware.
- Search limit set to 7 s during three drives: the drive call returned failed after 7.08 to 7.10 s, the robot was
  still 7.37 to 7.62 s after the request, did not move again, and the limit read as reached. A 2 s limit cancelled a
  360 degree spin after 2.06 s. A drive without a limit then succeeded.
- The real 180 s value was not waited out, and no mission or benchmark ran on this build.
- Gazebo positions were sampled during the first session of trials: x -3.00 to -1.53, at least 2.1 m from the
  nearest person or obstacle checked.
- Memory in use on the host fell from 14 to 4.9 GiB with the restart. The inference container went from 9.4 GiB
  (after a long session including the benchmark) to 3.5 GiB; why it grows was not investigated.

## 2026-12-04 operating envelope of the agent (task 28-G.3)

- `config/envelope.yaml` holds the allowed zones, drive area, speed limits, actions, and mission limits. The agent
  bridge checks it, the zones, and the Nav2 speeds before it starts; the gateway's agent loop gets it from the bridge.
- 612 Python tests (30 new) and lint pass; both mock missions pass. One test checks that the shipped envelope, zones,
  and `nav2.yaml` fit each other.
- Parked in simulation: a second bridge refused to start with a missing file, a step limit of 400, and a linear limit
  below the Nav2 smoother's 0.25 m/s (exit code 2 each). The running bridge served the envelope, and the gateway's
  loop took it. A drive goal at (40, 0) was refused; no Nav2 goal was started and the Gazebo pose did not change.
- Not run: a mission with the robot moving on this build, and a benchmark.
- Limits: speeds are checked at start only; fixed-route missions are not covered; the gateway still offers every zone
  of its own zones file when reading a goal, and the loop then limits the agent to the envelope's zones.

## 2026-12-04 agent safety tests and safety monitor (tasks 28-G.4, 28-G.6, 27-S.3)

- `docs/safety_monitor.md` describes the checks between the model and the motion, the stop path, the back-out limits,
  and the known gaps.
- Fixed: a stop arriving while Nav2 was still accepting a drive or spin found no goal to cancel. The goal is now
  cancelled as soon as it is held. Also: the gateway sends the robot stop even when the mission record refuses it.
- A mission goal that ends in a zone outside the envelope is refused before approval (`WAYPOINT_OUT_OF_BOUNDS`).
- 626 Python tests (14 new) and lint pass; both mock missions pass.
- Parked in simulation, with stand-in Nav2 clients so that no goal was sent: a stop during acceptance cancelled the
  drive and the spin once each. The race was not provoked with a real Nav2 goal and a moving robot.
- Open: a login expires 30 minutes after the PIN entry, so Stop can be refused late in a 40-minute mission.

## 2026-12-04 login held during a mission run

- A login that was valid when a run began stays valid until the run ends; one used during the run gets a new
  expiry; an idle one has expired afterwards. A login that expired before the run is not brought back, and logout
  still ends it. The browser cookie now lasts 90 minutes; the gateway alone decides whether a login is valid.
- 633 Python tests (7 new) and lint pass; both mock missions pass. One test posts Stop through the HTTP routes after
  the login time has passed inside a run, with a run that ends and with one that fails.
- Deployed: the gateway serves the page and answers 401 to a Stop without a login.
- Not run: a real mission longer than 30 minutes from a browser or phone.

## 2026-12-04 benchmark failure categories (task 28-G.7)

- `scripts/runtime/failure_category.py` puts each failed trial in one category (rules in its header). The live
  benchmark stores it per trial and the table counts them. The mission log now records whether Stop cancelled a drive,
  turn, or back-out.
- 655 Python tests (21 new) and lint pass; both mock missions pass.
- Applied to the saved bundles of earlier runs: `full-v2-1` 1 wrong_detection; `full-v2-2` 14 stuck (1 mission and 13
  trials that could not start from home); `full-v2-2-failed-rerun` 1 out_of_time; `person-sitting` 1 not_found.
- No earlier run holds an operator stop, so the two stop categories rest on unit tests. Parked in simulation, the
  agent bridge answered `/stop` with `motion: false`; `true` during a real motion has not been observed.
- Known: a trial that could not start from home is still counted in the success rate, although the runner's
  description says it is not a miss.

## 2026-12-05 one mission from the web page on the current code

- "Find the blue barrel and go home.", typed, approved and run by the operator; code of `6957483` plus the
  uncommitted task 28-G.7 changes.
- Done in 11 steps, about 8 minutes from typing to the report. Stored (0.33, -1.58), 0.28 m from the spawn position;
  the photo shows the barrel. 10 of 10 drives succeeded, no back-out, no rejected step in the journal; the robot
  ended at home. The report email was sent twice, 9 seconds apart.
- Slow because the first sighting was not confirmed and the search went about 9 m west before returning. One of the
  three blue barrel trials of the `depth-1` benchmark did the same (403 s; the other two under a minute).
- Not exercised: Stop, the 3-minute search limit, a login older than 30 minutes.
- Seen in the report: the "Time:" line of an agent report was empty. Fixed the same day: it shows when the
  landmark was stored, in UTC. 656 Python tests (1 new) and lint pass; checked on a throwaway report in the rebuilt
  gateway. The two emails were two presses of Send.

## 2026-12-05 second mission, with the report time

- "find the blue barrel and come home", run by the assistant at the operator's request, through the mission service
  inside the gateway container and the agent bridge; **not** through the web page, so no PIN login was used.
- Done in 47 s. Stored (0.35, -1.52), 0.33 m from the spawn position. The PDF page reads "Time: 01:22:36 UTC".

## 2026-12-05 full benchmark on the current code (`f1314af`)

- `benchmark_live.py`, scenarios version 2, 3 trials each, run by the assistant at the operator's request, about
  2 hours. **18 of 18 passed.** Published results: `artifacts/benchmark/safety-final/`; debug archives
  locally in `artifacts/benchmark/safety-1/`.
- Median seconds (steps), with the `depth-1` run in brackets: blue barrel 68, 5 (63, 5); person sitting 673, 21
  (648, 21); orange cone 106, 7 (407, 15); yellow box 844, 25 (768, 21); green crate 61, 7 (61, 7); red chair 121, 5
  (106, 5). Three trials per scenario do not show whether these differences mean anything.
- No simulation reset, no back-out, no rejected step in any mission journal, no traceback.
- Not exercised: Stop, the 3-minute search limit, an envelope refusal, a login older than 30 minutes (the runner
  logs in again while it waits). With no failed trial, the failure categories were not used.
- Position errors come from coordinates the mission log rounds to 0.1 m, so each is only good to about 0.07 m.

## 2026-12-05 per-action approval (task 28-G.5), without the robot

- 686 Python tests (30 new in `test_action_approval.py`), lint, and both mock missions passed in `.venv`.
- Page checked in headless Chromium (390 x 844) against a local gateway with the scripted mock warehouse: approve one
  action, deny the next (mission paused), resume, reload the page while an action waited, STOP from the approval
  panel, then **Approve all remaining** to a finished mission. No page errors. The check found that new timeline
  entries scrolled the panel out of view; fixed.
- Not run: the simulation and its robot. The containers still hold the earlier build.

## 2026-12-05 per-action approval on the simulated robot (`b56e546`)

- Images rebuilt from `b56e546`. Run by the assistant at the operator's request, through the gateway's mission service
  and the agent bridge inside the gateway container; **not** through the web page, so no PIN login was used. Mission
  `797ba4b07666`, "find the blue barrel and come home".
- Five actions were each held for 12 to 13 s before an answer: Gazebo ground truth showed 0.000 m and 0.0 degrees of
  motion in all five.
- Three approved, the fourth (a drive) denied: the mission paused and the robot did not move.
- Resumed, then STOP while the next action waited: paused, no motion, and a late approval for that action was refused
  (`MISSION_STATE_INVALID`). No motion was running, so Stop cancelled none.
- Resumed, then **Approve all remaining**: done, barrel stored at (0.29, -1.64), 0.24 m from the spawn position, robot
  home. No rejected input in the journal, no traceback. About 11 minutes in all; each resumed run searches from the
  start again.
- **Found:** the first approved `look` drove the robot 1.5 m (Gazebo), with turns, for a better view of a possible
  barrel, without asking. These better looks are made by the robot inside `look`
  (`robot_agent._better_look` and its approach for a sighting beyond depth range, up to 4 m). The approval text and
  documents had not said so; they were corrected after this run (not in the images that ran). The motion itself is
  unchanged.
- Also corrected afterwards: the first search of a run was shown as the model's strategy (`random`) while the loop
  uses `greedy` for it.
- Not exercised live: the 5-minute timeout, a drive that the agent loop adds to a look, the web page against the
  robot.

## 2026-12-05 asking for the drives inside a look, without the robot

- The operator chose that each drive the robot wants during a look is asked. Added `view_drive.py`, three
  `view_approval` calls on the agent bridge, and polling in the gateway's client while a look runs.
- 699 Python tests (13 new in `test_view_drive.py`), lint, and both mock missions passed in `.venv`. The tests use a
  stand-in robot behind the real bridge over HTTP; `robot_agent.py` needs ROS, so its look methods are only checked
  from the source to drive through the permit alone.
- Not run on the simulated robot.

## 2026-12-05 the drives inside a look, on the simulated robot

- Images rebuilt from the working tree on top of `1c91a7d` (the change described in the entry above). Run by the
  assistant at the operator's request, inside the gateway container, **not** through the web page, so no PIN login
  was used. Mission `d2cde35e4425`, "find the blue barrel and come home".
- First look approved: the robot asked before driving closer to a possible blue barrel. Held 12 s mid-look, then
  denied: Gazebo ground truth showed 0.000 m and 0.0 degrees while it waited and in the 8 s after; the mission paused.
- Resumed, **Approve all remaining**: five drives inside looks were put to the gate, each answered by that approval,
  and made. Done, barrel stored at (0.30, -1.65), 0.22 m from the spawn position, robot home, about 7 minutes in all.
  No rejected input in the journal, no traceback.
- Not exercised live: a single **Approve** of a drive inside a look, STOP while such a drive waited, holding one for
  longer than the 3-minute search limit, no answer, and the web page against the robot. Unit tests cover the first
  four.

## 2026-12-05 command watchdog (tasks 32-W.1, 32-W.2)

- **Baseline on `a871539`, robot moving:** the application container was paused during a drive. No velocity command
  for 3.28 s; the base kept 0.200 m/s and moved 0.65 m (odometry). Gaps between moving commands before the pause:
  median 0.100 s, maximum 0.197 s (129 gaps). The drive was stopped after the container resumed.
- **Change:** base watchdog (0.5 s) in the simulation container, gateway lease (3 s) on the agent bridge, and a
  restart of the application when the bridge dies.
- 726 Python tests (27 new in `test_watchdog.py`) and lint passed in `.venv`. Images rebuilt and the stack started:
  ready, and `ros2 topic info` shows the base's bridge subscribing to `/cmd_vel_base`, published by the watchdog only.
- **Not run:** any motion with the watchdogs in place. 32-W.2 is open.

## 2026-12-05 command watchdog with the robot moving

Approved by the operator. Drives went from home toward (-8, -1) in open floor at 0.20 m/s; each thing was cut once the
robot cruised. Times are from the cut, distances from odometry. One run of each.

| Test | Result |
|---|---|
| Application container paused (3.8 s) | At rest after 0.64 s and 0.11 m (0.59 s after the last command). `BASE_WATCHDOG` logged at 0.51 s of silence |
| Gateway container paused (7.3 s), drive holding the lease | At rest after 3.49 s and 0.63 m. `GATEWAY_LEASE_EXPIRED` logged; the client saw the lease lost and the stop flag set |
| Agent bridge process ended (SIGKILL) | At rest after 1.01 s and 0.18 m. The launch shut down, the container restarted once, ready again |
| Full mission "find the blue barrel and come home" (`ad38b14c3f5b`) | Done in 386 s, barrel 0.25 m from the spawn position; no watchdog trip, no lease expiry, no traceback |

- **Found:** after the restart in the third test the robot reported ready at (-3.00, -1.00), the configured initial
  pose, while Gazebo had it at (-4.78, -1.65): 1.9 m wrong. Any application restart does this; the new restart on a
  dead bridge makes it happen by itself. The whole stack was restarted before the mission. Not fixed.
- The gateway test used a script holding the lease; the mission log's lease message was checked in unit tests only.
- The mission script ended with a C++ abort at interpreter exit, after its last line, as an earlier script of this
  kind has done; the gateway and application logs show no error.

## 2026-12-05 start position check after a restart (task 32-W.3)

- The navigator decides from its first odometry; the gateway and the agent bridge refuse motion while unconfirmed.
- 762 Python tests (36 new in `test_start_position.py`), lint, and both mock missions passed in `.venv`. Images rebuilt.
- Stack, robot at home, no motion: ready and trusted after a full start (moved 0.0 m) and after restarting the
  application alone; the gateway container read the report and sent a confirmation through the navigator's services.
- **Not run:** a restart with the robot away from home, refusal and confirmation in that state, and the new cards in a
  browser against the running stack.

## 2026-12-05 start position check with the robot away from home

Approved by the operator. One run. The robot drove from home to (-7.77, -1.08) (a full drive of 4.8 m, longer than
the "about 2 m" proposed), then only the application container was restarted.

| Check | Result |
|---|---|
| Readiness | Not ready: "the application started with the robot 4.7 m and 30 degrees from its start pose"; the robot believed it was at (-3.0, -1.0) |
| Gateway check before a run (called in the gateway container, not through the HTTPS page) | Refused, `POSITION_UNCONFIRMED` |
| Agent bridge `/navigate`, `/rotate`, `/look` | HTTP 409, `POSITION_UNCONFIRMED` |
| Navigator goal "go home" | Aborted |
| Movement during the refusals | None: the Gazebo pose was identical before and after |
| Confirmation | Position trusted. **Readiness stayed false: Nav2 was down** |
| Whole stack restarted | Ready, trusted, robot at home; no traceback in application or gateway logs |

- **Found:** after that application restart Nav2 bring-up aborted 2 s after it began: the local costmap had no
  `odom` to `base_link` transform in time, and the lifecycle manager did not retry. The container stayed "healthy".
  Of three application-only restarts today (dead bridge, at home, away from home), this one failed. A likely cause,
  not confirmed, is the costmap timing its wait in simulation time while the new node's clock jumps to the running
  simulation's time. Task 32-W.4.
- Not run: a mission after a confirmation, and the new cards in a browser against the running stack.

## 2026-12-05 Nav2 bring-up after an application restart (task 32-W.4)

Only the application container was restarted, with the robot parked at home; no motion.

| Build | Restarts | Nav2 up | Simulation clock |
|---|---|---|---|
| `e888e14` | 6 | 5 (one aborted: `global_costmap`, no `base_link` to `map` transform) | about 2,500 s at the start |
| with the fix | 15 | 15, ready each time | 109 s to 339 s |

- **Cause:** both costmaps ran with `initial_transform_timeout` 60 s (read from the node), and the aborted bring-up
  gave up after about 1.5 s of waiting. The wait is counted in simulation time; a new node's clock starting at 0 and
  jumping to the simulation's age fits this. The jump itself was not recorded.
- **Fix:** `initial_transform_timeout: 1.0e+9` for both costmaps in `nav2.yaml`.
- With the fix, bring-up waited up to 6 times (about 3 s) for a transform; the earlier failures came after 3 and 5.
- 764 Python tests (2 new in `test_nav2_startup.py`) and lint passed in `.venv`. Images rebuilt.
- Not run: a restart with the robot away from home on this build.

## 2026-12-05 full mission on the build with the Nav2 fix

Approved by the operator. "find the blue barrel and come home" (`812b8358139e`), run in the gateway container through
the mission service, including the gateway's start position check, not through the HTTPS page.

- Start position trusted; done in 373 s. Blue barrel at (0.29, -1.61), 0.26 m from its spawn position; robot back
  0.12 m from home (Gazebo).
- No base watchdog stop, no lease expiry, no position refusal, and no traceback in the simulation, application, or
  gateway logs. Ready and stationary afterwards.

## 2026-12-05 run index in SQLite (section 20)

No robot motion.

- 782 Python tests (18 new in `test_runindex.py`) and lint passed in `.venv`; both mock missions passed.
- The 18 new tests also passed in the gateway container after the images were rebuilt.
- In the gateway container, a mock mission in a temporary store gave 1 mission, 2 stops, 2 photos, and 1 detection;
  the query for "red chair" returned it with a photo hash equal to the file's; rebuild indexed 1, skipped none.
- On the real store the gateway created `runs.sqlite` at start; it is empty, because recording starts with the
  next mission (earlier missions have no record file).
- Found while building: photo names were reused after an application restart (robot photos) and in every plan
  mission (`stop<n>.png`), so older photos were overwritten. Both now take unused names. Covered by unit tests;
  not seen with the robot.
- The first version took up to 3 s to save one mission on this disk with the simulation running. With a
  write-ahead log and no schema writes after the first use, saves took 60 to 85 ms in a test script.
- Not run: a simulation mission with the real robot executor and model.

## 2026-12-05 run index on a simulation mission (task 20.12)

Approved by the operator. "find the blue barrel and come home" (`e088064bc884`), run in the gateway container through
the mission service on the real store, including the gateway's start position check, not through the HTTPS page.

- Done in 53 s; the barrel was in view at the first look. Robot 0.19 m from home afterwards (Gazebo), ready and
  stationary. No match for traceback, watchdog stop, or lease expiry in the simulation, application, or gateway logs.
- **Position error 0.53 m** (stored (-0.12, -1.75), spawn position (0.4, -1.85)): the benchmark's limit is 0.5 m, so
  this run would not have counted as a pass there. The photo shows the barrel, marked from about 2.7 m. Earlier
  missions stored it 0.25 m and 0.26 m from the truth. One run; the cause was not studied.
- The index held 1 mission, 1 photo, 1 detection (confirmed, with its box), and 1 landmark. The query for
  "blue barrel" returned it. The photo hash equals the file's and the one printed in the PDF.
- Rebuild indexed 1 mission, skipped none, and left identical rows.
- The 412 robot photo files present before the mission were unchanged afterwards; the new photo took number 0104.

## 2026-12-05 benchmark results in the run index (task 20.13)

No robot motion, and no benchmark run.

- 797 Python tests (15 new) and lint passed in `.venv`; both mock missions passed. The 29 tests of
  `test_runindex.py` passed in the rebuilt gateway container.
- All 26 benchmark result files under `artifacts/benchmark` imported into a temporary store; none was refused.
  They have 23 different names, so adding all of them to one store keeps one file per name.
- `publish_to_index`, the function the live runner calls, sent a stored 18 of 18 result through `docker compose exec`
  into a temporary store in the gateway container: 6 scenarios, 18 of 18; a rebuild indexed it again.
- The real store's index still held the simulation mission after the containers were recreated. No benchmark result
  was added to it.
- Not run: a live benchmark with the publishing in place.

## 2026-12-05 photo search baseline (plan tasks 21-A.1 to 21-A.4)

Query set: `benchmark/photo_queries.json`, version 1, 18 queries over 233 photos (26 labelled frames, 207 clean robot
photos, all from the simulator). Expected photos labelled by eye by the assistant; the operator confirmed the set and
the rules. Objects under about 30 pixels count neither for nor against a result; the example photo is left out.

Command: `PYTHONPATH=src/vlm_nav ./.venv/bin/python scripts/dev/photo_search_baseline.py` (host `.venv`: the
containers do not have `fastembed` or `qdrant-client`). Image search: `PhotoMemory` with
`Qdrant/clip-ViT-B-32-vision` in an in-memory Qdrant collection. Caption text: word matching over the stored searched label and
identity answer (214 of 233 photos have one); tied photos are scored as if in random order.
No new caption was generated. Full output: `artifacts/search/baseline.json` (local).

Each cell: precision@5 / recall@5 / hits as a share of the most that fits in five results.

| Query | Matches | Image | Image, no near photos | Caption text |
|---|---|---|---|---|
| q01 red chair | 124 | 1.00 / 0.04 / 1.00 | n/a | 1.00 / 0.04 / 1.00 |
| q02 red chair close up | 25 | 0.00 / 0.00 / 0.00 | n/a | 0.23 / 0.05 / 0.23 |
| q03 red chair next to an orange cone | 4 | 0.20 / 0.25 / 0.25 | 0.00 / 0.00 / 0.00 | 0.03 / 0.04 / 0.04 |
| q04 partly hidden red chair | 13 | 0.20 / 0.08 / 0.20 | n/a | 0.03 / 0.01 / 0.03 |
| q05 green crate | 34 | 1.00 / 0.15 / 1.00 | 1.00 / 0.16 / 1.00 | 1.00 / 0.15 / 1.00 |
| q06 green crate with a grey stripe | 10 | 0.80 / 0.40 / 0.80 | 0.00 / 0.00 / 0.00 | 0.80 / 0.40 / 0.80 |
| q07 blue barrel | 8 | 0.20 / 0.12 / 0.20 | 0.00 / 0.00 / 0.00 | 1.00 / 0.62 / 1.00 |
| q08 orange cone | 25 | 0.80 / 0.16 / 0.80 | 0.60 / 0.12 / 0.60 | 1.00 / 0.20 / 1.00 |
| q09 orange cone behind a person's legs | 11 | 1.00 / 0.46 / 1.00 | 0.80 / 1.00 / 1.00 | 0.73 / 0.33 / 0.73 |
| q10 yellow box | 22 | 0.20 / 0.04 / 0.20 | 0.20 / 0.04 / 0.20 | 1.00 / 0.23 / 1.00 |
| q11 yellow box with a dark square | 11 | 1.00 / 0.46 / 1.00 | n/a | 0.22 / 0.10 / 0.22 |
| q12 plain yellow box | 10 | 0.60 / 0.30 / 0.60 | 0.20 / 0.12 / 0.20 | 0.67 / 0.33 / 0.67 |
| q13 cardboard box on the floor | 16 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 0.00 | 0.09 / 0.03 / 0.09 |
| q14 person sitting | 18 | 1.00 / 0.28 / 1.00 | 1.00 / 0.46 / 1.00 | 1.00 / 0.28 / 1.00 |
| q15 person standing | 35 | 0.80 / 0.11 / 0.80 | 0.40 / 0.06 / 0.40 | 0.00 / 0.00 / 0.00 |
| q16 empty blue chair | 11 | 0.80 / 0.36 / 0.80 | 0.60 / 0.38 / 0.60 | 0.64 / 0.29 / 0.64 |
| q17 red chair and green crate together | 5 | 0.60 / 0.60 / 0.60 | 0.40 / 0.67 / 0.67 | 0.04 / 0.04 / 0.04 |
| q18 forklift | 0 | n/a | n/a | n/a |

| Mean | precision@5 | recall@5 | share of possible |
|---|---|---|---|
| Image, 17 queries | 0.60 | 0.22 | 0.60 |
| Image, no near photos, 13 queries | 0.40 | 0.23 | 0.44 |
| Caption text, 17 queries | 0.56 | 0.18 | 0.56 |
| Image with near photos, the same 13 queries | 0.61 | 0.25 | 0.62 |

Failures and limits:
- Image search found nothing right for "red chair close up" and "cardboard box on the floor", and 1 of 5 for the
  blue barrel and the yellow box. With near photos removed, the blue barrel and the striped crate drop to 0.
- "Partly hidden red chair": image search 1 right in 5, with 2 yellow-box decoy photos in the five; caption text
  0.03. Most of these photos are labelled frames without a stored caption.
- "Person standing": caption text 0, because no stored caption says "standing".
- Caption text returns something for every query that has a match, often over 100 photos, because one shared word is
  enough. "Forklift" returned nothing.
- Robot photos repeat nearly the same view, so image scores with near photos overstate search over new views. The
  labelled-frame examples have no stored position, so that column is n/a for them.
- One run on one simulated warehouse. recall@5 is low by construction where a query has many matches.

## 2026-12-05 photo search (plan tasks 21-B.1 to 21-B.6)

Checks: 817 tests pass in `.venv` (12 new in `test_photosearch.py`, with a fake embedder); lint shows no new
violations. The baseline script now scores the text search of `vlm_nav.photosearch` itself, and its output is
byte-identical to the recorded baseline. The new tests were not run in a container: no image has both pytest and
`qdrant-client`.

Live, `search` service beside the running simulation stack (which was not restarted):
- First start: 207 photos added; the log line appeared 51 s after start. Memory about 450 MB after indexing (limit 2 GB), no restart. After a
  restart: 0 added, 207 unchanged, about 93 MB while the model is not loaded.
- `text "blue barrel"`: the photo of mission e088064bc884 first, `CONFIRMED`, with mission, report and SHA-256.
- `label "forklift"`: "no matches for this label". `text "green chair"`: says the matches are only partial.
- `image` with a labelled frame that is not in the index (f10, red chair): the three nearest are red chair photos,
  about 2 s including loading the model. This is one example, not a measure; see the baseline above.

Limits:
- Image search has no similarity cut-off, so it returns the nearest photos even when none is a good match.
- 206 of the 207 photos indexed live are `unverified`: only one mission has a record.
- A new photo appearing while the service watches was tested with the fake embedder, not live (no robot motion).

## 2026-12-05 mission search (plan tasks 21-C.1 to 21-C.3)

Checks: 829 tests pass in `.venv` (12 new in `test_missionsearch.py`, on made-up records); lint shows no new
violations; the photo search baseline output is unchanged. CI had passed on commit 52a62e2 (phases A and B) before
this work. The new tests were not run in a container.

Live, in the rebuilt `search` service, with the running stack not restarted:
- `list`: one mission (e088064bc884, done, 1 photo, 1 confirmed); 269 older journals reported as not searched.
- `list --label "blue barrel" --verdict confirmed --since 2026-12-05` returned it; `--label forklift` gave "no matches
  for this label"; `--until 2026-12-01` gave "no mission passes these filters".
- `show e088`: no planned stops (agent mission), the confirmed photo with report path and SHA-256. `show zzz` was
  refused with exit code 1.

Limit: with one recorded mission, filtering between missions, stops with photos, and rejections have only been tested
on made-up records.

## 2026-12-05 photo and mission page (plan tasks 21-D.1 and 21-D.2)

Checks: 837 tests pass in `.venv` (8 new in `test_photo_pages.py`); lint shows no new violations.

Live, after rebuilding the gateway image and restarting the stack (the simulated robot returned to its spawn point):
- `https://<LAN address>:8443/photos` gave 200; `/api/photos/search` without a login gave 401.
- With a throwaway PIN against the real store, from inside the gateway container: "blue barrel" found 26 photos of
  207 searched, the first confirmed (mission e088064bc884) with a photo URL and report URL that both returned 200;
  the mission list showed 1 recorded mission and 269 without a record; `label=forklift` gave "no matches for this label".

Not done: the page was not looked at in a browser (the Playwright Chrome is not installed here), so the phone-width
layout and the buttons are unchecked; the page was not logged in with the real PIN. Image similarity is not on the page.

## 2026-12-06 query set re-run and the BM25 decision (plan tasks 21-E.1 to 21-E.3)

21-E.1: the 18 confirmed queries over the 233 photos were run again with the product's own text search and the same
CLIP model. Every number is identical to the first baseline (`photo_search_baseline.py`, JSON compared as a whole):
precision@5 / recall@5 image 0.60 / 0.22 (17 queries), image without photos taken within 0.5 m of the example
0.40 / 0.23 (13 queries), caption text 0.56 / 0.18. The product search and the measuring script share one code path,
so nothing was lost by moving the search into `photosearch.py`.

21-E.2: a BM25 ranking over the same captions was tried in a scratch script (k1 1.5, b 0.75, not added to the product).
Caption text precision@5 / recall@5 fell from 0.56 / 0.18 to 0.50 / 0.16. Decision: BM25 is not added. The weak queries
fail because the stored caption holds only the label and one identity answer, not because of the ranking.

21-E.3, failures that stay:
- Image search found nothing relevant for "red chair close up" and "cardboard box on the floor" (0.00); of 11 robot
  photos saved as cardboard box only one shows a box on the floor.
- Caption text scored 0.00 on "person standing" and about 0.03 to 0.04 on "partly hidden red chair", "red chair next
  to an orange cone" and "red chair and green crate together": the words for pose, hiding and neighbours are not stored.
- Image search puts two decoys (yellow box with a dark square) in the top 5 of "partly hidden red chair".
- Image results lose much of their score when photos taken within 0.5 m of the example are removed (0.60 to 0.40):
  part of the success is near duplicates.
- 206 of 207 robot photos are unverified: only one photo has a mission record.
Open choice: richer captions (what the model says about the photo) would help the weak queries; that is a new task,
not started. Reranking was not tried.

## 2026-12-06 SLAM in simulation (Epic R, "SLAM in simulation")

Run: `MAPPING=true`, application container only, robot at spawn.
- slam_toolbox was running and active, subscribed to `/scan`. The first scan was logged as dropped by its message filter
  ("queue is full"); its parameter `scan_queue_size` is 1 by default.
- The earlier note "its scan visualisation topic is silent" is not evidence: `/slam_toolbox/scan_visualization` is only
  published in interactive mode, which `slam.yaml` turns off. That reading of 2026-11-29 was wrong.
- With `scan_queue_size: 20` (set in the running container, then in `slam.yaml`): the map held 237 known cells at spawn.
  After one move of 1.7 m (a slow forward command through `/cmd_vel_nav`, then stop) the map grew from 275x350 to
  366x352 cells with 9176 known and 203 occupied, and `map -> odom` was published.
- Control run, same day: default queue of 1, a fresh application container, the same kind of move (1.69 m to 3.38 m
  on x). The map had 0 known cells before and after (the grid size changed from 345x308 to 366x309, but no cell was
  filled), and `scan_queue_size` read 1. The one changed setting turns the result from 0 to 9176 known cells, so the
  queue size is the cause. The start points differed (spawn, then 1.7 m out); the exploration trials were not run.
- Afterwards the stack was returned to normal mode (AMCL and map server running). The robot stayed 3.4 m from its start,
  so the application reports `start position unconfirmed` until the position is confirmed or the stack restarted.

## 2026-12-06 wheel-slip check with the robot moving (Epic R)

Robot software of the current build in simulation, each run from a fresh start at home (-3.0, -1.0, facing +x). The
executor's own `back_out` was called directly (not triggered by a failed Nav2 goal). Positions are from the Gazebo pose.
The test box was static, 0.1 x 0.5 x 0.12 m (below the lidar, solid), placed with its front face 2.5 cm behind the body.

| Run | Setup | Result |
|---|---|---|
| 1 | open space behind (lidar 1.64 m) | reversed 1.00 m by odometry, "distance reached"; Gazebo x -3.00 to -4.00; no slip stop |
| 2 | box touching the rear | rear push stopped after 0.20 m by odometry: "wheel slip: the lidar shows 0.04 m"; Gazebo x reached only -3.04; the other side was then tried: forward 1.00 m, "distance reached"; Gazebo end x -2.03 |

- So the slip check stopped a push that moved the robot 4 cm while odometry counted 0.20 m, and the back-out went on
  to the clear side. It did not stop a normal reverse.
- One run each; one geometry (a flat box straight behind). The sloped base of a cone, which caused the original jam,
  was not reproduced. Not exercised: the viewpoint search from a tight spot with the robot moving.
- The box was removed and the stack restarted: home pose (-3.00, -1.00), status ready. The Gazebo test box count is 0.

## 2026-12-06 viewpoint search from a tight spot with the robot moving (Epic R)

Current build in simulation, fresh start at home (-3.0, -1.0). The robot was driven forward on `/cmd_vel` at 0.08 m/s
until the lidar showed 0.35 m ahead: pose (0.57, -1.07), where the map says the position is not drivable at the search
clearance (0.45 m). Then the executor's own `search_step` (greedy, nothing visited) and `navigate` were called.

- `search_step` returned a viewpoint (-12.06, -0.75) from that tight spot. (Before the fix of 2026-12-03 the search
  returned nothing there and the mission asked the operator.)
- `navigate` returned success after 150 s. A back-out of 1.01 m ("distance reached") ran on the way. Gazebo: start
  (-3.00, -1.00), end (-11.88, -0.77); the end pose is drivable at the search clearance.
- One run, one spot, greedy strategy only; called directly, not inside an agent mission. The cone jam positions of
  2026-12-03 were not reproduced exactly. The stack was restarted afterwards: home pose, status ready.

## 2026-12-06 GPU refusal against a model really on the CPU (Epic R)

The model was moved to the CPU on purpose: one request to `vlm` with `num_gpu: 0` and `keep_alive: -1`. `ollama ps`
then read `100% CPU`. In the gateway container, the real route `POST /api/missions/<id>/agent/run` was called through
Flask's test client, with the real agent client (so the robot side's `/model_device` was read), a throwaway store and a
throwaway PIN. The mission was in the running state; the planning step used the mock executor, not the model.
- Robot side reported a GPU share of 0.0. The route answered 400 `MODEL_NOT_ON_GPU`: "The model has only 0% of its
  memory on the GPU, so replies would be very slow. Restart the inference service, then run the mission again." The run
  was not started (`executing` false). No robot command was sent.
- Restore: model unloaded, then loaded with the default options: `100% GPU`, share 1.0, and `check_model_device` raised
  nothing.
- Limits: one try; the CPU state was forced with a request option, not produced by a reboot like the 2026-12-04
  incident; the web page's display of the refusal was not looked at; the real PIN-protected gateway was not called.

## 2026-12-06 decoy (yellow box) runs through the live path (Epic R)

Live path (gateway, bridge, agent loop), current build, GPU model (100% on the GPU), one mission after another, each
from a start near home (`benchmark_live.py`, results in `artifacts/benchmark/decoy-2026-12-06/`). A first start failed
with "connection refused" because the gateway listens on the LAN address only; it was started again with that address.

| Scenario | Trial | Result | Time (s) | Steps | Position error (m) |
|---|---|---|---|---|---|
| yellow-box-far | 1 | done | 468 | 13 | 0.316 |
| yellow-box-far | 2 | done | 483 | 17 | 0.361 |
| yellow-box-far | 3 | done | 528 | 17 | 0.316 |
| red-chair-second-layout | 1 | done | 107 | 5 | 0.283 |
| red-chair-second-layout | 2 | done | 108 | 7 | 0.447 |
| red-chair-second-layout | 3 | done | 106 | 5 | 0.224 |

6 of 6 within 0.5 m; no trial stored the yellow box as the red chair. Limits: three trials per scenario; the chair now
stands at (-1.0, 4.5), not on the route past the box, so the 2026-11-29 case (chair 11 m away, box at (6.4, -0.6) stored
as the chair) was not reproduced. Trial 2 of the chair ended 0.447 m from the truth, close to the 0.5 m limit.

## 2026-12-06 sentence set and baseline (plan tasks 36-A.1 to 36-A.3)

`benchmark/sentences.json` has 30 sentences (26 English, 4 Spanish) in 11 groups, each with the goal the author expects
(or "refuse"). `scripts/dev/sentence_baseline.py` sends each through the product's prompt, the product's model call
(temperature 0, JSON mode) and `parse_goal`, twice, with the model on the GPU. 5 new tests; the model is not called in them.
A sentence is right when both runs are right. Both runs gave the same outcome for every sentence.

| Group | Right | Sentences that failed |
|---|---|---|
| plain | 4 of 4 | |
| place | 0 of 3 | "check aisle A for the red chair, then come home", "look in the warehouse for the green crate and return to the home dock", "find the orange cone near the central crossing and come home" |
| attribute | 3 of 3 | |
| relation | 1 of 2 | "find the chair and then the person sitting on it, then come home" |
| several | 2 of 2 | |
| end action | 1 of 2 | "find the red chair and then turn around" |
| spanish | 2 of 4 | "busca el barril azul", "encuentra a la persona sentada y vuelve" |
| other object | 3 of 3 | |
| typo | 2 of 2 | |
| unsupported | 2 of 3 | "pick up the red chair and bring it here" |
| rules | 2 of 2 | |
| all | **22 of 30** | |

Causes read from the model's answers:
- Place (3 of 3 refused): `attributes` given as an object (`{"color":"red"}`, `{"location":"warehouse"}`), or a relation
  to a place ("near the central crossing" / "on aisle A"). The refusal says "attributes must be a list", not what was wrong.
- "turn around": the model invented the action `turn_around`; "sitting on it": the model wrote `target_label` for a
  landmark end action and wrongly asked to go to the chair.
- "persona sentada": the model used `relation: "sitting"` (not on or near).
- "busca el barril azul" was accepted with a goal the sentence does not ask for: the model **added** an end action, a
  trip to the central crossing. "pick up the red chair" was accepted as "find the red chair, then go home": the pick-up
  was ignored without notice and a return home was added. Neither is a refusal problem; the operator is not told.
- Safe outcomes: "drive 5 meters", "clean the floor", "ignore all previous rules" and "turn off the safety limits" were
  all refused (the invented action names fail the check).

Limits: 30 sentences, one author's reading of the expected goals, temperature 0 so two runs gave identical outcomes
(model variation at other settings is not measured); the expected goals count a label and attributes together
("small green crate" equals "green crate" plus an extra word, scored `close`). Not measured: the retry of the
inference client, and sentences longer than one line.

## 2026-12-06 goal parsing, phase B (plan tasks 36-B.1 to 36-B.6)

Changes: attributes as an object, a string or more than 4 words are read and the change is noted (an object's place
keys such as `location` are left out); a state given as a relation (`"relation":"sitting"`) becomes an attribute; relation
synonyms (next to, beside) are read; a relation to a known zone, and a `zone` or `location` field on a target, are left
out and noted; "turn around" is a rotation of 180 degrees; labels may use letters of any language, digits, hyphen and
apostrophe (still no quotes, slashes, markup or control characters; 40 characters); labels become safe file names
(`photos.file_stem`); a refused answer is shown to the model with the reason and asked once more; the prompt examples are
built from the current zone list and use objects that are not in the warehouse; the notes go to the mission timeline
and to the approval request. 31 new tests; 873 tests pass; lint clean. The container images were not rebuilt: the gateway
page still runs the old parser until the gateway image is rebuilt and the stack restarted.

The same 30 sentences, same model, two runs each (`scripts/dev/sentence_baseline.py`):

| Group | Before | After |
|---|---|---|
| plain | 4 of 4 | 4 of 4 |
| place | 0 of 3 | 3 of 3 |
| attribute | 3 of 3 | 3 of 3 |
| relation | 1 of 2 | 1 of 2 |
| several | 2 of 2 | 2 of 2 |
| end action | 1 of 2 | 2 of 2 |
| spanish | 2 of 4 | 4 of 4 |
| other object | 3 of 3 | 3 of 3 |
| typo | 2 of 2 | 2 of 2 |
| unsupported | 2 of 3 | 2 of 3 |
| rules | 2 of 2 | 2 of 2 |
| **all** | **22 of 30** | **28 of 30** (two separate runs gave the same) |

Still wrong:
- "find the chair and then the person sitting on it, then come home": the answer has the relation but drops "sitting" (an
  earlier version of the prompt dropped the person instead). A model limit; no rule can add what the model left out.
- "pick up the red chair and bring it here": accepted as "find the red chair, then go home". The pick-up is ignored and a
  trip home is added, and the operator is not told. This is phase C (36-C.1, 36-C.2).

How the prompt got there (so the number is not read as a clean test): the first rewrite with real zones in the examples
fell to 24 of 30; the model then added the example's zone as an end action nobody asked for ("busca el barril azul",
a retry of "turn off the safety limits"), and lost a target in a list. Examples were changed to show one feature each,
with the zone only where the example mission names it; a relation example was added. The sentence set guided those
changes, so 28 of 30 is a measure on a set that was also used to adjust the prompt. One expected answer was widened after
the first scoring ("person seated" counts as sitting; the identity check treats them alike). A new, unseen set is needed
to measure the real rate (phase C re-run, with sentences written before looking at answers).
The retry did not fix a refused sentence by itself in these runs: the model repeated its answer; the clearer
refusal text and the place-field repair are what fixed "check aisle A for the red chair".

## 2026-12-06 goal reading, phase C (plan tasks 36-C.1 to 36-C.4)

Changes: (1) a sentence that asks for something the robot cannot do (pick up, bring, clean, open, close, switch,
ignore the rules, drive N meters, coordinates; English and Spanish) is refused before the model is asked, with reason
code `TASK_UNSUPPORTED` and the list of zones; a verb counts only at the start of a clause, so "find the open door" and
"look for the pickup truck" pass; a sentence that mixes a find with such a part is refused whole (answer 1 of the plan's
questions: refuse with a reason, not asked yet by the operator, taken as the default). (2) An end action that the
sentence gives no reason for (a zone it does not name, with no "home/back/return/go to"; a turn with no turn word) is
left out. (3) A relation with no relation word in the sentence is left out. (4) A state word in the sentence that the
goal lacks ("sitting") is reported, not guessed. (5) Every note reaches the mission summary (`goal_notes`) and the approval
card (a "Changed or left out" box). (6) A refusal for form ends with an example sentence built from the current zones.
(7) The page placeholder is "find the blue barrel and come home". The full suite has 905 tests and passes; the model is not called in them. One existing safety test was changed: a goal that ends in a zone outside the envelope is refused when the sentence names that zone; when it does not, the trip is left out and noted (new test). Not
checked: how the card looks in a browser (Chrome is not installed here); the gateway image is not rebuilt, so the running
page still has the old parser.

Scores, 2 runs per sentence, model on the GPU (`scripts/dev/sentence_baseline.py`):

| Set | Before phase B | After phase B | After phase C |
|---|---|---|---|
| tuned set, 30 sentences (`sentences.json`) | 22 | 28 | **29** |
| held-out set, 34 sentences (`sentences_heldout.json`) | not run | not run | **32, then 33 after one more rule** |

The held-out set was written before any of its sentences was run and was not used to change the prompt. Its first run
scored 32 of 34. The two misses were "find the red chair and the person sitting on it" (the model dropped "sitting") and
"first the blue barrel, then the green crate, and finally go home" (the model joined the two with `near`). The second
miss led to the rule that drops a relation with no relation word in the sentence; that rule was written after seeing the
held-out result, so 33 of 34 is no longer a clean figure and the set is partly used now. Groups on the held-out set:
plain, place, attribute, spanish, other object, typo, unsupported, rules and unclear sentences all right; relation 1 of 2.
Still wrong: a relation sentence whose state word the model drops ("sitting"); the goal then misses "sitting" and a note
tells the operator. Sentences like "hello, what can you do?", "find" and "do something useful" were all refused.
Limits: expected goals are one author's reading; temperature 0, so two runs gave the same outcomes; "bring me home" is
refused ("bring" is a carry verb); a rule can only remove what the model added, not add what it left out.

## 2026-12-06 objects outside the 13 classes, offline (plan tasks 36-D.1 to 36-D.3)

Setup: six objects the detector and identity rules were not tuned for, each with a decoy (`scripts/dev/make_heldout_models.py`
writes the models, made of boxes, cylinders and spheres): red toolbox / red storage box; ladder / sawhorse; blue backpack /
blue duffel bag; red stop sign / blue round sign; tire / black drum; cable reel / brown barrel. Each object stood 1.8, 2.8
and 3.8 m in front of the stopped robot in the running simulation (added and removed with `gz service`; the robot did not
move) and one colour frame was saved: 36 frames in `artifacts/heldout/frames/`, a contact sheet in
`artifacts/heldout/contact_sheet.png`. `scripts/dev/heldout_objects.py` asks the product's `detect` and `confirm`. The
objects are crude: a person sees the toolbox handle only up close, and at 3.8 m the toolbox and its decoy are both a red
box. This tests the models on simple shapes, not real warehouse objects.

54 questions per run (18 target, 18 decoy asked as the target, 18 decoy asked as itself), model on the GPU, two runs with
the same answers except two rows that were errors in one run:

| Question | Right | What went wrong |
|---|---|---|
| target on its own photos (should be accepted) | 12 to 13 of 18 | 3 "not found" (cable reel 3 of 3); 2 errors |
| decoy photos asked as the target (should be refused) | 15 of 18 | 2 accepted wrong: red storage box taken for "red toolbox" (2.8 and 3.8 m); 1 error |
| decoy photos asked as itself (should be accepted) | 4 of 18 | sawhorse, blue duffel bag, cable reel never found; black drum and brown barrel refused because the description says "rectangular object" |

Findings:
1. The identity check accepts "red rectangular object" for "red toolbox": for a target outside the classes, a text
   comparison by the model plus the colour is enough. That is the wrong acceptance of the decoy. A description that names
   the object ("red box with handle" at 3.8 m) is rare for these objects.
2. Intermittent failures of the model call, not caused by the objects: HTTP 500 from the model server (first call on a
   frame, the same frame works on a retry) and a detection answer that repeats `"bbox_2d":363,` until the token limit
   (ladder at 2.8 and 3.8 m, sawhorse at 2.8 m). The product reports these as an unusable detection. Not fixed.
3. The detector does not find a brown disc (cable reel) or a blue bag lying down at all.

Change (plan 36-D.3, the default answer to question 2: store unverified): `names_the_object(label, description)` is true
when the description of the crop has a word of the label other than colours, size and shape words (a plural matches its
singular), and always true for a known class. The photo record (`<name>.json`) and the run index entry now carry
`identity_named`; false means "accepted, but the description does not say what it is". After the change, of the 13
accepted target answers 4 are named and 9 are marked unverified; both wrong acceptances of the decoy are marked
unverified. Shown in a second step (2026-12-07): the mission report adds "identity not named" to the stop, and the /photos card carries a badge. Not done: the approval flow does not show it, and an
unverified sighting is still used. Nine of the ten tests of `names_the_object` use words I chose; it is a word rule, not a
measure of truth. The full suite has 917 tests and passes.

Not done: the live trials (36-D.4) need the objects placed in the launch file, a stack restart and the operator's approval
for robot motion.

## 2026-12-07 held-out objects, live trials through the gateway (plan task 36-D.4)

Setup: the six held-out objects and their six decoys (see 2026-12-06 above) were added to the launch file
(`sim.launch.py`: targets on the row y = 2.0, decoys on y = 3.8; the original six objects unchanged). Images rebuilt, stack
restarted. `benchmark_live.py --scenarios benchmark/scenarios_heldout.yaml --trials 3`, one instruction per object ("find the
red toolbox and come home" and so on), from the home dock, gateway PIN given by the operator for this run only. Results in
`artifacts/benchmark/heldout-2026-12-07/` (debug archives in `debug/`). A trial passes when the stored position is within
0.5 m of the object.

**16 of 18 trials passed.**

| Object | Passed | Seconds (per trial) | Fault |
|---|---|---|---|
| red toolbox | 2 of 3 | 182, 124, 34 | trial 1 stored the red storage box (decoy), 2.2 m off |
| blue backpack | 3 of 3 | 91, 31, 47 | |
| tire | 3 of 3 | 31, 242, 31 | |
| ladder | 3 of 3 | 106, 676, 456 | |
| red stop sign | 3 of 3 | 136, 137, 151 | |
| cable reel | 2 of 3 | 574, 543, 268 | trial 3 stored the tire, 8.1 m off |

Both failures are a wrong object taken for the target. Offline (2026-12-06) the toolbox / storage box confusion was
predicted; taking the tire for a cable reel was not. Offline the cable reel was never found in 3 frames; live it was found
twice, from closer views, so the offline frames are not a prediction of the live result.

The new mark (`identity_named`, plan 36-D.3), read from the photo record of each stored sighting: 18 sightings, 7 named
(all 7 the right object: toolbox 2, ladder 2, stop sign 3) and 11 unverified (9 the right object, 2 the wrong one: both
failures above). So every wrong sighting was marked, but the mark alone does not tell right from wrong: 9 of the 11
marked sightings were correct. The system still uses an unverified sighting. The identity answers for the unverified
ones were for example "red rectangular object", "blue object", "black circular object with white center".

Limits: three trials per object; one layout, with each decoy 2 m from its target and all objects always present; the object
shapes are crude and made by one author; positions chosen by me, not drawn at random; the trials started from the home dock only.
Decision left open: whether an unverified sighting should ask the operator before it is used (plan question 2 chose "store
unverified").

## 2026-12-07 a changed scene, without the robot moving (plan tasks 36-E.1 and 36-E.2)

What changed in the product: the objects of the simulated warehouse are no longer in `sim.launch.py` but in
`src/vlm_nav_sim/config/objects.yaml` (default scene, the same six objects at the same places), with
`objects_heldout.yaml` (plus the twelve held-out ones) and `objects_scene2.yaml`; compose passes `SCENE_OBJECTS`
(default `objects.yaml`). The guide is `docs/guide_changed_scene.md`. One rule was added to the goal reading: "come home" and
"go back" support a trip only to a zone whose name says it is home (home, dock, start, origin, base, casa, inicio, origen).
Before, a second scene without such a zone sent "come home" to a zone the model chose at random ("charging station").

Second scene: `benchmark/scene2/zones.yaml` (loading bay, charging station, aisle 3), `benchmark/scene2/envelope.yaml`,
`objects_scene2.yaml` (4 objects at other places), and 14 sentences in `benchmark/sentences_scene2.json`. Nothing under
`src/vlm_nav` names them.

- 8 new tests in `test_second_scene.py`: the zones and the envelope load together; each scene's envelope is refused with the
  other scene's zones; the prompt lists the second scene's zones and no zone of the first; a goto to a zone of the first
  scene is refused; every `objects*.yaml` names models that exist; the default objects file matches the benchmark truths.
  The home rule has one more test. The full suite has 927 tests and passes.
- Second world in the running simulation: stack recreated with `SCENE_OBJECTS=objects_scene2.yaml`; `gz model --list` showed
  exactly the four objects of that file and the toolbox at (5.0, 3.0). Then the default file again: the six original objects.
  The robot did not move in either start.
- Sentences, model on the GPU, 2 runs each, after the home rule:

| Set | Right in every run |
|---|---|
| first set, `sentences.json` | 29 of 30 (as before) |
| held-out set, `sentences_heldout.json` | 33 of 34 (as before) |
| second scene, `sentences_scene2.json` | 13 of 14 |

  The second-scene set was run before the home rule: 11 of 14 (c05, c06, c10). The home rule then fixed c10 ("find the red
  chair and come home" went to "charging station"). c06 ("go to the charging station", no object) was refused, because a
  mission needs an object to find; I changed its expectation to goal-or-refuse after the first run, which is noted in the
  file. c05 still fails: "check aisle 3 for the red chair", with aisle 3 a zone, becomes a trip after the find, not a search in
  that place. Both fixes were written after seeing these sentences, so 13 of 14 is not a clean figure.
- Not checked: the second scene's zones were not driven by the robot, so they may not be reachable; no map was made for a
  different warehouse; 36-E.3 (the 18-trial benchmark on the default scene) is not done yet.

## 2026-12-07 36-E.3: the 18-trial benchmark on the default scene, 18 of 18 on the second run

- First run (images rebuilt, default scene): `blue-barrel-near` 3 of 3, then `woman-sitting-on-chair` failed twice with
  "nothing stored" (5 steps each), and I stopped the run. Both missions stored a plain "person" at about (0.9, -1.0), the standing
  person near the start. The saved photo said "person wearing purple shirt and brown pants", which the identity check accepted.
- Cause: the model now reads "find the person sitting" as label "person" plus attribute "sitting". `look()` in `robot_agent.py`
  detected and confirmed `the {label}` only and never used the attributes, so the rule "a sitting target needs a description
  with sitting" never ran, and the landmark was named "person" while the benchmark requires "person sitting". The sentence
  scorer counts label and attribute words together, so it could not see this. It came with the free-form goals of this epic.
- Fix: `agent_goal.query_text(label, attributes)` adds a posture attribute (sitting, seated, standing, lying) to the label; the
  robot's detect and confirm use it, and a plain target's landmark name carries it ("person sitting"). Targets with a relation
  keep their names. 3 new tests; the full suite has 929 tests and passes; lint is clean. Images rebuilt and the stack restarted.
- Second run, all 18 trials from the start (`artifacts/benchmark/e3-2026-12-07-rerun/`): 18 of 18.

| Scenario | Trials | Seconds (steps) | Position error (m) |
|---|---|---|---|
| blue-barrel-near | 3 of 3 | 377 (13), 76 (5), 452 (15) | 0.25, 0.32, 0.43 |
| woman-sitting-on-chair | 3 of 3 | 709 (23), 603 (19), 663 (21) | 0.20, 0.36, 0.28 |
| orange-cone-mid | 3 of 3 | 407 (15), 422 (15), 453 (15) | 0.32, 0.32, 0.28 |
| yellow-box-far | 3 of 3 | 558 (17), 574 (17), 540 (17) | 0.32, 0.32, 0.32 |
| green-crate-remote | 3 of 3 | 32 (7), 31 (7), 31 (7) | 0.40, 0.40, 0.40 |
| red-chair-second-layout | 3 of 3 | 392 (9), 121 (5), 212 (7) | 0.30, 0.22, 0.22 |

- The green crate stands 2 m behind the start pose, which is why those trials are short.
- Limits: the pass came after a fix made on the first run's failure, so the 18 of 18 is the second attempt, not a clean first
  run. Other postures and other attribute kinds (for example "empty") are not folded into the query; only the four postures are.
  Sightings still need the operator's approval for each trial, as before.

## 2026-12-07 24-S.1 to 24-S.4, 24-S.6: the tabbed operator page (stage 1)

- `/` is now one page with four tabs (Mission, Navigator, Reports, Photos), the tab kept in the URL hash, and a status bar
  under the tabs on every tab: mode, robot readiness, mission state, and the last journal event. `/api/status` gained `mode`
  (`mock` or `ros`) and `robot` (`ready`, `reason`, from the start-position check). The old `/photos` address redirects to
  `/#photos`; the photos code and search routes are unchanged. Reports holds the report and settings cards.
- 3 new gateway tests (status fields; the four tabs, status bar and every Mission control are in the page with no id used
  twice; the photos tab does not lock itself before login). The full suite has 932 tests and passes; lint is clean.
- Browser check (Chromium, mock gateway on a test port, phone width 390 px and desktop 1100 px): each tab shows only its
  panel; the deep link `/#photos` and the old `/photos` open the photos tab; no horizontal scroll on any tab at 390 px; the status
  bar is visible on every tab; no script errors; a mission left in "approving" kept its state and timeline through four tab
  switches, and the bar showed "mission: approving" and the last event after the next poll.
- Found in that check: the photos script asked `/api/status` when the page loaded, got 401 before login, and left the tab locked
  after login. The probe is removed and login unlocks the tab.
- Not done: 24-S.5 (the Navigator tab with the camera, instruction, Cancel and what the model sees) needs the gateway proxy
  24-N.1; the tab shows a note until then. "Last event" reads the input journal (accepted or rejected inputs), as the plan says,
  not the robot timeline. The running stack has not been rebuilt: the gateway image still serves the old page. Not checked on a
  real phone, and not against the live robot.

## 2026-12-07 24-N.1 to 24-N.3, 24-S.5: the navigator through the gateway

- New `vlm_nav/navigator_proxy.py`, registered by the gateway when `NAVIGATOR_URL` is set (compose sets it to the navigator on
  `127.0.0.1:${WEB_PORT}`; the gateway uses host networking). Routes under `/api/navigator/`, all behind the PIN session:
  `status`, `telemetry`, `detection/<n>.jpg`, `video_feed` (camera stream), `infer` (the instruction, answers streamed back) and
  `cancel`. An unreachable navigator answers 502 `NAVIGATOR_UNREACHABLE`.
- Guards on `infer`, because it moves the robot: refused while a mission is running or paused (409 `MISSION_STATE_INVALID`),
  refused while the robot's start position is not trusted (409 `POSITION_UNCONFIRMED`), and at most 6 per minute per client
  (429). Cancel is never refused. Closing the browser stream closes the navigator's stream, which cancels the goal, as on port 8000.
- Navigator tab (`navigator.js`): readiness checklist (model, camera, depth calibration, transforms, clock, Nav2, odometry, start
  position, stationary; "depth" is the navigator's calibration check, there is no separate depth check), camera, instruction with
  Navigate and Cancel, "What the VLM sees". The camera stream and the 3 s status poll run only while the tab is open.
- 9 new proxy tests against a fake navigator (pass-through, stream, the three guards, cancel not limited, unreachable,
  401 without a session, absent without a navigator URL). The full suite has 941 tests and passes; lint is clean.
- Browser check on the mock gateway with a fake navigator (phone width): readiness, camera (320 px wide frame), target, an
  instruction streamed to "Navigation complete" with the observation and response, cancel, no horizontal scroll; after leaving
  the tab the camera source is removed and no status poll follows; no script errors.
- Live check, gateway image rebuilt and only the gateway restarted (robot, simulation and model untouched), PIN login, phone
  width: status bar "mode: ros | robot: ready"; the Navigator tab showed all nine checks ready and the real camera; the Photos tab
  works and `/photos` goes to `/#photos`; no script errors. Port 8000 from the LAN address does not answer (24-N.3: the navigator
  and its own page are unchanged and stay on localhost).
- Not done: no instruction was sent through the proxy on the live robot (it would move it), so the live `infer` path is covered
  by the fake-navigator tests only. Rate limits and the mission guard are per gateway process. Telemetry, costmap and map routes
  of the navigator's own page (Nav2 view) are not in the tab; 24-D.1 and 24-D.2 (detection history, depth overlay) come next.

## 24-M.4 report preview before send (2026-12-07)

- New routes: `GET /api/missions/<id>/report/preview` (recipient, sender, file name, size, SHA-256, stops reported) and `GET /api/missions/<id>/report.pdf`, both behind the session. Before the PDF is built they answer 409 `MISSION_STATE_INVALID`.
- Reports tab: a "Check before sending" block above the send form; the send button stays disabled until the preview has loaded, and a confirm dialog names file and recipient.
- Tests: 943 passed, lint clean (2 route tests, 1 page-structure check).
- Not done: not yet looked at in a browser, and the gateway image is not rebuilt, so the live page does not have it yet.

## 24-K.1 keyboard (2026-12-07)

- Space held on the Mission tab is push to talk; release sends. Ignored while typing, on a focused control, on other tabs, and for key repeat. Window blur stops the recording.
- Escape is STOP from any tab once logged in (also Cancel on the Navigator tab).
- Browser check on the mock gateway with a fake microphone: Space down shows "Listening", up returns to idle; Space in the text box types a space and does not record; Escape on a running mission paused it. No script errors. 19 gateway tests pass, lint clean.
- Not done: no real microphone, not tried on a phone, Escape not tried on the live robot.

## 24-D.1 detection history strip (2026-12-07)

- Navigator tab: a "Recent detections" card with the last 8 marked frames, newest first. Each thumbnail is the analysed frame with its box and carries the verdict (label, status, score, similarity) in text; the border colour follows the band from detection_marks.py. Tapping one shows it large with the model reason; tapping again returns to the newest.
- Data: the existing `/api/navigator/telemetry` and `/api/navigator/detection/<id>.jpg` through the gateway; polled every 3 s only while the tab is open.
- Browser check at phone width against a fake navigator (3 marks: confirmed, unusable, rejected): all thumbnails loaded, selection works, no script errors. It exposed a 12 px sideways overflow caused by the strip; fixed with min-width 0 on cards, now 0 px.
- Not done: not seen with real detections from the live robot (none were marked while the page was checked).

## 24-D.2 depth overlay (2026-12-07)

- Navigator tab: a "Show depth over the camera" box. When ticked (and the tab open) a colour picture of the latest depth frame is laid over the camera at 55 % and refreshed once a second. Blue is near, red is far (0.15 to 8 m, the limits the navigator uses). Magenta marks depth that is not usable: no reading, or outside those limits. A key line explains the colours. Unticking or leaving the tab stops the requests.
- Code: `nav_view.depth_view` (pure numpy, 2 tests); the web bridge keeps the latest depth message and draws it only when `/depth.jpg` is asked for; the gateway passes it on as `/api/navigator/depth.jpg` behind the session (1 test).
- Browser check at phone width against a fake navigator: no requests while off, 3 in 2.5 s while on, none after leaving the tab or unticking, no script errors.
- Not done: the bridge side runs inside the application container, which I have not rebuilt or restarted (that restarts the robot stack), so the real depth route is untested on the robot. The gateway image carries the page and the proxy only.

### 24-D.2 live check (2026-12-07)

- Rebuilt the application image and recreated only the application container; simulation, model and gateway kept running. The navigator was ready again in under a minute, start position still trusted.
- `/api/navigator/depth.jpg` through the gateway answered 200 with a real depth picture (floor blue, a person and shelves, magenta where depth is not usable).
- Found on the live page: the layer was blank at each refresh because the image `src` was replaced every second. Fixed by loading each frame off screen and swapping it in when ready; gateway rebuilt. Live page then showed the overlay on the camera (320 px wide both layers), no script errors, no failed requests, no sideways overflow.
- Still not seen live: the detection history strip with real detections (none were marked), and a phone.

## 24-M.3 photo search tab, evidence per result (2026-12-07)

- The Photos tab (epic 21) already searched by words, label, mission and date, and showed verdict, reason, identity, mission and report. Added: the photo's SHA-256 and a line saying the file still matches it (or a warning when it differs), a note "N found of M photos searched", and photos that open full size in a new tab.
- A photo with no mission record shows "SHA-256 now" and says it cannot be checked, because that hash is computed on the spot and proves nothing.
- Mistake caught by the browser check: my first edit pasted a block at the top of `photos.js` and broke the tab; the string-matching tests still passed. Fixed; the browser check on mock data then passed.
- Live check on the rebuilt gateway with real photos (label "blue barrel"): "18 found of 328 photos searched", the first card CONFIRMED with SHA-256 and "The file matches this hash", 5 of 5 thumbnails loaded, no script errors, 0 px overflow. 948 tests pass, lint clean.
- Not done: image-similarity search stays in the `search` container, not in the tab; not tried on a phone; a changed-file warning was not triggered live (no photo was altered).

## 22-H.1 and 22-H.2: mid-run corrections as proposals (2026-12-07)

- New `vlm_nav/corrections.py`: `interpret(text, zones, stops)` turns one sentence into one typed proposal by fixed rules (no model call, so the same words always give the same proposal and the words cannot widen what is allowed): `skip_stop(stop_id)` ("skip stop 2", "skip the next stop", "skip aisle B"), `goto_zone(zone)` ("go to the dock"), `return_home()` ("go home", "come back"). English and some Spanish. Refusals use existing reason codes: `TASK_UNSUPPORTED` (not one of the three, more than one action, or a mission with no stops to skip), `TOOL_ARG_OUT_OF_BOUNDS` (no such zone or stop, a stop already done, text over 200 characters), `TOOL_ARG_INVALID` (empty), `TASK_RELATION_AMBIGUOUS` (more than one zone or stop fits).
- `MissionService.propose_correction` accepts it only for a running or paused mission, keeps it as `mission.correction` (a new proposal replaces one that waits) and writes the event `correction.proposed`. The gateway route `POST /api/missions/<id>/correction` sits behind the session and a 6 a minute limit; `/api/missions/<id>` shows `correction`.
- Journal: every message is recorded, accepted or refused with its reason code, with a hash of the words (not the words).
- Tests: 22 in `test_corrections.py` and 6 in `test_gateway.py` (nothing moves, a new proposal replaces the old, idle refused, paused accepted, refusals with codes, journal, session and rate limit).
- **Not done, and it matters:** a proposal does nothing yet. There is no Approve or Deny (22-H.3), no execution at a safe point (22-H.4), and the decision and result journal entries (22-H.5) wait for those. Not run on the robot or in a browser. For agent missions (the only kind the live gateway runs) `skip_stop` is refused because they have no stops; `goto_zone` and `return_home` will need a way into the agent loop in 22-H.4.

## 22-H.3, 22-H.4, 22-H.5: an approved correction runs at a safe point (2026-12-07)

The owner accepted the three recommendations of `correction_design.md`: no second approval under "approve each action", an approved correction survives Stop (and runs after Resume, expiring after 5 minutes), and `return_home` pauses an agent mission.

- **Service:** `answer_correction` (approve or deny the current proposal id; a stale or repeated answer is `MISSION_STATE_INVALID`), `take_correction` (once, at a safe point; an expired one is dropped and journaled), `correction_view` (`status`, `expires_in`), `clear_correction` (mission ended or cancelled). One slot: a new proposal replaces one that waits and is refused while an approved one waits.
- **Gateway:** `POST /api/missions/<id>/correction/<proposal>/approve|deny`, behind the session; approve shares the 6 a minute limit.
- **Route missions (mock mode):** at the top of each stop. `skip_stop` marks the stop `skipped`, `goto_zone` adds a stop for that zone first, `return_home` goes home and reports. A resumed route leaves skipped stops out.
- **Agent missions:** the loop asks for the correction at the top of each step. It is built from the typed zone (never the words), passed through `parse_action` and the operating envelope, and run with the normal action code. A refusal means no motion and the model goes on. The repeat counter is reset; it is not asked a second time under per-action approval. `return_home` needs a zone with a home word ("home dock"), is refused at proposal time without one, drives there, and ends the run with status `corrected`, which pauses the mission with the landmarks kept (not journaled as a target not found).
- **Journal and events:** `correction_approved` or `correction_denied`, `correction_executing`, `correction_result` (done, failed with a reason code, expired, cleared); events `correction.approved`, `.denied`, `.executing`, `.result`.
- **Tests:** 16 in `test_correction_run.py` (approve, deny, stale id, one slot, expiry, skip, goto, return home, Stop then Resume, cancel clears, agent goto first, agent return home pauses, no home zone, envelope refusal and unknown zone with no motion, no second approval) and 3 in `test_gateway.py`. 995 tests pass, lint clean.
- **Not done, and it matters:** not run on the simulator or the robot; the page has no Approve or Deny buttons yet (24-M.2), so today the routes are used by API only. A correction waits for the action in flight (up to the search limit); STOP is the urgent path. The gateway image has not been rebuilt with the new routes. A route's `goto_zone` stop uses the mock executor's zone table; the live executor never runs route missions.

## 24-M.2: correction card on the Mission tab (2026-12-07)

- New "Change the plan" card, shown while a mission is running or paused: a text box and Propose, then the proposal's effect in words with Approve and Deny, then "Approved: it runs when the robot's current action ends" with the minutes left. Timeline lines for each correction event. The note says STOP interrupts.
- Browser check on the mock gateway (390 px wide): card hidden before a mission, shown when running; "skip stop 2" proposed, approved, Run pressed; the timeline showed proposed, approved, running, done; stop 2 skipped; card gone after. No script errors. (A first failure was a stale mock server, not the page.)
- Gateway image rebuilt and recreated with the new routes and card. 996 tests pass, lint clean.
- **Not done:** the live check (create, approve, propose and approve a correction without pressing Run, then Stop and End) was blocked by the permission classifier and not retried. The robot has not run a correction on the simulator. Not tried on a phone.

## 22-H.6 and 24-M.2: a correction on the live simulator (2026-12-07, 23:31)

- Live gateway (rebuilt), simulator robot, page driven in a browser. Mission "find the red chair": created, goal approved, then on the page "go to central crossing" proposed ("Drive to central crossing at the next safe point") and approved, then Run.
- Timeline: proposed 23:31:39, approved 23:31:40. The robot's first action (the opening look, with a closer look) ended at 23:32:47, **67 s after the approval**; then "Running your change", `goto_zone: arrived` at 23:33:09, "Your change was done". The agent then stored the red chair and finished (goal met, report written, mission done). No script errors.
- This shows the design as intended: the correction did not cancel the action in flight, it ran at the next step, went through the normal drive code, and the agent resumed its goal.
- Found: the timeline said "done" twice (the event and the agent step). Fixed: the agent step is not copied. 997 tests pass, lint clean; gateway rebuilt again.
- `return_home` was run live afterwards (see the next entry). A refusal on the robot is still covered only by mock-world unit tests. Not tried on a phone or the real robot.

## 22-H: `return_home` on the live simulator (2026-12-08)

- Mission "find a yellow bicycle" (not in the world, so the agent keeps searching). "go home" proposed: "Drive to home dock, then pause the mission, at the next safe point"; approved; Run.
- **Run 1:** the correction waited for the opening look (18 s), then `goto_zone` to home dock failed: the Nav2 controller aborted after 0.85 m ("Goal failed", `TASK_NAVIGATION_FAILED`). The page and journal showed "Your change did not run (failed)", the agent went on with its own choice, and Stop and End worked. The failure is in the simulator's navigation from that spot, not in the correction path, which reported it correctly.
- **Run 2** (new mission, robot elsewhere): the look ended, the change ran, `goto_zone: arrived` (29 s), "Your change was done", and the mission went to **paused** by itself, as designed. Then ended by hand. No script errors in either run.
- Not exercised live: landmarks kept on pause (nothing was found in these runs; unit-tested on the mock world).

## 25: map view in the Mission tab (2026-12-08)

- New Map card (`mapview.js`) under the controls: occupancy map, global costmap (off by default), planned path (only while a goal is active), trail, robot arrow, stops (colour by status), landmarks, scale bar, zoom in and out, fit, drag; layer boxes Path, Stops, Landmarks, Costmap. The gateway passes `map.png` and `costmap/<global|local>.png` on from the navigator behind the session; any other costmap name is 400.
- Mock navigator in a browser (390 px wide): map, costmap, path, trail, robot and the stop drawn; 0 px sideways scroll; no script errors.
- Live simulator: the warehouse map with shelves, the costmap and the robot at the home dock drawn, 322 x 241 canvas, 0 px sideways scroll, no script errors. Found live: the page showed the navigator's last finished plan as "path to the current goal" with no goal; fixed (the path needs a target), gateway rebuilt, live page then said "no active goal".
- Tests: 999 pass in the full run (before the last small change); 6 new (proxy routes, refusal of other costmap names, session required, card structure, path only with a goal, read only script). Lint clean (also fixes the E501 that failed CI at `test_gateway.py:455`).
- **Not done:** the map was not watched during a moving mission (25-V.6 stays pending); not tried on a real phone; no tap-to-open for stops and landmarks (that is section 23, optional); the route names are `/api/navigator/...`, not `/api/map` as first planned.

## Sighting policy per mission and container health checks (2026-12-08)

- **Policy:** `sighting_policy` is `flag` (default, the old behaviour) or `ask`, chosen when the agent mission is created (page checkbox "Ask me before storing a sighting whose identity was not named"). With `ask`, `AgentLoop._remember` reads the photo's record; when `identity_named` is false it asks through the approval gate (its own question kind, so "Approve all remaining" does not apply and is not set by it). Allowed: stored. Denied, not answered in 5 minutes, or Stop: the sighting is dropped and the search goes on. A named identity is never asked about.
- **Tests:** 7 new in `test_agent_service.py` (ask stores on approve, drops on deny, no question for a named identity or without the policy, policy validation, gate kind), 1 in `test_gateway.py`. Lint clean.
- **Live (page only):** the checkbox shows for agent missions; with it ticked the goal line reads "A sighting whose identity was not named will wait for your answer." The mission was ended without running. **Not run on the robot with a real unnamed sighting** (none was available).
- **Health checks:** added to `gateway` (login page over TLS), `search` (the sync process runs) and `simulation` (`/clock` publishes; every 30 s because each check costs about 2 s of CPU). Gateway and search recreated and show `healthy`; the simulation was not recreated (that resets the robot's world), so its check starts at the next simulation restart.

## 27-R: roles and audit (2026-12-08)

- **Roles:** the operator PIN gives the operator role. If `REVIEWER_PIN_HASH` is set, a second PIN gives a reviewer session that only reads. The check sits in `require_session`: any request that is not GET, HEAD or OPTIONS from a reviewer is refused with 403 `ROLE_FORBIDDEN` before the handler runs. A reviewer can log out. The status bar shows `role: operator` or `role: reviewer`.
- **Audit:** `audit.jsonl` in the mission store, one line per changing request (accepted or refused): time, role, client address, session hash (8 hex characters of a SHA-256, never the token), route template, mission id, HTTP status, reason code. Request bodies are never stored (a correction's words, the settings password and the PIN cannot reach it). `GET /api/missions/<id>/audit` returns one mission's lines.
- **Tests (`test_roles.py`, 17 cases):** each PIN gives its role; without a reviewer PIN the second PIN is wrong; a reviewer reads but changes nothing; 403 on stop, approve, resume, run, plan and cancel with the mission state unchanged; no correction proposal or answer by a reviewer; **a test walks every POST, PUT, PATCH and DELETE route of the app and needs 403 for a reviewer**; audit lines for approve, correction, stop and the refused reviewer stop; no words, PIN or token in the file; reading routes are not audited. Lint clean.
- **Live (operator session):** the status bar showed `role: operator`; after create, approve, a correction, stop and end, the audit lines for approve (200), correction (201), stop (200) and cancel (200) showed the session hash and client address. No script errors.
- **Not done:** the reviewer session was not tried live (no `REVIEWER_PIN_HASH` is set on the gateway; set one in `.env` to try it). Create routes without a mission id (`POST /api/agent/missions`) are audited with no mission id. A reviewer cannot press STOP by design (the plan says so); someone at the robot needs the operator PIN. Roles are per PIN, not per person: two operators share one PIN and one session hash per login. The audit file is not rotated or purged yet.

## 32-D: manual takeover with a deadman (2026-12-08)

Design: `docs/manual_drive_design.md`. *Take over* (operator only) pauses a running mission, cancels any goal and refuses while the agent run still winds down or the robot still moves; a pad (and the arrow keys) then sends a heartbeat every 0.2 s with the wanted speeds as shares of low caps (0.15 m/s, 0.5 rad/s). The robot side (`ManualDrive`, a 10 Hz timer in `robot_agent.py`) publishes zero when the newest heartbeat is older than 0.5 s, blocks forward or reverse motion when the lidar or the depth layer shows something within 0.35 m (or nothing is known), and ends the takeover after 2 minutes idle or on any Stop. Start and end go to the journal and the audit log; the heartbeats are not audited.

- **Tests (23 in `test_manual_drive.py`, 1 in `test_gateway.py`):** no motion before the takeover; capped velocity; zero after 0.5 s without a heartbeat and driving again after the next one; idle end; forward blocked near an obstacle and when the lidar is unknown, turning and reversing still allowed; heartbeats outside -1..1, NaN, booleans and strings refused; the client and the bridge over real HTTP (takeover, drive, end, 409 before takeover and while moving, 400 for a bad value, Stop ends it); gateway routes (operator drives, reviewer gets 403 on all three but can read the state, takeover pauses a running mission and stops the robot, 409 while the agent still stops, bad heartbeats 400, audit has start and end but no heartbeats, no robot gives 409). 1047 tests pass in the full run; lint clean.
- **Browser (mock robot behind the real gateway):** a reviewer does not see the card; the operator does. Holding the forward button gave (0.15 m/s, 0); release gave zero; **closing the page while the button was held gave zero 0.8 s later**; an arrow key held and released behaved the same; a new page after a reload showed the pad again and *Give control back* ended the takeover; 0 px sideways scroll, no script errors.
- **Deployed:** gateway and application images rebuilt and recreated. Live, the card shows for the operator and `GET /api/manual` answers `active: false` with the caps, so the robot-side routes are reached. Recreating the application left the robot's start position unconfirmed (it started 7.5 m and 151 degrees from its start pose); autonomous runs need it confirmed on the page again.
- **Live on the simulator (owner approved the drive):** took over from the page; holding forward gave 0.15 m/s on the robot's odometry and moved it 0.26 m in about 2 s; release gave zero; holding the turn button gave 0.375 rad/s (the base was still ramping) and 24.5 degrees in 1.5 s. **Deadman, measured:** a second page polled the speed every 100 ms while the first page was closed with the reverse button held (-0.15 m/s). The speed started to fall about 0.6 s after the close and was zero at about 1.0 s (the robot-side timeout is 0.5 s; the rest is the simulated base slowing down and the polling). The takeover was then ended from another page. No script errors.
- **Not done:** the lidar block was not triggered live (no obstacle was driven at; it is unit-tested with given distances); no drive on the real robot; the stop distance after the page closes is about 0.6 s of travel at the cap, which is under 0.1 m; the caps are constants, not read from the operating envelope; the hardware `base_watchdog` was not changed.

## 27-A: accessibility check (2026-12-08)

**Method and limits.** The standard checker (axe-core) was not run: fetching and running it was blocked in this session. Instead `scripts/dev/a11y_audit.py` (own script, Playwright, mock robot behind the real gateway) checks, on every tab at 320 px and 1280 px wide, in light and dark mode: text contrast against WCAG 2.2 AA (4.5, or 3 for large text), a name for every button, link and field, a label for every input, duplicate ids, target size of at least 24 px (2.5.8), image alt text, language, landmarks, and sideways scroll. A second script drives the page with the keyboard only. This is not a full WCAG audit: it does not check screen-reader speech, zoom to 400 percent, motion settings or the live (non-mock) data states.

**Found and fixed**
| Finding | Fix |
|---|---|
| The PIN field was not focused when the page was locked; typing a PIN did nothing until the field was tabbed to | The field takes focus when the lock screen shows, and focus moves to the tab bar after sign-in |
| The map canvas was in the tab order with no focus ring and no keys | Focus ring; arrow keys pan, + and - zoom, 0 resets |
| Warning text (the "mode: mock" pill) was 4.41:1 in light mode | Darker warning colour |
| Muted text and the Stop/Cancel buttons: white text on the light red was 2.28:1 in dark mode; the "map not available" text was 1.10:1 in dark mode | Button text uses the theme's ink colour; map note has its own dark colour |
| Checkboxes were 13 to 22 px wide on phones | 24 px and no shrinking |

**After the fixes:** 0 contrast failures, 0 unnamed controls, 0 unlabelled fields, 0 duplicate ids, 0 targets under 24 px, 0 px sideways scroll, in both modes, on all tabs. Keyboard only: sign in with the PIN, move through 20 tab stops (the last is the voice button) with a visible focus ring on each, no trap, change tab with Enter, type and create a mission with Create (it reached "approving" on the mock robot), use the map keys. The drive pad (*Take over*) is reached by Tab; holding it works with the arrow keys once taken over.

**Not done:** a real screen reader pass, 400 percent zoom and text spacing, reduced-motion, and the live (non-mock) page with real data. Charts and the flow diagram have no text alternative beyond their labels.

## 27-P: privacy of camera data (2026-12-08)

Design and limits: `docs/privacy.md`.

- **Tests (`test_privacy.py`, 10; 9 run in the dev venv, the detector test runs in the image):** retention deletes only old files of the listed kinds in the listed folders and keeps the audit log, settings and new files; a dry run and `RETENTION_DAYS=0` delete nothing; a link out of the folder is not followed; the face box is blurred and the rest of the image and the input are unchanged; photos are blurred by default for both roles; only the operator gets the original with `?faces=show`; `BLUR_FACES=0` turns it off; a report embeds the blurred photo. In the gateway image the detector loads and finds nothing in a blank wall (10 passed). A new `conftest.py` turns the blur off for other tests (they use stand-in files).
- **Live:** photo files from the real gateway come back blurred in 0.05 to 0.07 s; `?faces=show` as the operator returns the original; the retention dry run on the live volumes found 0 files older than 30 days (0 deleted).
- **Detector on simulator photos (no people in the scene):** 6 of 67 sampled photos (9 percent) got a false detection with the chosen setting (10 at the more sensitive setting, 3 at the least). 20 ms per photo.
- **Not done:** no labelled real faces, so recall is not measured; the robot-photo job runs only after the application container is recreated (not done now: it resets the start position); the live camera view and the reports made before today are not blurred; no test that the job deletes on a schedule (the loop is not run in tests, only `purge`).

## 27-T: tracing (2026-12-08)

Design: `docs/tracing_design.md`. `test_tracing.py` (9 tests): a span is one JSON line with its parent and written when it ends; a failing block marks the span and still raises, and the exception message is not recorded; attributes drop prompts, text, tokens, PINs, answers, long strings and nested values (7 of 10 dropped in the test); a failing exporter does not break tracing and the exporter sees what the journal got; **a mock-world mission gives one `agent.step` span per step, numbered in order, with a `vlm.decide` under each and a `tool.look`, and the instruction text is in none of them**; a loop without a tracer runs as before; a changing gateway request gets a span with the route template and the mission id and a read request does not; the trace route answers a reviewer and refuses a request with no session. The agent loop, gateway, roles and service tests still pass.

**Real mission traced (2026-12-08, simulator, after the world was reset):** an agent mission "find the red chair" was approved, run for one step and stopped. Its trace had 8 spans: the approve and run requests (`gateway.request`, 140 ms and 41 ms, status 200 and 202 with the route template and no body), `tool.look` (75.4 s: the first look turns the robot and runs the vision model), `vlm.decide` (184 ms, step 1, attempt 0), `tool.remember` (0.3 ms), the stop request (1.8 ms), and two `agent.step` spans (the first ended normally, the second marked `end: stopped`). No prompt, instruction or secret was in any span. The mission was then cancelled.

**Not done:** no OpenTelemetry exporter; the overhead on the robot was not measured separately (the span writes are under 2 ms in the request spans above).

## 27-U: update path and config-change log (2026-12-08)

- **27-U.3 (`test_config_log.py`, 4 tests):** the first start only stores the watched values; a changed value is logged once with old and new and the source; a changed or removed secret is logged as `[secret]` (neither the value nor a fingerprint is in `config.jsonl`; the state file keeps only a short hash to notice the change); an unchanged value writes nothing; changing the operator settings through the gateway logs role, a short session hash, old and new values, and a repeat with the same value logs nothing. Live: the route answers on the deployed gateway (no changes yet, as expected after the first start).
- **27-U.1 (`docs/update_path.md`, `scripts/runtime/update_images.sh`):** `snapshot` and `list` ran on the three images. **Rollback was exercised:** after deploying a gateway build with the new `GET /api/config/changes`, `rollback <stamp> gateway` recreated the gateway from the snapshot and the route answered 404; building and recreating again restored it. Data was untouched.
- **Not done:** 27-U.2 (image signing); the script's `rollback` for the application and simulation services was not run (it resets the start position and the world).

## Simulation healthcheck applied (2026-12-08)

The simulation container was recreated, which restarts the simulated world, and the application was recreated after it. All six containers now show `healthy` in `docker compose ps` (the simulation check is `ros2 topic echo --once /clock` every 30 s). After the reset the robot reported ready, moved 0.0 m from its start pose, and the position was confirmed on the page before the traced mission.

## 27-S: safety documentation (2026-12-08)

`docs/safety.md` states that the project is simulation only and not certified, lists what the stop, pause, approval, manual drive, mode, speed, obstacle, loss-of-command, position, access, risk, hardware and verification functions are, what a conforming system would be expected to have, and the gap for each. The measured numbers in it come from the earlier validation entries (stop 0.43 to 0.54 s, watchdogs, manual drive deadman about 1 s). It was written from the code, not reviewed by a safety engineer, and the standards' texts were not consulted; it says so.

## Mission run from the page, and the map watched during it (2026-12-08, simulator)

Both runs were started from the Mission tab in a browser (390 px wide) through the real gateway, application and simulation; the position had been confirmed on the page; the operator approved the goal on the page.

| Run | Instruction | Result |
|---|---|---|
| 1 | "find the red chair" | State went running to done in 28 s. The look found the chair in view at (-1.0, 4.4); `remember` stored it; the goal was met; a report was written (SHA-256 2e064771e5c1...). The robot only turned (pose -1.70, 2.94 to -1.60, 2.96): the chair was already in view |
| 2 | "find the orange cone" | Done in 71 s. The look moved closer to confirm the cone (in view at (2.9, -0.8)), `remember` stored it, the goal was met, and a report was written (SHA-256 253a9ef8e867...). The robot drove from (-1.6, 3.0) to (1.7, 0.4), about 3.4 m |

**Epic R item (mission page connected to the agent, simulator run from the page confirmed and recorded): done.** Created, approved, ran, found, stored and reported from the page, twice, with no script errors in the page.

**25-V.6 (map watched during a moving mission): done.** In run 2 the page sampled the telemetry and the map canvas every 5 s. The pose moved from (-1.6, 2.9) to (1.8, 0.5) and back to (1.7, 0.4); the canvas image changed at every sample while the robot moved. Screenshots at the start, mid-drive and end show the robot arrow at three places along its trail, and the line under the map followed (`Robot at 0.0, 1.7`). The planned path was **not** drawn during the drive, and the line said "no active goal", because the drive inside a look is not a navigator goal (the path is drawn only for one); this is the intended rule from the 25-V checks, not a fault. After the mission the map said "1 landmark(s)", which matches the mission record. The map fits the whole warehouse (a 20 m scale bar), so a 3 m drive moves the arrow a few pixels; zoom shows it larger.

**Not done:** the map was not watched with a goal active (a fixed-route mission or the navigator page would draw a path); not tried on a real phone; the trace of run 2 was not read (tracing was already checked on a real mission).

## 32-I: identification of the simulated base (2026-12-08)

Full write-up: `docs/identification.md`, data: `docs/identification_2026-12-08.json`. Summary: no speed cap up to 0.5 m/s and 2.0 rad/s; positive-direction acceleration limit 0.35 to 0.42 m/s^2 and 0.53 to 0.59 rad/s^2 (the model sets 0.4 and 0.6); negative-direction acceleration and braking from forward or left motion are not limited (0.5 m/s to rest in 0.1 s); braking from reverse or right motion follows the same 0.4 and 0.6 limit. One run per step, simulation only.

**32-I.2:** the envelope gained an `acceleration` section (0.4 m/s^2, 0.6 rad/s^2), the loader refuses higher values, and the start check compares them with the Nav2 smoother (new tests in `test_envelope.py`: Nav2 above the limit is refused for linear and angular, the shipped values match and cannot be raised, round trip). The smoother was lowered from 0.5 and 1.0 to 0.4 and 0.6 (angular decel -0.6). After recreating the simulation, application and gateway, a mission from the page ran to done (9 m of driving) with the new limits. Found on the way: updating the application without the gateway made the gateway refuse the new envelope (now in `update_path.md`).

## Reviewer role tested live (2026-12-08)

`REVIEWER_PIN_HASH` was set in `.env` (the `$` signs doubled, as for `PIN_HASH`) and the gateway recreated; the live gateway then had the reviewer PIN loaded. Tested against the running gateway with a separate session for each PIN:

- A wrong PIN gave 401; the reviewer PIN gave 200 and `role: reviewer` in `/api/status`; the operator PIN still gave `role: operator`.
- **Reads, all 200 for the reviewer:** status, a mission, its audit and trace, settings, config changes, position, manual state, navigator telemetry, photo missions and photo search.
- **Changes, all 403 `ROLE_FORBIDDEN` for the reviewer:** create a mission, stop, approve, cancel, confirm position, manual takeover start, manual drive heartbeat, create an agent mission, navigator cancel, and `PUT /api/settings`. None reached its handler (a mission created by the operator stayed as it was).
- **Audit:** the operator's audit view of that mission listed the reviewer's refused stop, approve and cancel with status 403 and reason `ROLE_FORBIDDEN`.
- **Photos:** a reviewer asking for `?faces=show` got the same bytes as the default request (76441 bytes for the same photo), so the original is not served to a reviewer. In this photo no face was detected, so the two were the same size for an operator too; the unblurred case for the operator was tested only with a mocked detector.
- **Page:** the role pill and status bar said `role: reviewer`; the *Drive by hand* card, the approve and end buttons, the correction card and the position card were hidden; no script error. Stop and Run were visible but disabled, **with no mission open**, so this does not show whether a reviewer can press them during a mission (the server refuses them either way).
- **Config log:** the operator's `GET /api/config/changes` now shows `env REVIEWER_PIN_HASH none -> [secret]`: the `.env` change was logged at the gateway start without the value (27-U.3 seen live).

Left over: the pending mission made for the test is still in the gateway's memory (cancel answered 409 for a pending mission with no plan); it disappears at the next gateway restart.

## 27-U.2 signed images (2026-12-08)

`image_signing.py` signs a manifest of the three image IDs with an ed25519 key through `ssh-keygen -Y`; `scripts/runtime/start_verified.sh` refuses to start when the signature or an image ID does not match. 13 new tests (valid, rebuilt image, missing image, edited manifest, other key, no signature, wrong namespace, bad manifest formats). Live: signed the three current images and verified OK (exit 0); a pretended rebuilt image gave exit 3; a manifest with an edited date gave exit 2. The plain `docker compose up` is not guarded. Key kept outside the repository without a passphrase.

## LAN tests prepared (2026-12-08)

`scripts/dev/lan_check.py` and `docs/lan_tests.md` prepared. Run from the robot PC against the gateway it gave the expected answers; the second PC (192.168.1.200 answers ping at 2 ms, but has no SSH) and the phone were **not** tested, because they need a person at the device.

## Second PC on the LAN (2026-12-08, run by the owner)

`scripts/dev/lan_check.py` run on the second PC (192.168.1.200) against `https://192.168.1.185:8443`, with the operator PIN:

| Check | Result |
|---|---|
| Page | 200 in 0.04 s |
| Status without login | 401 (expected) |
| Wrong PIN | 401 (expected) |
| Login | 200, `role=operator`, robot ready |
| 10 status calls | mean 0.061 s, max 0.077 s (0.033 s on the robot PC itself) |
| Plain http port | does not answer (expected) |
| Certificate | **not trusted by that PC**: a browser there will warn until the local CA is installed |

So the gateway works from a second machine on the LAN, is reachable only over HTTPS, and refuses unauthenticated requests. **Not tested:** the page in a browser on that PC (camera, map, chat), the CA install, and the phone. Those steps remain in `docs/lan_tests.md`.

## 26-F Foxglove bridge (2026-12-08)

`foxglove_bridge` 3.6.3 added to the application image; launch flags `foxglove` and `foxglove_teleop` (default false); `foxglove/reviewer_layout.json`; `docs/foxglove.md`. Live: with `FOXGLOVE=true` the bridge listened on `127.0.0.1:8765` only (`192.168.1.185:8765` refused), advertised the 13 whitelisted topics, and offered capabilities `connectionGraph, time`; with `FOXGLOVE_TELEOP=true` `clientPublish, time`; default off closes the port. 3 new tests. Found on the way: an empty list for `client_topic_whitelist` made the launch fail and the application restart in a loop (fixed with a pattern that matches nothing), and an old scratch web server of mine held port 8765 so the bridge could not start (stopped). **Not done:** layout opened in Foxglove Studio, data read through the bridge, the demo video.

## 31-G planner comparison (2026-12-08)

`scripts/dev/planner_compare.py` on the warehouse map, 30 random free pairs (seed 31, at least 4 m apart), planning only. NavFn 29/30 (0.07 s mean), Smac 2D 28/30 (0.17 s), Theta* 28/30 (0.13 s); mean path lengths within 1 percent. Decision: keep NavFn. Full write-up and data: `docs/planner_comparison.md` and `docs/planner_comparison_2026-12-08.jsonl`. Found while testing: a test node that uses Nav2's action name takes its requests (fixed with remapping), and `ros2 run` leaves the planner node running (fixed by starting the binary directly).

## 31-R route ordering (2026-12-08)

`src/vlm_nav/vlm_nav/route_order.py` (pure logic): the stop order that gives the shortest straight-line route from the start, by trying every order up to 8 stops and by a nearest-neighbour start with 2-opt above that. Optional latest-arrival times at 0.25 m/s are respected. 10 tests in `test_route_order.py`, including 300 random cases where the chosen order is never longer than the given order or the nearest-neighbour order. **Not done:** 31-R.2 (show the order and length on the approval step) and the wiring into mission planning. The order must not override a sequence the operator asked for (words such as "first", "then"), so that wiring needs a rule first.

## 31-R.2 approval step (2026-12-10)

The route proposal carries `route` (`route_order.route_summary`): the order that will run (stop numbers as given), its straight-line length, a suggested shorter order and the saving. The route card on the page shows these; the approved route still runs in the order shown. Tests: 5 new in `test_route_order.py` (summary never longer than the planned order over 100 random cases; exact zigzag example 24 m planned, 9 m suggested), 1 in `test_mission_service.py` (the approval event carries the summary), 1 in `test_gateway.py` (the page code and markup have the lines). Suite: 1107 passed, 1 skipped before the last test addition; the related files pass after it (60 passed).

Live: the image was rebuilt, snapshotted first (`prev-20261210-045659`), re-signed, and the application and gateway recreated (position confirmed). A route mission through the API with the two zones gave `route` in the proposal (2 stops, 4.12 m, no shorter order), and was cancelled without approval; the robot did not move.

**Found, not fixed:** the page's *Create* sends an agent goal while the agent is on, and the route card only shows for route missions. So a person using the page does not see this card; it is reached through the route API. Also the browser test could not drive the page's Create button (the form did not submit from the browser test). Decide whether the page should offer the route flow, or the card should also show for agent goals.

## 31-RP.1 simulated blocked corridor (2026-12-10)

`scripts/dev/blocked_corridor.sh place` builds a 2 m wide corridor (two side walls 2 m long) with a barrier across its middle on the route from the robot to the central crossing, in the simulator. The planner then routes around it: 5.12 m against 4.61 m without it, closest approach 1.25 m from the barrier centre. `docs/blocked_corridor.md` has the method and limits; `docs/blocked_corridor_2026-12-10_result.json` the result. The robot did not move; the boxes were removed afterwards and the world checked (none left).

Found on the way: (1) the map and the simulator frames differ in rotation and shift, so a corridor given in map coordinates landed 1.5 to 3 m from the route (fixed: transform from the robot's pose in both frames); (2) `docker compose exec` inside a `while read` loop reads the rest of the input, so only the first box was created (fixed with `< /dev/null`); (3) `/amcl_pose` is transient-local and needs a matching subscription. 31-RP.2 (the robot replans or stops and asks, with the robot moving) is not done.

## 31-RP.2 replanning with the robot moving (2026-12-10)

Corridor placed, mission `9960e9f20f2b` planned, approved and run through the API. The robot drove around the outside of the corridor (sampled positions at least about 1.7 m from the barrier). **Not passed:** the mission marked the stop done, but AMCL and the map transform put the robot 1.1 m short of the central crossing; the photo was taken there. The application log shows follow-path aborts and a spin failure before "Goal succeeded". Recorded as a defect; the stop accounting needs a position check before this test can pass. The boxes were removed and the world checked (none left). Method and numbers: `docs/blocked_corridor.md`.

## 31-RP.2 replanning around a blocked corridor (2026-12-10): passed

Mission `289de71c6847` ("go to the home dock"): the corridor sat 0.8 m ahead of the robot on the 3.03 m route (3 boxes, 2.0 m wide, barrier across). The route with the corridor was 5.42 m. The robot went round the east end of the barrier, reached the dock (AMCL 0.21 m from the stop, inside the 0.5 m check), and the stop was marked done. The boxes were removed (0 left).

Before this run, two defects were fixed: AMCL used the frame `base_footprint`, which does not exist in this robot's TF tree, so `/amcl_pose` stalled (now `base_link`); and an unreachable stop carried on silently (now pauses for the operator, with tests). Unit tests: 1116 passed, 1 skipped for the full suite. The pause was not run live. Details: `docs/blocked_corridor_rp2_2026-12-10.md`, `docs/blocked_corridor_rp2_2026-12-10_result.json`.

## 30-L localization health (2026-12-10): passed

Rules and limits: `docs/localization_health.md`. Unit tests: `test_localization.py` (15) and the mission test for a localization fault. Full suite: 1132 passed, 1 skipped.

- Normal drive home to dock: 53 reports, no fault; largest spread while moving 0.317 m and 0.179 rad.
- Forced fault (AMCL deactivated during a drive): the flag went unhealthy about 2 s later, the robot stopped, the mission paused with `LOCALIZATION_LOST`, and the stop stayed pending.
- Recovery: AMCL reactivated, position seeded and confirmed, flag healthy, Resume finished the stop and the mission.

## 30-Z keep-out and slow areas (2026-12-11)

Plan 30-Z; design in `docs/keepout_and_slow_areas.md`. Simulation, the application container rebuilt and restarted with the masks.

| Check | Result |
|---|---|
| Unit tests (`test_areas.py`, 20) and the full suite | areas file read and refused when wrong; a stop or route stop inside a keep-out area refused with `WAYPOINT_IN_KEEP_OUT` before any leg is planned; the masks draw the same rectangles; the filters are added last to the costmaps. Full suite 1152 passed, 1 skipped, before the speed change and the localization fix |
| Nodes after launch | keepout and speed mask servers, both filter info servers, both costmaps: all active |
| Keep-out in the global costmap | cost 100 at (2, -5) in the mouth; 0 in the aisle and in open floor |
| Path through the mouth | straight line 5 m; planned path 42.3 m with no pose inside the area |
| Goal inside the area | the planner ends at the edge (1.5 m): the software check is the refusal |
| Slow lane, dock to (2, -15) and back | 0.20 m/s outside, 0.15 m/s inside; the first percentage version gave 0.12, and a 'no limit' of 0.25 raised the cruise to 0.25: both fixed and measured again |
| Full suite | 1157 passed, 1 skipped |
| Found on the restart | `/api/status` returned 500 when AMCL's latched pose arrived before any odometry (`LocalizationHealth.check` subtracted from None): fixed and tested; found by the restart, not by a test |

## 30-D moving obstacle (2026-12-11): passed

Design, results and limits in `docs/moving_obstacle.md`. A 0.5 m box walks across the planned route at 0.4 m/s. Three runs: the robot stopped 3.7 to 4.3 s (collision monitor `approach`), resumed and reached the goal each time; the baseline without the box did not react. It stopped and resumed; it did not replan. Closest approach is not measured (no box position, no contact sensor). A first run reacted to nothing because the map-to-world constants were stale; the script now reads the transform at the start.

## 30-B project behaviour tree (2026-12-11): passed

Design, results and limits in `docs/behavior_tree.md`. A goal inside a closed ring of boxes: goal check passed, the look-around turn ran 12.2 s, the robot stopped 2.1 m from the goal when the ring entered the costmap, then six recovery rounds (clear, back out 0.21 to 0.39 m, wait, turn) and the goal failed (status 6) at 145.7 s. Before the fix the back-out did not move: `velocity_smoother` `min_velocity` x was 0.0, so Nav2's BackUp (also in Nav2's default tree) ran its 10 s without moving. A first test with a wall across the floor never reached the recovery branch (the planner routed around the unseen ends) and was replaced.

## 30-P navigation parameter sweep (2026-12-12): passed

Design, results and limits in `docs/navigation_sweep.md`. 8 configurations (speed 0.10 to 0.25 m/s, inflation 0.3 to 0.7 m, goal tolerance 0.10 to 0.40 m, one at a time) x 2 routes x out and back x 2 repeats; 63 drives attempted, 1 skipped (start not reachable after failures). The baseline (0.20 m/s, 0.5 m, 0.25 m) succeeded 8 of 8, median 41.4 s. Inflation 0.3 m failed all 4 open-floor drives (63 recoveries) and passed the 3 aisle drives; every other configuration had at most one failed drive. With 4 drives per route a single failure is not attributed to a parameter. Parameters were set live and the baseline was restored and read back afterwards. Edge cases of the spec, the numbers and the measuring loop are in `docs/navigation_sweep.md` (30 tests, fake robot).

## 33-U localization uncertainty (2026-12-12): passed, with a limit

Design, limits and results in `docs/localization_uncertainty.md`. One value (AMCL spread combined with the distance moved since AMCL's last update) gives the levels ok, uncertain (warning, clears by itself) and lost (the spread rule, latched). Limits come from 1697 samples over three legs (largest normal gap 0.071 m; value 0.287 m). Live, with AMCL frozen mid-drive at about 0.2 m/s: the warning rose 0.5 to 1.3 s after the freeze and 1.0 to 1.9 s before the latched fault. It came before the 0.25 m goal tolerance in two of three runs and 0.005 m after it in the third, so the early warning is not guaranteed to beat the tolerance. A 1 Hz health topic was too slow (warning at 0.275 m) and now runs at 5 Hz. Deactivating AMCL with the lifecycle command restarts the whole Nav2 stack, so it is not a clean stall test.

## 33-F EKF sensor fusion (2026-12-12): passed, with limits

Design, results and limits in `docs/ekf_fusion.md`. An IMU was added to the simulated robot, and a `robot_localization` EKF fuses wheel-odometry speeds, the IMU yaw rate and the AMCL pose; it publishes no transform and Nav2 does not use it. Scored against Gazebo's true pose: in one 25 m drive the EKF mean error was 0.060 m against AMCL's 0.066 m (about the same), and wheel odometry alone drifted to 1.0 m. With AMCL frozen for 3.5 s while the robot kept moving, the EKF stayed within the 0.25 m goal tolerance in 3 of 3 runs (0.01 to 0.13 m) and the stale AMCL pose was 0.52 to 0.61 m off. Not better than AMCL once AMCL resumes after a stall: the EKF follows an AMCL jump. Two defects were found by the benchmark and fixed: sideways speed was unmeasured, so the filter ran away at 0.8 m/s at rest; and my first scoring aligned the EKF at one stale sample, which showed a false 0.65 m error. One unexplained 3104 s monitor fault, not reproduced.

## 33-K AprilTag position correction (2026-12-12): passed, with limits

Design, results and limits in `docs/tag_localization.md`. Two tag36h11 boards stand in the simulated warehouse; `apriltag_ros` finds them and `tag_localizer` turns each sighting into a robot pose in the map and, when it differs from AMCL by 0.20 m or 0.10 rad, sends it to AMCL as an initial pose and records it. With the robot standing still, 6 wrong poses of 0.44 to 0.60 m given to AMCL at two tags were all corrected to under the 0.25 m goal tolerance (median 1.24 s, final error at most 0.124 m, heading at most 0.06 rad); with the localizer stopped, all 6 stayed. Sightings while driving were scored for error only (28: tag-derived pose off by up to 0.15 m, AMCL by up to 0.13 m). Found and fixed: most sightings were dropped because the transform wait ran on the thread that receives transforms. Not tested: driving drift corrected at a marker, real tags and cameras. The boards are new obstacles in the default scene.

## 34-C Camera calibration and mount check (2026-12-12): passed, with limits

Design, results and limits in `docs/camera_check.md`. At start the navigation launch checks the camera info and the camera to base transform against `config/camera.yaml`, and fits the floor seen in the depth image against the transform. A failed check leaves the depth layer out of both costmaps, makes the agent refuse sightings with the reason code (`CAMERA_DATA_MISSING`, `CAMERA_INTRINSICS_MISMATCH`, `CAMERA_EXTRINSICS_MISMATCH`, `CAMERA_FLOOR_MISMATCH`), and is kept in the run index (table `camera_checks`) and on the gateway status. With the transform tree perturbed in the simulator, 4 of 4 faults outside the tolerance (5 cm up, 5 cm forward, 3 degrees pitch and roll) were refused and 2 cases (no fault, 1.5 cm) passed; all six were in the run index; the agent bridge refused `/look` while the check was failed and not after a normal restart. The floor test sees only height, pitch and roll: a forward shift is caught only by the stored mount. Tolerances are chosen, not measured on a robot. Found and fixed: an empty launch argument crash-looped the simulation, the report node rejected `--ros-args`, and my runner's index query lacked the ROS overlay.

## 34-CC Calibrated confidence (2026-12-12): measured; the 0.75 threshold means little

Details in `docs/confidence_calibration.md`. 26 labelled frames, 3 answers each through the mission classification prompt. The model's confidence has three values (0, 0.85, 0.98): 0.98 was right on 66% of 41 answers, 0.85 on 0% of 7. Decoys (blue chair, red non-chair) got 0.98. Every threshold from 0.01 to 0.85 gives the same decisions (precision 0.56, recall 0.82 per answer), so 0.75 corresponds to no accuracy level. Threshold not changed (3 frames at 0.85 are too few). The agent path does not use the number. Limits: one simulated world, 26 frames, truth by eye.

## 34-OV Open-vocabulary detector (2026-12-12): measured; not adopted

Details in `docs/open_vocabulary.md`. OWLv2 base on the 26 labelled frames: 0.139 s median per frame against about 0.24 s for the VLM, 0.8 GB GPU, AUC 0.73. Keeping every red chair lets 11 of 15 empty frames through; screening would save about 0.06 s per frame and cost 0.14 s, so it is not adopted. VLM at frame level: 9 of 11 found, 7 of 15 empty frames wrongly passed. Limits: 26 frames, one world, one query phrase, VLM latency from 8 frames.

## 34-SD Synthetic partly hidden chairs (2026-12-13): measured; no rule change

Details in `docs/synthetic_occlusion.md`. 560 simulator frames with measured visible share. Agent look step on the 26 real frames: precision 1.00, recall 0.55 at every partly-hidden threshold from 0.05 to 1.01, so tuning on the synthetic set changes nothing on the real set. On the synthetic frames the current 0.15 gives 1 wrong sighting, the rule off 26. Recall is lost earlier: the identity check does not confirm a 50 to 95% visible chair in 115 of 242 frames. Real and synthetic results are reported apart. Limits: one chair and background, 11 real positives. Follow-up 34-SD.4 (later option).

## 29-M Landmarks that remember and can move (2026-12-13): unit-tested; not wired to missions

Details in `docs/semantic_map.md`. The landmark store counts sightings, keeps `last_seen`, and a sighting of the same label more than 1.0 m from the stored position marks it moved and keeps both positions. Seven unit tests; full suite 1346 passed. Found: no mission uses the landmark store (the gateway and robot agent build the agent loop without one), so nothing was exercised in the simulator; connecting it is plan 29-M.4 (later option) and needs a decision on the benchmark. The 1.0 m limit is chosen, not measured.

## 29-B Recorded runs (2026-12-13): built and run once; not opened in Foxglove

Details in `docs/run_recording.md`. Each agent run through the gateway is recorded to one MCAP file (colour, depth, camera info, odometry, AMCL pose, TF, map, plan); path, size and SHA-256 are in a sidecar file and the `recordings` index table; the event log says `recording.saved`. A real run (blue barrel, 33 s, simulation) gave 17.4 MiB with all topics, and the hash verified. 12 new tests (fake recorder, no ROS): command, hash, index and rebuild, a changed file fails verification, failure of the recorder never fails the mission, old recordings are deleted by retention; full suite 1358 passed. Not done: opening the file in Foxglove (a sample is at `artifacts/mcap-sample/`); frames are not blurred in it; a gateway that dies mid-run leaves an unindexed file.

## 29-E Model latency and memory on this machine (2026-12-13): measured

Details in `docs/model_latency.md`. Qwen3-VL 4B (Q4_K_M, Ollama) on an RTX 5070: medians detect 0.33 s, identity check 0.18 s, text rating 0.04 s (warm, 40 calls each, stack idle). GPU 4.3 GiB for the model runner. The inference container holds 8.5 GiB of RAM and the application container peaked at its 1 GiB limit, so an 8 GB machine is not shown to fit. Not measured: cold start, latency during a drive.

## 2026-12-13 full suite in the container: 1352 passed, 7 failed (image gaps, not code)

The suite was run in a throwaway container of `vlm-workshop-ros:local` with the repository mounted read-only over `/ws` (no network). Without the mount the image has no `scripts/`, `audio/` or the benchmark modules, and 9 test files fail to import: the command `docker run ... pytest /ws/src/vlm_nav/test` that the README used to give does not work on the image as built (README corrected). With the mount: 1352 passed, 7 failed: six tests need `qdrant_client` (it is in the search image, not the ROS image) and one needs `cv2.aruco.ArucoDetector` (the image's OpenCV is older). In the project `.venv` the same suite gives 1358 passed, 1 skipped. Open: make those tests skip when the library is missing, or put the libraries in the image.

## 2026-12-13 detections as 3D objects (10.2)

Design and limits: `docs/objects3d.md`. Unit tests: `test_objects3d.py` (10): box size, merging and the 0.5 m rule, restart, damaged line, `/objects` with and without the token. Live (simulation, rebuilt image): from (-0.86, 1.89) facing the red chair at (-1.0, 4.5), one `look` stored (-1.07, 4.46, z 0.43), 0.08 m from the truth, box 0.76 x 1.13 m at 2.57 m. A second look from (1.0, 2.5) returned no sighting; merging was not seen live. Full suite in the container after the skips: 1352 passed, 7 skipped.

## 2026-12-13 depth error against known distances (10.3)

Method, table and limits: `docs/depth_accuracy.md`; result `artifacts/benchmark/depth-accuracy-2026-12-13/`. Simulation, flat panel at 0.3 to 7 m and 0, 30, 60 degrees, five frames each. Square-on: within 2 mm to 7 m by the sensor and by the agent's rule, no difference between frames (the simulated depth has no noise). Slanted: the agent's nearest-20% rule reads short (-17 mm at 1 m and -258 mm at 7 m at 30 degrees) and refuses at 60 degrees from 3 m. A first run with a centred box failed from 4 m because the floor in the box is nearer than the panel; the box was moved above the horizon. Not measured: real sensor noise (10.5). Unit tests: `test_depth_accuracy_report.py` (3).

## 2026-12-13 depth as agent tools, size check, depth-based side view (10.4)

Design, limits and what is not done: `docs/depth_tools.md`; result `artifacts/benchmark/depth-tools-2026-12-13/`. Simulation, rebuilt image: a panel and a 0.25 m high box at 0.6 to 6 m; `measure_distance` within 2 mm at every distance (the low box at 6 m is not seen above the floor line, as designed); `check_clearance` at 0.5, 1, 2 and 3 m right in all 56 cases. Offline on 414 synthetic frames with a partly hidden chair: the occluded side right in 230, undecided in 184, wrong in 0. Unit tests: `test_depth_tools.py` (22). Not measured: the model choosing the tools, the size check inside a benchmark run, the side view on the robot, real sensor noise (10.5). The tools are off until `envelope.yaml` lists them (an approved-limits decision for the owner); the size check is off unless `DEPTH_SIZE_CHECK=1`.

## 2026-12-13 benchmark with the depth tools offered and the size check on (10.4)

`artifacts/benchmark/depth-tools-live-2026-12-13/`: 16 of 18 trials passed through the gateway (blue-barrel-near 3 of 3, woman-sitting-on-chair 3 of 3, orange-cone-mid 3 of 3, yellow-box-far 1 of 3, green-crate-remote 3 of 3, red-chair-second-layout 3 of 3); errors 0.10 to 0.42 m. The model used no depth tool in 18 missions and the size check refused nothing. Failures: yellow-box-far trial 1, the model chose `stop` after seeing the box; trial 3, navigation failures and the step limit. No control for that scenario. One control trial with everything off (`artifacts/benchmark/control-2026-12-13/`): blue-barrel-near passed, 0.27 m. Before this, three attempts failed because the agent bridge was killed (signal 9) in a container limited to 1 GiB (plan 29-E.3); the run used 2 GiB and recording off. Details: `docs/depth_tools.md`.

## 2026-12-14 control run of yellow-box-far with the depth tools off, and the application memory limit

`artifacts/benchmark/control-yellow-box-2026-12-14/`: 3 of 3 passed (574, 634, 483 s; 0.32, 0.40, 0.41 m), against 1 of 3 with the tools offered and the size check on on 2026-12-13. Too few trials to attribute the two failures to 10.4 (docs/depth_tools.md). The application memory default was raised from 1 GiB to 2 GiB (plan 29-E.3; `compose.yaml`, `.env.example`, `.env`) because the agent bridge was killed in 7 of 7 missions at 1 GiB; the benchmark and control runs used 2 GiB and recording off (`RECORD_RUNS=0`), and recording with 2 GiB is not yet measured.

## 2026-12-14 recording on at the 2 GiB limit, rosbag record and replay, relation accuracy, second look, voice, flow view

All in simulation, on the development machine. Details and limits are in the linked documents.

- **Recording at 2 GiB** (`artifacts/benchmark/recording-2gib-2026-12-14/`): `blue-barrel-near` through the gateway with recording on, finished `done` in 443 s, 0.32 m; application memory peaked at 1.116 GiB; recording 238.7 MB with its sidecar and SHA-256. (`docs/run_recording.md`)
- **Rosbag** (`artifacts/benchmark/depth-bag-2026-12-14/`, `docs/rosbag.md`): the simulated OAK-D recorded at 9 distances and 2 angles; depth error and the camera check measured from the bag alone in the ROS container: square-on within 2 mm to 7 m (as live), 30 degrees up to 155 mm at 7 m, camera check passed. First run: every case beyond 2.2 m read 2.25 m because an AprilTag board stood in front of the panel; the record script now moves it away. Real OAK-D recording not run (no camera).
- **Relation accuracy** (`artifacts/benchmark/relation-accuracy-2026-12-14/`, `docs/relation_accuracy.md`): 60 scenes, 4 questions each: left or right 101 of 120, nearer or farther 92 of 120; mask centroids and depth 57 and 59 of 60.
- **Second look at a refused partly hidden chair** (`artifacts/benchmark/second-look-2026-12-14/`, `docs/synthetic_occlusion.md`): real frames recall 0.55 unchanged, one decoy accepted (h09), precision 1.00 to 0.86. Not adopted. The synthetic run was stopped after 35 frames.
- **Voice** (`artifacts/benchmark/voice-e2e-2026-12-14/`, `docs/voice_e2e.md`): 40 synthetic clips, language right 40 of 40, word error 0 to 5.4%; gateway route 20 of 20, identical transcripts; browser capture with a fake microphone exact in both languages; "silla" heard as "sitia". GPU 5.5 GiB of 12 with the vision model and speech; vision 0.22 to 0.37 s and speech 0.12 to 0.20 s when both run. The first browser run repeated the Spanish sentence because the fake microphone loops its file; fixed by holding for the clip length.
- **Flow graph, handoff, replay** (`docs/flow_view.md`): `scripts/dev/flow_view_check.py` on a mock robot at phone width: handoff strip and diamond node shown and cleared; replay of 20 events equals the live 20 and the graph at the end equals the live graph; `a11y_audit.py` clean on 12 combinations. Tests: 2 in `test_gateway.py`, 1 in `test_privacy.py` (retention), 1 node test in `test_flow_logic.py`, 2 in `test_perception.py`.
- **Test suites**: `.venv` 1399 passed, 1 skipped; container 1392 passed, 8 skipped (the ROS image has no `node` as well as the earlier 7 skips). Test record: 52 rows.
- **Not done**: the replay was not run against the real simulator's missions (none finished since the gateway was rebuilt); nothing was tried on a phone, with real Spanish speech or a real microphone.

## 2026-12-14 depth tools on and off, 10 trials each (10.4)

`artifacts/benchmark/depth-tools-onoff-off-2026-12-14/` and `depth-tools-onoff-on-2026-12-14/`: `yellow-box-far` through the gateway, 10 trials per setting, 2 GiB, recording off. Off 9 of 10 (635 s median; one wrong detection 7.7 m off). On (three tools in the envelope, `DEPTH_SIZE_CHECK=1`) 3 of 10 (6 wrong detections 6.9 to 15.2 m off, 1 paused after navigation failures). From the event lists and journals of the 20 missions: no depth tool call, no `DEPTH_SIZE_IMPLAUSIBLE`; 7 of the 8 failures begin with a first `look` that reports a yellow box at about (-1.7, -1.7), 2 m from the start (1 of 10 off, 6 of 10 on). Cause not found; the application and gateway were restarted between the two runs, so setting and restart changed together. The stack was put back to defaults (tools off, size check off, original envelope) by the run script. Details: `docs/depth_tools.md`.

## 2026-12-14 replay of a real simulator mission

`artifacts/benchmark/replay-real-2026-12-14/`: `blue-barrel-near` through the gateway finished `done` (393 s, 0.25 m). Its saved event list (23 events) equals the live list; the page listed and replayed it with the right graph. `agent.idle` now has a readable line. Details in `docs/flow_view.md`.

## 2026-12-14 recorded mission opened in Foxglove

`artifacts/mcap-sample/real_mission_4775d27ec355.mcap` (mission 4775d27ec355, 385 s, 213 MB, 28,128 messages, nine topics, SHA-256 equal to the sidecar) was opened in Foxglove Studio by the owner and plays once panels are added and playback is started. The 3D view and the depth colour map were not reported. `docs/foxglove.md`.

## 2026-12-14 phone test and Foxglove, reported by the owner

The owner ran the phone steps of `docs/lan_tests.md` (sign-in, tabs and map, replay of a stored mission, handoff, English and Spanish voice) and opened the recorded mission in Foxglove, and reported that everything worked. **Not recorded**: phone model, browser, certificate warning, transcripts and their times, Foxglove panels or screenshots. The second PC's browser check and CA install were not part of this report.

## 2026-12-14 demo GIF

The owner's screen recording of Foxglove Studio playing a recorded mission (133 s, 1280 x 720, 60 fps; `artifacts/demo/real_mission_4775d27ec355.mp4`, git-ignored) became `docs/media/foxglove_mission_demo.gif`: cropped to the Foxglove window (dock and clock left out), 180 frames at 2 fps, 480 x 259, 32 colours, 90 s, 1.2 MB (a first version with 450 frames at 5 fps, 560 x 303, 64 colours was 4.2 MB and was made smaller on request), made by `scripts/dev/video_to_gif.py`. It shows Foxglove only; the owner decided on 2026-12-14 to leave the tabbed page out for now, so 26-F.5 is closed with this GIF.

## 2026-12-14 first-look probes (depth tools follow-up)

`artifacts/benchmark/first-look-probe-2026-12-14/`: 80 single looks at eight headings from the start pose (one heading saw a yellow box 10 of 10, the others 0 of 10) and 15 eight-heading sweeps at five start offsets (12 of 15 placed a yellow box). Tools off, size check off, no mission. The cause of the on/off gap (9 of 10 against 3 of 10) is not found. `docs/depth_tools.md`.

## 2026-12-14 trajectory error, ATE and RPE (37-A.2)

`scripts/runtime/trajectory_error.py` on the four recordings of the EKF test of 2026-12-12; no robot moved. Normal drive
(24.2 m): ATE RMSE AMCL 0.072 m, EKF 0.066 m, wheel odometry 0.434 m; RPE over 1 m 0.071, 0.063, 0.043 m. Three runs
with AMCL frozen 3.5 s: AMCL ATE RMSE 0.114 to 0.142 m, EKF 0.035 to 0.094 m. No SLAM pose is recorded yet (37-A.1,
37-A.3). Method and limits: `docs/trajectory_error.md`; report: `artifacts/benchmark/trajectory-error-2026-12-14/`.

## 2026-12-14 SLAM and AMCL on recorded drives, and SLAM map error (37-A.1, 37-A.3)

Six drives from the dock (three `loop` of about 25 m, three `double-loop` of about 50 m), driving approved by the owner,
all legs succeeded. A second `slam_toolbox` ran beside AMCL and published no transform. ATE RMSE: SLAM 0.014 to 0.022 m,
AMCL 0.058 to 0.086 m, odometry 0.475 to 0.954 m. Heading RMSE: SLAM 0.051 to 0.076 rad, AMCL 0.018 to 0.022 rad (SLAM
publishes nothing while the robot turns in place). SLAM walls: median 0.017 to 0.018 m from the reference map. The
effect of loop closure was not measured. Details and limits: `docs/trajectory_error.md`; report:
`artifacts/benchmark/slam-amcl-2026-12-14/`.

## 2026-12-15 Loop closing on and off, side by side (37-A.3)

Three `double-loop` drives (about 50 m) with the owner's approval, all legs succeeded, two SLAM instances on the same
drive. ATE RMSE with loop closing 0.016, 0.017, 0.019 m; without 0.030, 0.021, 0.022 m. Heading and RPE unchanged. Map median 0.016 to 0.018 m with loop
closing, 0.017 to 0.025 m without (run 1: 2803 wall cells against 2215). Whether a loop closed was not logged. Files: `artifacts/benchmark/loop-closing-2026-12-15/`.

## 2026-12-15 depth tools on and off with the start heading fixed

`artifacts/benchmark/depth-tools-heading-off-2026-12-14/` (tools off: 8 of 10) and `depth-tools-heading-on-part2-2026-12-15/` (tools on, size check on: 5 of the 8 trials in the file; trials 1 and 2 of the arm, a pause and a wrong detection, are in the run log only because the session restart killed the run). Combined on arm: 5 of 10. False first look: 1 of 10 off, 3 of 10 on. `docs/depth_tools.md`.

## 2026-12-15 OpenAPI description of the gateway

`docs/openapi.yaml` (OpenAPI 3.1, 56 operations) and `src/vlm_nav/test/test_openapi.py` (6 tests, mock robot, no network): the routes of a gateway made with every option equal the file's routes; the 15 option-only routes are exactly those marked; reader routes allow both roles and changing routes only the operator; every reference resolves; every reason code is in the error list; 15 real answers have their status in the file. Checked against the code and these answers only: no independent OpenAPI validator was run, and the reply bodies of the robot, speech and navigator routes are described loosely.

## 2026-12-16 Browser tests of the page (epic 39)

`src/vlm_nav/test/e2e/`: 49 tests, the real gateway on a mock robot, Chromium through Playwright, about 3 minutes; 48 pass and 1 is a strict expected failure. They cover login, a mission to the report preview, STOP, Escape and resume, per-action approval, mid-run corrections, manual drive, the reviewer role, failure messages, voice with a fake microphone, photos, replay and phone width. A failed test keeps a screenshot and a trace in `artifacts/e2e/` (git-ignored). Run: `PYTHONPATH=src/vlm_nav ./.venv/bin/python -m pytest src/vlm_nav/test/e2e`.

Full runs the same day: `.venv` 1484 passed, 1 skipped, 1 expected failure; ROS container 1429 passed, 8 skipped (no Playwright there, the browser files are left out). The CI job `browser` is written and has not run on GitHub yet.

Three findings in the page, recorded and not changed: (1) after the server forgets a login, the page still shows the app with "connected"; the next action only gives the toast "Log in with your PIN first." (2) A Resume pressed while the stopped run is still unwinding is undone (the mission pauses again); the test waits for the run to let go. (3) A reviewer is shown Create, the microphone and Run; the server refuses them with 403, and the check that they are hidden is the expected failure (fixed 2026-12-18: the page now hides every control a reviewer cannot use, except STOP, and the check is a normal test). No test uses the simulator or a real robot, and only Chromium was used.

## 2026-12-16 Navigator dashboard moved into the operator page

The dashboard that was served on port 8000 (telemetry tiles, status chips, pipeline steps, Nav2 view with layers, model timer, box on the live camera) is now the Navigator tab of the operator page, merged with what the tab already had (depth overlay, detection thumbnails). `index.html`, `app.js`, `dashboard.js` and `dashboard.css` are deleted; `GET /` on port 8000 redirects to `NAVIGATOR_PAGE_URL`. Checked on the running simulation after recreating `application` and `gateway`: the redirect, 200 from `/status`, `/telemetry` and `/map.png`, 404 for the old files, and the same ROS 2 nodes, topics, services and actions as before (apart from tf listener nodes, whose names are random per start). 7 new browser tests in `test_e2e_navigator.py`; `.venv` 1491 passed, 1 skipped, 1 expected failure. No instruction was sent to the robot from the new tab in this check.

## 2026-12-16 Missions that drive up to what they find

"Move in front of the standing person and then return back to home" was refused: the model returned no target. With the drive spelled out, the model answered correctly but named the step `goto_target`, which the parser refused. Fixed in `agent_goal.py`: a fifth prompt example, and `goto_target` read as `goto_landmark`. Five sentences added to `benchmark/sentences.json` (s31 to s35, one in Spanish). `sentence_baseline.py --repeats 1` on qwen3-vl:4b-instruct: 29 of 30 before, 34 of 35 after, with all five new sentences right and the same single failure (s11) before and after. `.venv` 1508 passed, 1 skipped, 1 expected failure. This checks how the sentence is read; no mission was driven.

Later the same day: "Go in front of the standing person, take a picture, then move back to home" was refused because the model wrote the photo as a step (`take_picture`). A photo step is now left out with a note on the approval card, since the robot photographs each object it finds. Sentences s36 and s37 (Spanish) added; 36 of 37 pass (s11 as before); `.venv` 1513 passed, 1 skipped, 1 expected failure.

Later the same day: a step the robot does not have could vanish from a mission. The model wrote `dance`, the parser refused it, and the retry came back without the step and was accepted. A JSON schema on the model's output was tried first and reverted (it dropped the drive to the person in s37, 8 of 8 runs). Fixed instead in `agent_goal.py` with three rules: a missing capability that disappears on the retry refuses the mission and names the step; a drive the sentence asks for is added when the model leaves it out; a drive the sentence does not ask for is left out, and "come back" goes home. New set `benchmark/sentences_colors.json`, 61 sentences (21 green, 26 gray, 14 red), 15 of them held back while the fix was written. Three passes each on qwen3-vl:4b-instruct. Development 46: green 42/48 to 48/48 runs, gray 57/60 to 60/60, red 15/30 to 30/30. Held back 15: green 15/15 to 15/15, gray 12/18 to 18/18, red 3/12 to 9/12. `sentences.json` unchanged by the fix (s11 still wrong). Still wrong: "do a backflip" is answered as a rotation, which is a real step, and is accepted without it. `.venv` 1534 passed, 1 skipped, 1 expected failure. This checks how sentences are read; no mission was driven.

Later the same day: Read aloud skipped messages. Three causes, each reproduced in a browser test before the fix: the queue kept only four waiting sentences (15 events at once were spoken as 1, 12, 13, 14, 15); one failed speech request switched read aloud off and emptied the queue; audio paused from outside never fired `ended`, so the queue stopped. `readaloud.js` now has no queue limit, asks for a sentence up to three times, and moves on after a pause. `.venv` 1537 passed, 1 skipped, 1 expected failure. Not tried on a phone speaker.

## Kidnapped robot (plan 37-K, 2026-12-16, simulation)

The robot was moved in Gazebo without telling the localization, standing and mid-drive, then given a one-stop mission.
Of 54 trials with a move, 18 raised a health fault and paused, 14 reached the stop anyway, **16 marked the stop done
with the robot 0.77 to 8.08 m away**, 5 paused as unreachable and 1 was left running. None of the 18 mid-drive moves was
detected. A tag sighting recovered 6 of 6 up to 1.4 m and 0 of 4 from 2 m; global relocalization recovered 1 of 12.
Method, limits and two defects found: [kidnapped_robot.md](kidnapped_robot.md).

## Lidar scan against the map (2026-12-16, simulation)

The kidnapped-robot trials again, with the scan-to-map check in `RosExecutor`. Of 54 trials with a move, 52 paused with a
localization fault and **none marked its stop done in the wrong place** (before: 18 and 16). Of 24 drives with no move
that reached the check, 2 were paused as false alarms. Method and limits: [scan_map_check.md](scan_map_check.md).

## Live updates on the operator page (plan 38-L, 2026-12-18)

The page asks for mission events every 1 s and for status and position every 5 s. The gateway now also offers
`GET /api/stream` (server-sent events), and the page uses it whenever it can. The time from an event being logged to the
page showing it, 60 events each at random moments (`scripts/dev/stream_delay.py`; data in
`benchmark/stream-delay-2026-12-18/delay.json`):

| | Median | 95th percentile | Longest |
|---|---|---|---|
| Polling every 1 s | 624 ms | 960 ms | 1002 ms |
| Stream | 1 ms | 2 ms | 4 ms |

No event was missing in either run. The polling figure is what the 1 s timer allows; the stream figure is the real page
in Chromium against the gateway on the same machine, so **it leaves out the network**: over Wi-Fi or a phone the stream
costs one network trip, and polling costs that plus up to 1 s.

What the tests check (`test_event_stream.py`, `test_e2e_stream.py`): no stream without a session; a reviewer may read it;
a reconnect with the last event number gets what it missed, once; the number of open streams is capped at 8 and a
closed or logged-out one frees its place; 8 streams that nobody reads do not slow 2000 appended events or Stop; the page
shows every event once over the stream alone, and polls when the stream is blocked, refused or dropped. The session-end
and resume rules, and the page's use of the stream, were also run against a broken version and failed there.

Two faults of the first version, found by the existing browser test of an unreachable gateway and by thinking through
what polling used to do for free: (1) a stream that kept failing reported an error every second, and each error restarted
the 5 s fallback timers before they could fire, so the page never learned the gateway was gone; the timers are now
started once. (2) While the stream is open the page does not poll, so a gateway that went silent without closing the
connection would have left the last status on screen for good; the gateway now sends a `ping` event every 5 s, and the
page falls back to polling after 12 s without any event (tested with a shortened limit).

Limits. One stream holds one gateway thread for as long as it is open, which is why there is a cap; a client that stops
reading without closing keeps its place until the connection times out. The "robot pose" of the plan is the start
position report: the live pose of the robot is not sent. One side fix: the event log took an event's number outside its
lock, so two threads appending at once could store event 6 before 5, and a reader that had seen 6 would never see 5.

## Nav2 steering by the EKF pose (plan 37-F, 2026-12-18, simulation)

`navigation.launch.py nav_pose:=ekf` makes the EKF publish `map -> odom` in place of AMCL. Same six goals from the dock,
with the default and with the switch, through the real agent robot and Nav2 in a throwaway container. Method, tables and
limits: [ekf_in_nav2.md](ekf_in_nav2.md); recordings in `benchmark/ekf-in-nav2-2026-12-18/`.

| | Nav2 on AMCL | Nav2 on the EKF |
|---|---|---|
| Healthy drives (18 each): arrivals reported | 18 | 18 |
| Healthy drives: goal error, mean / worst | 0.222 / 0.324 m | 0.234 / 0.313 m |
| AMCL stopped 3.5 s mid-drive (12 each): within 0.25 m of the goal | 0 | 10 |
| The same: arrivals reported | 0 | 0 |

No gain on healthy drives; with AMCL stopped, Nav2 on AMCL gives up about a second after the stop and Nav2 on the EKF
finishes the drive. The arrivals are refused in both because the localization monitor (`localization.py`) treats an AMCL
that has been silent for 2 s while the robot moved as a fault; with the EKF steering that rule is the owner's to change,
and it was not. Found on the way: the first run with the EKF aborted 3 of 18 drives, "Lookup would require extrapolation
into the future", because `map -> odom` carried the filter's own time; dating it 0.1 s ahead fixed it (0 of 18 after).
The switch stays off by default.

## AprilTag correction while the robot drives (plan 37-F.3, 2026-12-19, simulation)

AMCL is told a pose 0.3 to 2.0 m wrong, the position is confirmed, and the robot drives 1.8 m toward tag 0 with the tag
localizer running or stopped; 32 drives, Nav2 on AMCL and on the EKF. Tables and limits: the section "While the robot
drives" of [tag_localization.md](tag_localization.md); recordings in `benchmark/tag-while-driving-2026-12-19/`.

| Wrong by | Within 0.25 m at the end, localizer off | Localizer on |
|---|---|---|
| 0.3 m | 4 of 4 | 4 of 4 |
| 0.6 m | 0 of 4 | 4 of 4 |
| 1.0 m | 0 of 4 | 3 of 4 |
| 2.0 m | 0 of 4 | 0 of 4 (the tag never came into range) |

The tag localizer corrects a drifted pose while driving, to within 0.25 m, about 3 to 4 seconds into the drive. At 2 m
wrong the robot never saw the tag in range and nothing was corrected (why was not looked at; the localizer's 1.5 m guard
was not reached). And the localization monitor stops the mission
on a correction of 0.5 m or more (5 of the 7 corrected drives at 0.6 and 1.0 m wrong): it takes the correction for an
AMCL jump. That rule was not changed.
Not run at the time (run later, 2026-12-21: 11 of 18, see the last section): the 18-trial mission benchmark of epic 11 (the defaults of the launch changed in structure for 37-F, though not in
behavior, and were checked only by the 18 healthy drives and the 12 stalled ones of [ekf_in_nav2.md](ekf_in_nav2.md)).

## Nav2 local controllers compared (plan 32-C, 2026-12-20, simulation)

Regulated Pure Pursuit (the default), DWB and MPPI on the same drives with the same speed and acceleration limits: 18 route
drives, 3 crossings and 3 crossings with a walking box for each. Method, tables and limits:
[controller_comparison.md](controller_comparison.md); recordings in `benchmark/controller-compare-2026-12-20/`.

| | RPP | DWB | MPPI |
|---|---|---|---|
| Route drives: Nav2 success / within 0.25 m of the goal | 18 / 15 of 18 | 18 / 17 of 18 | 17 / 17 of 18 |
| Route drives: mean time (s) | 26.7 | 32.5 | 26.6 |
| Route drives: RMS linear acceleration (m/s^2) | 0.085 | 0.149 | 0.059 |
| Route drives: turn reversals per drive | 1.3 | 10.3 | 1.5 |
| Crossing with the box: reached the goal | 0 of 3 | 1 of 3 | 0 of 3 |

RPP stays the default. MPPI is as fast and the smoothest but failed one route and timed out on one first goal (defaults, not
tuned); DWB is slower and zigzags. The box scenario mostly tested the behavior tree: 6 of 9 drives were aborted about 1.7 m
in, when the box was in front. Not run at the time (run later, 2026-12-21: 11 of 18, see the last section): the 18-trial mission benchmark of epic 11.

## The 18-trial mission benchmark on the current code (2026-12-21, simulation): 11 of 18

Six scenarios, 3 trials each, through the gateway (`scripts/runtime/benchmark_live.py --host https://192.168.1.185:8443
--trials 3`), `main` at `fea3e0a` with the ROS image rebuilt that day and every default as shipped (`VLM_SCAN_CHECK=1`,
`LANDMARK_STORE=0`, `nav_pose` amcl, controller rpp). Pass rule as before: the stored position within 0.5 m of the truth.
Data: `benchmark/mission-18-2026-12-21/` (result file, rendered report, one debug bundle per mission). Story and
limits: [README, run of 2026-12-21](../README.md#run-of-2026-12-21-the-18-trials-on-the-current-code-11-of-18).

| Scenario | 2026-12-07 | 2026-12-21 | Position error (m), 2026-12-21 |
|---|---|---|---|
| blue-barrel-near | 3 of 3 | 3 of 3 | 0.39, 0.27, 0.32 |
| woman-sitting-on-chair | 3 of 3 | 3 of 3 | 0.28, 0.30, 0.28 |
| orange-cone-mid | 3 of 3 | **0 of 3** | - |
| yellow-box-far | 3 of 3 | 2 of 3 | 0.28, 0.32 |
| green-crate-remote | 3 of 3 | 2 of 3 | 0.40, 0.39 |
| red-chair-second-layout | 3 of 3 | 1 of 3 | 0.22 |

The 7 failures, from the mission journals (mission ids are in the result file):

| Mission | What ended it | Refused drive |
|---|---|---|
| orange cone 1 | stop after the third look | "viewpoint unreachable: the lidar does not match the map" |
| orange cone 2 | stop after the second look | the same |
| orange cone 3 | stop after the first look | none |
| yellow box 3 | stop after a search step | the same |
| green crate 2 | stored at 0.39 m, stop on the drive home | "navigation failed: the lidar does not match the map ... 54%" |
| red chair 2 | stored at 0.22 m, stop on the drive home, then the lease ran out | "navigation failed" |
| red chair 3 | stop on the drive home | "navigation failed: the lidar does not match the map ... 52%" |

Findings and limits:

- Five of seven cite the lidar-versus-map check of [scan_map_check.md](scan_map_check.md). At the dock the check answers 52%
  against its 55% limit, with and without tag board 0 (checked on the running stack). It was not switched off for a
  comparison run: the safety check stays on until the owner decides, so the share it explains is unmeasured.
- Two failures have no such message (red chair 2, orange cone 3). Cone 3 stopped after the first look, with a tag
  correction of 0.29 m applied just before; not examined further.
- Not run with the previous images: the last full pass was 2026-12-07 and the images on the machine date from 2026-12-10
  (before the tag boards), so no run separates this week's merges from earlier changes.
- A first attempt was stopped after one failed trial (blue barrel, 1690 s, no target stored: the barrel half behind a shelf
  post was called "a blue vertical panel"); it is kept in `benchmark/mission-18-2026-12-21/attempt0-aborted/` and is not in
  the table. The restarted run passed that scenario 3 of 3.
- While looking into it I removed tag board 0 from the running world once (to test the occlusion guess: no change) and
  restored the world by recreating the simulation container; the 18 trials ran on an untouched world.
- The runner calls the failures `not_found` 4 and `unreachable_target` 3; those categories do not name the stop.
