# VLM navigation demo architecture (Qwen3-VL on Ollama)

> **Current backend.** The VLM runs `qwen3-vl:4b-instruct` (the instruct build, not the thinking `latest` tag) in the official Ollama
> container (`ollama/ollama:0.40.18`), exposed as the model alias `vlm` on
> port 8081. Interfaces, search and navigation are described below. Latency,
> memory and coordinate figures must be re-measured for this backend; the
> earlier measurements in [validation](validation.md) belong to older models.

Status: design for the TurtleBot 4 warehouse demo. The application, Nav2
integration and simulation are implemented; the acceptance checks in this
document must be repeated on the Qwen3-VL backend.

Target: x86-64 Linux PC with Ubuntu 24.04 containers, ROS 2 Jazzy, an NVIDIA GPU
(recommended) or CPU inference, and a TurtleBot 4 warehouse simulation.
Memory figures apply to the whole PC, including the OS and browser.

## Application behavior

The user watches a simulated robot's RGB camera in a browser and submits an
instruction such as "go to the chair." The application captures aligned RGB,
depth, calibration and timestamped transforms; asks the VLM for a bounding box;
estimates the object's map position; and asks Nav2 to approach it. The browser
shows the detection, proposed goal, progress, result and a cancel control. Nav2
owns motion planning and velocity commands.

The simulation world, robot model and Nav2 bringup are part of this project,
built on the official Jazzy TurtleBot 4 Standard robot description and warehouse
assets. The project uses the warehouse world only; the earlier small-room scene was removed.

## Runtime layout

<div align="center">

```mermaid
flowchart TD
    B[Browser: image, instruction, progress, cancel]
    subgraph APP[Container: application]
        W[Web bridge]
        O[VLM navigation action server]
        G[Snapshot validation and depth geometry]
        N[Nav2, AMCL, map server]
    end
    subgraph AI[Container: inference]
        L[Ollama server]
        M[qwen3-vl:4b-instruct, alias vlm]
        L --- M
    end
    subgraph SIM[Container: simulation]
        Z[Headless Gazebo Harmonic]
        R[ros_gz bridge and robot state publisher]
        Z <--> R
    end
    B <-->|HTTP: camera stream and request events| W
    W <-->|ROS action: vlm_navigate| O
    O <-->|HTTP: image + prompt, bounded response| L
    R -->|RGB, registered depth, CameraInfo, TF, clock| G
    G -->|validated target pose| O
    R -->|RGB| W
    R -->|scan, odometry, TF, clock| N
    O <-->|ROS action: navigate_to_pose| N
    N -->|velocity command via bridge| R
```

</div>

All ROS processes share one configured `ROS_DOMAIN_ID` and DDS configuration.
The project uses Linux host networking so ROS discovery works across containers.
Inference binds to loopback (`127.0.0.1:8081`); the web UI defaults to loopback.
Ports are configurable. Model weights live in the shared Docker volume
`vlm-workshop-ollama`, which every workshop project mounts as an external volume.

## Operator page and gateway (2026-12-07)

The operator uses one page on the mission gateway (`https://<LAN_HOST>:8443`, PIN login, session cookie). It has four
tabs; the tab is kept in the URL hash and a status bar under the tabs shows the mode (`mock` or `ros`), robot readiness,
mission state, and the last journal event (`/api/status`, `/api/journal/<id>`).

| Tab | What it holds | Data from |
|---|---|---|
| Mission | Goal, approval, run, STOP, timeline, objects | `/api/missions/...`, `/api/agent/...` |
| Navigator | Readiness checklist, live camera, instruction and Cancel, what the model sees, recent detections, depth overlay | `/api/navigator/*` (proxy) |
| Reports | Settings, PDF build, a preview of the report (recipient, sender, file, size, SHA-256, link to the PDF) before **Send** | `/api/missions/<id>/report/preview`, `/report.pdf`, `/send` |
| Photos | Past missions and photos, read only | `/api/photos/...` |

```mermaid
flowchart LR
    P[Phone or PC browser] -->|HTTPS, PIN session| G[gateway :8443]
    G -->|loopback only| W[web bridge :8000 in application]
    G --> M[mission service and agent]
    W --> O[navigator and Nav2]
```

- **Navigator proxy** (`vlm_nav/navigator_proxy.py`): the gateway passes `status`, `telemetry`, `detection/<n>.jpg`,
  `depth.jpg`, `video_feed`, `infer` and `cancel` to the web bridge, behind the session. `infer` is refused while a
  mission is running or paused (`MISSION_STATE_INVALID`), while the start position is untrusted (`POSITION_UNCONFIRMED`),
  and beyond 6 per minute (`PIN_RATE_LIMITED`). `cancel` is never refused. A navigator that does not answer gives 502
  `NAVIGATOR_UNREACHABLE`. Port 8000 stays on localhost and is unchanged. The guards live in one gateway process; they are
  not shared between gateways.
- **Mid-run correction (section 22):** the Mission tab's "Change the plan" card sends the operator's words to
  `POST /api/missions/<id>/correction`. `corrections.interpret` maps them by fixed rules (no model) to one typed
  proposal: `skip_stop`, `goto_zone` or `return_home`. `MissionService` keeps one slot per mission (a proposal, then
  approved or denied through `.../correction/<proposal>/approve|deny`; an approved one expires after 5 minutes) and hands
  it out once through `take_correction`. The agent loop asks for it at the top of each step, route missions at the top of
  each stop. It never cancels an action in flight. The action is built from the typed fields, checked by `parse_action`
  and the operating envelope, and run with the normal action code, so a correction cannot do more than the model can.
  `return_home` on an agent mission drives to the zone whose name has a home word, then pauses the mission (status
  `corrected`). Stop keeps an approved correction for Resume. Details and decisions: `correction_design.md`.
- **Map view** (`mapview.js`, plan section 25): the Mission tab's Map card reads `/api/navigator/telemetry` once a second
  (pose, plan, trail, map size and origin, costmap placement), the map picture from `/api/navigator/map.png` (loaded again
  only when the map changes) and the global costmap picture from `/api/navigator/costmap/global.png` (only while the
  Costmap layer is on). Stops and landmarks come from the mission summary the page already holds. The path is drawn only
  while the navigator has a goal. The page only reads: the script sends no request that changes anything.
- **Roles and audit** (`auth.py`, `audit.py`, plan 27.1): a session has a role. The operator PIN gives `operator`; an
  optional second PIN (`REVIEWER_PIN_HASH`) gives `reviewer`, which is read only. `require_session` refuses any request
  other than GET, HEAD or OPTIONS from a reviewer with 403 `ROLE_FORBIDDEN`, so every route added later is covered
  without a per-route decision. Every changing request, accepted or refused, adds a line to `audit.jsonl` (role, client,
  session hash, route template, mission id, status, reason code; no body, no token).
- **Manual takeover** (`manual_drive.py`, plan 32-D): *Take over* is a Stop plus a state on the robot side. While it is
  on, the page's heartbeats set the wanted speeds and a 10 Hz timer in `robot_agent.py` publishes them to `/cmd_vel`,
  capped, with zero whenever the newest heartbeat is older than 0.5 s or the lidar shows something close. Nothing is
  published when no takeover is active, so Nav2 is not fought. Details: `manual_drive_design.md`.
- **Detection history:** the last 8 frames the model marked, with the box drawn, the verdict (label, status, score,
  similarity) as text, and a band colour from `detection_marks.py`.
- **Depth overlay:** `nav_view.depth_view` colours the latest depth frame (blue near, red far, 0.15 to 8 m, the limits
  `project_box` uses) and marks unusable depth magenta. The web bridge keeps only the latest depth message and draws it
  when `/depth.jpg` is asked for; the page asks once a second, only while the box is ticked and the tab is open. This
  route lives in the `application` container, so it needs that image rebuilt.
- **Keyboard:** Space held on the Mission tab is push to talk (ignored while typing or on a focused control); Escape is
  STOP from any tab, and also Cancel on the Navigator tab.
- **Goal parsing and posture:** a posture word in the goal ("sitting", "seated", "standing", "lying") is added to the
  query the robot sends to the model (`agent_goal.query_text`) and to the landmark name, so the identity rule for a
  seated person can apply.

## ROS package responsibilities

- `vlm_nav_msgs` (ament_cmake): VlmNavigate action and a GetReadiness service.
- `vlm_nav` (ament_cmake, Python package): action server, Ollama HTTP adapter, synchronized
  snapshot capture, box parsing, depth projection, goal preview, Nav2 client,
  cancellation and readiness diagnostics.
- `vlm_nav_web` (ament_cmake, Python package): browser assets, MJPEG stream, HTTP request
  validation, NDJSON feedback, status and cancellation endpoints.
- `vlm_nav_sim` (ament_cmake): warehouse world, differential-drive robot with
  RGB-D camera and lidar, bridge configuration, map and simulation launch.
- `vlm_nav_bringup` (ament_cmake, Python package): launch composition, Nav2 parameters, model
  and client configuration, `use_sim_time`, and the low-memory preset.
- `vlm_nav_demo` (ament_cmake, Python package): deterministic sensor fixtures and mock
  inference and Nav2 endpoints for integration tests, kept separate from the
  real Gazebo + VLM + Nav2 demonstration.

## Interfaces and coordinate conventions

ROS inputs:

- `/camera/color/image_raw`: sensor_msgs/Image, RGB frame.
- `/camera/aligned_depth/image_raw`: sensor_msgs/Image, depth registered to RGB.
  Support 32FC1 metres and 16UC1 millimetres explicitly.
- `/camera/color/camera_info`: sensor_msgs/CameraInfo for the RGB geometry.
- `/scan`, `/odom`, `/tf`, `/tf_static` and `/clock`: navigation and timing.

The simulator must deliver genuinely aligned RGB and depth. Renaming a raw depth
topic does not perform registration. The camera is co-located with the RGB
sensor, and the code validates matching dimensions and intrinsics.

TF ownership: AMCL publishes `map → odom`; simulation odometry publishes
`odom → base_footprint`; robot_state_publisher publishes `base_footprint →
base_link → camera frames`. Use an optical camera frame with the standard
camera-axis convention. Do not publish a second, competing `map → odom`
transform. Before starting Nav2, confirm that only AMCL publishes it, using
`ros2 topic info -v /tf` and `ros2 run tf2_tools view_frames`.

Application interfaces:

- `/vlm_navigate`: instruction goal; thinking, validating, navigating and
  terminal feedback; success or error result and the raw VLM response.
- `/vlm_nav/readiness`: model, camera, depth, calibration, TF, clock and Nav2
  readiness, with explicit reasons for unavailable components.
- `/vlm_nav/target_pose`: geometry_msgs/PoseStamped for inspection.
- `/navigate_to_pose`: the Nav2 action; the real goal handle is kept.
- Velocity output: the bridge must match the Twist or TwistStamped type that
  Jazzy Nav2 selects. Validate message types before enabling navigation.

HTTP routes: GET `/`, `/status`, `/video_feed`; POST `/infer`, `/cancel`. The web
bridge uses the readiness service rather than treating discovery of the action
server as proof that the whole application is ready.

VLM contract: image + explicit object instruction → one bounding box or a
not-found result. Qwen3-VL answers in pixels of the image that Ollama resizes
(sides become multiples of **32**, with a minimum pixel count for small frames),
so the adapter maps the answer back to the original RGB coordinates using
`model_size()`. Validate finite values, bounds, ordering and nonzero area.
Valid JSON does not prove that the box identifies the requested object.

## Request lifecycle

1. Reject empty instructions, and requests made while another goal is active.
2. Confirm model, clock, sensors, calibration, localization and Nav2 readiness.
3. Ensure the robot is stationary; capture a time-aligned RGB-D snapshot and
   the map/camera/base transforms at the snapshot timestamp.
4. Run inference in a worker so ROS callbacks stay responsive.
5. If the model reports `found:false`, turn to the next search heading; after
   local headings, visit a connected map viewpoint. Repeat from step 3 within
   the search budget. Otherwise validate the box and its coordinate convention,
   require full framing, and confirm identity with a cropped-image VLM call.
   Select a substantial connected foreground depth surface inside the box,
   since the centre may fall between chair or table legs; reject missing,
   inconsistent or implausible depth.
6. Back-project with the camera intrinsics, then transform with the captured
   TF. Place an approach goal on the map plane at a configurable stand-off
   distance, oriented toward the object.
7. Recheck robot displacement and localization after inference. If the scene or
   robot moved beyond the configured limits, reject and capture a fresh frame.
8. Submit the validated pose to Nav2. Forward distance remaining and the
   terminal action status to the browser. Nav2 plans around obstacles.
9. Cancel using the actual Nav2 goal handle and report the confirmed outcome.
   During inference, cancel the application request and discard its response;
   do not imply that the server computation necessarily stopped.

Use simulated time for sensor and TF geometry, and wall-clock time for HTTP
deadlines and process health. Bound sensor queues, feedback queues, HTTP
payloads and pending requests. Keep model inference single-flight, even after
cancellation.

## Inference choice and settings

Model: `qwen3-vl:4b-instruct`, served by Ollama 0.40.18. The compose file pulls it
on first start and creates the alias `vlm`, which is the name the code requests.
The model name is set by the `VLM_MODEL` variable (default `qwen3-vl:4b-instruct`).
On every start the alias is re-pointed at the configured model, so a stale
alias from an older model cannot remain in the shared volume.

Server settings (`compose.yaml`):

- `OLLAMA_NUM_PARALLEL=1`: one request at a time, so the memory cap holds.
- `OLLAMA_KEEP_ALIVE=-1`: keep the model loaded between requests.
- `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`: the f16 K/V cache
  produced degenerate output on CUDA with some Ollama 0.40.x builds. Keep this
  setting unless the new version is tested without it.
- The navigator resizes each frame to `image_width` (default 320 px wide,
  aspect ratio kept) before sending it. Smaller frames cost fewer visual tokens;
  check the box accuracy before raising the width.

Coordinate scale: Ollama resizes each image before the model sees it; the
`model_size()` factor used for Qwen3-VL is 32.
Confirm it on the container: send a few frames of different sizes and compare
the returned pixel extent with `model_size()`. The minimum-pixel constant has
not been measured for this model.

Device: the default runs on CPU. `bash scripts/runtime/workshop.sh start gpu` adds
`compose.gpu.yaml`, which reserves the NVIDIA GPU for the `inference`
service. The simulator is not moved to the GPU by this change. Check the
processor column with `ollama ps` during a request: `100% GPU` means the
model runs on the GPU.

Search and identity limits: the VLM answer is a hypothesis, not a measurement.
The navigator validates the box, depth and a second identity check before it
sends a goal. These checks reduce false positives but do not prove semantic
accuracy. Re-validate with unseen objects and scenes.

## Simulation design

Gazebo Harmonic is the documented pairing for ROS 2 Jazzy. The project uses the
full official TurtleBot 4 warehouse layout and map, a mobile robot with one
RGB-D camera and one lidar. Sensor rates: RGB-D about 2 Hz; scan about 5 Hz
with 180 rays. The Standard/Create3 robot geometry and calibrated OAK-D frames
are kept. Navigation uses one Gazebo differential-drive owner; hardware status
and docking are not emulated. Run without the Gazebo GUI or RViz by default, and
show the camera view in the browser.

Camera rendering needs a rendering backend. On GPU hosts the simulator uses the
GPU; on CPU hosts it uses software rendering, which is the heaviest CPU load.
The rendering cost is an acceptance gate.

Use AMCL on the provided map with an explicit initial pose, and a small Nav2
costmap with conservative speeds. AMCL uses `base_footprint`; the depth
transform uses the calibrated optical frame. Nav2 servers run as separate
processes so nested costmap configuration reaches each node. Regulated Pure
Pursuit rotates to heading and approaches at 0.2 m/s, with a 1.0 m object
stand-off. The TurtleBot 4 keeps its official wheel and caster geometry and
bounded drive acceleration. SLAM is outside the demo scope.

Patrol and search: from the spawn/home pose (-3, -1), the robot scans its
current location, then up to three connected, clearance-safe map viewpoints.
Each location has eight stop-and-look headings. Unknown map cells and narrow
passages excluded by the clearance mask are not searched. Nav2 stays the only
motion owner and may reject a viewpoint using its live costmaps. A new
stationary RGB-D frame is required after every movement. A valid `found:false`
response, or a detection clipped at the image boundary, advances the search;
malformed boxes and invalid depth abort the request. Search is bounded to 900
seconds, reserves both inference timeouts before each new view, and stays
cancellable. It is not exhaustive coverage.

## Memory budget and verification

Design allocations, not measured requirements:

- Inference (Ollama + Qwen3-VL): `INFERENCE_MEMORY`, default 6 GiB. Model
  weights live in the shared volume; GPU memory is separate and must be measured.
- Gazebo, rendering, bridge and robot state publisher: `SIMULATION_MEMORY`,
  default 1.5 GiB.
- Nav2, application nodes and web bridge: `APPLICATION_MEMORY`, default 2 GiB (measured peak about 1 GiB, 2026-12-13).
- OS, Docker overhead and one browser tab: about 1.75 GiB.

Container limits enforce a ceiling but do not show that the demo fits. An OOM
kill, sustained swapping or unusable simulation speed is a failed run. Model
page cache and shared memory count toward the budget.

Record host memory, per-container peak usage, swap activity, inference latency
and the simulation real-time factor during model loading, the first inference,
repeated requests, navigation, cancellation and restarts. Acceptance requires a
successful real VLM + Gazebo + Nav2 run within the memory budget, without
depending on swap.

## Deployment artifacts

```text
src/
  vlm_nav_msgs/
  vlm_nav/
  vlm_nav_web/
  vlm_nav_sim/
  vlm_nav_bringup/
  vlm_nav_demo/
docker/
  ros.Dockerfile
compose.yaml
compose.gpu.yaml
.env.example
scripts/
  workshop.sh
docs/architecture.md
README.md
```

Compose services:

- `inference`: Ollama 0.40.18 with the `vlm` alias for `VLM_MODEL`.
- `simulation`: headless Gazebo, AMCL and Nav2 in the simulation image.
- `application`: the navigator and web UI, started after `inference` is healthy.
- `external`: the application and inference connected to an existing RGB-D, TF and Nav2 stack.
- `mock`: deterministic wiring and action lifecycle checks, without a model.

Run `bash scripts/runtime/workshop.sh setup cpu|gpu` once to build the images and pull
the model, then `bash scripts/runtime/workshop.sh start cpu|gpu` for the demo. After
the model is downloaded, the runtime works offline.

## Acceptance sequence

1. Validate Qwen3-VL on representative rendered images: box coordinates, the
   resize factor and latency.
2. Prove the rendered RGB-D camera, advancing clock, sensor alignment, the TF
   chain and host memory in Gazebo.
3. Build the ROS interfaces and the snapshot and geometry pipeline; test the
   projection against known simulated object positions.
4. Prove that Nav2 reaches a manual goal and that cancellation works in the same
   world.
5. Integrate web requests, real VLM localization, geometry and Nav2.
6. Run several object goals and failure cases within the memory budget.

Success: the user requests a visible object; the VLM locates it; depth and TF
produce a valid approach pose; Nav2 moves the simulated robot near it; the UI
reports the actual result; cancellation works; memory stays within budget.
Mock-action success alone does not meet this criterion.

## Sources

- Qwen3-VL on Ollama: https://ollama.com/library/qwen3-vl
- Ollama releases: https://github.com/ollama/ollama/releases
- Ollama container image: https://hub.docker.com/r/ollama/ollama
- Jazzy/Gazebo pairing: https://gazebosim.org/docs/harmonic/ros_installation/
