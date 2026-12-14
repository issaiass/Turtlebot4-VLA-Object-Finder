# Architecture: ROS 2 VLM navigation on TurtleBot 4

This document follows the project architecture standard (Sections 1–11). It
describes the repository as it is. Items are labelled:

- **[source]** verified by reading the code or configuration in this repository;
- **[runtime]** observed on a running system (see [docs/validation.md](docs/validation.md));
- **[open]** unresolved or unmeasured, listed again in Section 9.

For the detailed interface rationale and the acceptance checks, see
[docs/architecture.md](docs/architecture.md). For measured results, see
[docs/validation.md](docs/validation.md). For the operator walkthrough, see
[README.md](README.md).

## Contents

1. [Project structure](#1-project-structure)
2. [High-level system diagram](#2-high-level-system-diagram)
3. [Core components](#3-core-components)
4. [Data stores](#4-data-stores)
5. [External integrations and APIs](#5-external-integrations--apis)
6. [Deployment and infrastructure](#6-deployment--infrastructure)
7. [Security considerations](#7-security-considerations)
8. [Development and testing environment](#8-development--testing-environment)
9. [Future considerations and open items](#9-future-considerations--roadmap)
10. [Project identification](#10-project-identification)
11. [Glossary](#11-glossary--acronyms)

---

## 1. Project structure

Annotated tree for the repository root. Paths are **[source]** verified.

```text
turtlebot4_vla_object_finder/
├── README.md                    # Operator quickstart: setup, run, verify, stop
├── ARCHITECTURE.md              # This document
├── compose.yaml                 # Compose services and profiles (mock, simulation, external)
├── compose.gpu.yaml             # Overlay that gives the inference service the NVIDIA GPU
├── .env.example                 # Template for runtime settings (copied to .env on setup)
├── .dockerignore / .gitignore
├── LICENSE, NOTICE              # Apache-2.0 and third-party attribution
├── docker/
│   ├── ros.Dockerfile           # Single ROS image: assets, colcon build, tests
│   └── entrypoint.sh            # Sources /opt/ros/jazzy and /ws/install before a command
├── scripts/                     # Host-side tooling, grouped by purpose
│   ├── lib/common.sh            # Shared shell helpers (device, Compose, errors); sourced only
│   ├── runtime/                 # Runs the demo, or is copied into the image
│   │   ├── workshop.sh          # Entry point: setup | start | stop
│   │   ├── run_demo.sh          # Starts the simulation with cpu or gpu inference
│   │   ├── open_sim_gui.sh      # Optional Gazebo GUI in a separate container
│   │   ├── make_certs.sh        # Creates the HTTPS certificate in certs/
│   │   ├── run_gateway.py       # Gateway entry point (copied into the image)
│   │   ├── verify_demo.py       # Real or mock end-to-end checks against the web API
│   │   ├── measure_resources.py # Container and host memory sampling (JSONL)
│   │   ├── check_placeholders.py
│   │   ├── prepare_tb4_assets.py    # Fetches and pins warehouse assets at image build
│   │   └── warehouse_assets.lock.json
│   ├── dev/                     # Developer tools, not used by the running demo
│   │   ├── lint.sh              # Lint gate: pyflakes, line length, call style
│   │   ├── check_call_style.py  # Named-argument rule, with call_style_baseline.txt
│   │   ├── setup_venv.sh        # Creates .venv and installs requirements-dev.txt
│   │   ├── requirements-dev.txt
│   │   ├── cleanup.sh           # Asks before removing each item
│   │   └── agent_mock_run.py    # Runs the agent against a model server
│   └── spikes/                  # One-off measurements that back the docs
│       ├── measure_image_factor.py  # Measures the VLM box convention (Phase 1 evidence)
│       └── spike_action_validity.py # Action validity check (Spike A)
├── docs/
│   ├── architecture.md          # Detailed design: interfaces, search, memory budget
│   ├── plan.md                  # Agreed plan, decisions, and open items
│   ├── validation.md            # Measured results and test boundaries
│   ├── media/web_ui.jpg         # Screenshot used in README (browser during a search)
│   └── figures/                 # Figure sources: architecture.dot → architecture.svg
└── src/                         # colcon workspace: one directory per ROS package
    ├── vlm_nav_msgs/            # ament_cmake: VlmNavigate action, GetReadiness service
    ├── vlm_nav/                 # ament_cmake (Python package): navigator, VLM adapter, search logic
    │   └── test/                # Unit tests (pytest), run with the package
    ├── vlm_nav_web/             # ament_cmake (Python package): Flask bridge and browser UI assets
    ├── vlm_nav_sim/             # ament_cmake: warehouse world, robot, bridge, maps
    ├── vlm_nav_bringup/         # ament_cmake (Python package): launch files, Nav2 and app configs
    └── vlm_nav_demo/            # ament_cmake (Python package): mock inference, fixtures, check_ros
```

Map of responsibilities to their location **[source]**:

| Responsibility | Where to find it |
| --- | --- |
| Package metadata and build | `src/*/package.xml`, `CMakeLists.txt` (ament_cmake with ament_cmake_python); no lock file for ROS dependencies (apt packages are pinned by the base image tag, `ros:jazzy-ros-base`). |
| Robot model | The official TurtleBot 4 Standard model, `turtlebot4.urdf`, which the image bakes into `share/vlm_nav_sim/urdf/` at build (made by `scripts/runtime/prepare_tb4_assets.py`). |
| Simulation world | The warehouse world from the TurtleBot 4 simulator (baked at build), plus target models in `worlds/targets/`. |
| Bridge (Gazebo ↔ ROS) | `src/vlm_nav_sim/config/bridge.yaml`. |
| Configuration and bringup | `src/vlm_nav_bringup/config/*.yaml` (`warehouse`, `low_memory`, `mock`, `nav2`), launch files in `launch/`. |
| Control and motion | Nav2 (controller, planner, behaviours, velocity smoother, collision monitor) started by `navigation.launch.py`. Simulated drive is owned by the Gazebo differential-drive plugin. |
| Application logic | `src/vlm_nav/vlm_nav/navigator.py` (action server, Nav2 client), `perception.py` (Ollama adapter, box parsing, depth projection), `search.py` (viewpoint and heading planning). |
| Web interface | `src/vlm_nav_web/vlm_nav_web/web_bridge.py` plus `web/templates/index.html` and `web/static/`. |
| Testing and fixtures | `src/vlm_nav/test/` (unit tests), `src/vlm_nav_demo/` (mock inference and fixture nodes), `scripts/runtime/verify_demo.py`. |

**Find a component from its entry point.** Start at `compose.yaml` (which
container runs which launch file), follow `command:` to a file in
`src/vlm_nav_bringup/launch/`, then follow `get_package_share_directory` to the
package that owns the node. Generated and installed files are not edited:
change the source under `src/`, then rebuild the image (Section 8).

**Figure sources.** `docs/figures/architecture.dot` renders to
`architecture.svg` with `dot -Tsvg docs/figures/architecture.dot -o docs/figures/architecture.svg`.
The README includes `docs/media/web_ui.jpg` and `docs/figures/architecture.svg`.

**Generated output (not committed).** colcon `build/`, `install/`, `log/`;
`models/`; `artifacts/` (resource measurements); `.env` (local copy of settings).
These are listed in `.gitignore`.

---

## 2. High-level system diagram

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

**Command path [source].** Operator → browser → `POST /infer` → web bridge →
`/vlm_navigate` action goal → navigator → VLM (HTTP) → validated pose → Nav2
`/navigate_to_pose` action → Nav2 controller → velocity commands → Gazebo via
`/cmd_vel`. The Nav2 controller, planner, behaviours and velocity smoother publish
to `cmd_vel_nav` through remaps in `navigation.launch.py`; the exact chain to
the simulator's `/cmd_vel` subscriber should be confirmed with `ros2 topic info -v /cmd_vel` **[open]**.

**Feedback path [source].** Gazebo → bridge → camera topics, odometry, TF,
clock → snapshot and readiness checks → action feedback → web events (NDJSON)
and `/status`.

**Command authority.** One command owner exists at a time: the navigator
accepts one `vlm_navigate` goal (single-flight), and Nav2 owns motion for that
goal. Cancellation uses the Nav2 goal handle, not only the application request.
In simulation the Gazebo differential-drive plugin is the only motion owner; no
Create 3 base controller is started.

**Stale input and loss of connectivity [source].** Sensor messages older than
`sensor_max_age` (2.0 s, `warehouse.yaml`) are rejected. A missing VLM endpoint
or timeout ends the request with an error; no goal is sent. The readiness service
(`/vlm_nav/readiness`) reports the missing component and reason.

**Boundaries by mode [source].**

| Mode | Time source | Robot | Inference | Command owner |
| --- | --- | --- | --- | --- |
| `mock` | wall clock | none (synthetic RGB-D, mock Nav2 action) | mock inference node | `vlm_nav_demo` |
| `simulation` (default) | `/clock` from Gazebo | Gazebo TurtleBot 4 warehouse | Ollama (CPU or GPU) | Nav2 → Gazebo |
| `external` | wall clock (`use_sim_time:=false`) | an existing ROS stack you provide | Ollama | the existing stack and Nav2 |

No physical robot path is documented or tested in this repository **[open]**.

---

## 3. Core components

| Component | Owner and entry point | Host / process | Dependencies | Inputs → outputs | Available when |
| --- | --- | --- | --- | --- | --- |
| Bringup and supervision | `vlm_nav_bringup` `launch/navigation.launch.py` (simulation), `app.launch.py`, `mock.launch.py` | application or mock container | Nav2, `vlm_nav` | launch arguments (`scene`, `web_port`, `use_sim_time`) → node set | Nav2 lifecycle nodes activate via `lifecycle_manager_navigation` (autostart) |
| Simulation and model | `vlm_nav_sim` `launch/sim.launch.py` | simulation container | Gazebo Harmonic, `ros_gz`, TurtleBot 4 packages | scene arg → world, robot, bridge, map | Gazebo world loaded and `/clock` bridged |
| Localisation | AMCL in `navigation.launch.py` | application container | `map_server` with the warehouse map | `/scan`, `/odom`, `/tf` → `map → odom` | initial pose set from `warehouse.yaml` home pose (−3, −1) |
| Navigator (task layer) | `vlm_nav/navigator.py` | application container | rclpy, `vlm_nav` search and perception modules | `/vlm_navigate` goal; RGB-D; `/map`; VLM HTTP → `/navigate_to_pose` goal, `/vlm_nav/target_pose` | readiness service reports all components ready |
| VLM adapter | `vlm_nav/perception.py` | application container | Ollama HTTP API (`/v1/chat/completions`) | image + instruction → box or not-found; `model_size()` maps back to camera pixels | `/v1/models` responds |
| Web bridge | `vlm_nav_web/web_bridge.py` | application container, port 8000 | Flask, `vlm_nav_msgs` | HTTP → action goal; camera → MJPEG; action feedback → NDJSON | HTTP `/status` responds |
| Inference server | `ollama/ollama:0.40.18` (compose service `inference`) | inference container, 127.0.0.1:8081 | model `qwen3-vl:4b-instruct` (alias `vlm`) in volume `vlm-workshop-ollama` | HTTP | `ollama ps` shows the `vlm` alias (healthcheck) |
| Mock backend | `vlm_nav_demo` `mock_inference`, `fixture` | mock container | none | synthetic images, deterministic detections, mock Nav2 action | mock launch |

### ROS graph contracts

Names are resolved for the default `ROS_DOMAIN_ID=77` and no remaps
(**[source]** from `navigator.py`, `web_bridge.py`, `bridge.yaml`). Runtime
introspection is **[open]** on this checkout; run the commands in Section 8.

| Endpoint | Type | Publisher / server → subscriber / client | QoS and timing | Semantics |
| --- | --- | --- | --- | --- |
| `/camera/color/image_raw` | `sensor_msgs/Image` | Gazebo bridge → navigator, web bridge | default QoS; RGB about 2 Hz (CPU setting) | RGB, frame from the camera optical frame |
| `/camera/aligned_depth/image_raw` | `sensor_msgs/Image` | Gazebo bridge → navigator | default; same rate | depth registered to RGB; 32FC1 metres or 16UC1 millimetres (checked explicitly) |
| `/camera/color/camera_info` | `sensor_msgs/CameraInfo` | Gazebo bridge → navigator | default | intrinsics; dimensions must match the depth image |
| `/scan` | `sensor_msgs/LaserScan` | Gazebo bridge → AMCL, Nav2 costmaps | about 5 Hz, 180 rays | lidar |
| `/odom` | `nav_msgs/Odometry` | Gazebo bridge → AMCL, navigator | default | odometry, `odom → base_footprint` |
| `/tf`, `/tf_static` | `tf2_msgs/TFMessage` | Gazebo odom bridge; robot_state_publisher; AMCL | default | see TF ownership below |
| `/clock` | `rosgraph_msgs/Clock` | Gazebo bridge | sim time | simulation time used by all Nav2 nodes |
| `/map` | `nav_msgs/OccupancyGrid` | `map_server` → navigator (search) | latched expected **[open]** | static map of the warehouse |
| `/cmd_vel` | `geometry_msgs/Twist` | Nav2 chain (`cmd_vel_nav`) → Gazebo bridge | not configured in code **[open]** | velocity command to the simulated drive |
| `/vlm_navigate` | action `VlmNavigate` (`src/vlm_nav_msgs/action/VlmNavigate.action`) | web bridge → navigator | feedback streamed | instruction goal; result carries success or error and the raw VLM response |
| `/vlm_nav/readiness` | service `GetReadiness` | navigator ← web bridge | on demand | model, camera, depth, calibration, TF, clock, Nav2 readiness with reasons |
| `/vlm_nav/target_pose` | `geometry_msgs/PoseStamped` | navigator → web bridge | 1-deep queue | proposed approach goal for inspection |
| `/navigate_to_pose` | Nav2 `NavigateToPose` action | navigator → `bt_navigator` | goal handle kept for cancel | approach goal on the map plane, `approach_distance` 1.0 m stand-off |

**Command semantics.** One `VlmNavigate` goal at a time. A second goal is
rejected while one is active. Cancel during inference discards the result when
the HTTP call returns (the server computation is not interrupted). Cancel during
motion uses the Nav2 goal handle and reports the confirmed terminal state.

**Frames and TF ownership [source].**

| Transform | Publisher | Note |
| --- | --- | --- |
| `map → odom` | AMCL | the only publisher allowed (check with `view_frames`) **[open]** |
| `odom → base_footprint` | simulation odometry bridge | Gazebo differential drive |
| `base_footprint → base_link → camera frames` | robot_state_publisher | camera uses the optical convention |

**Time.** Sensor and TF geometry use `/clock` (simulation time) when
`use_sim_time` is true. HTTP deadlines and process health use wall-clock time.
Mock mode and external mode run on wall-clock time.

### Robot-family considerations

| Robot family | Applicability to this project |
| --- | --- |
| Manipulator or gripper | Not applicable. No arm or gripper is present. |
| Legged system | Not applicable. |
| Aerial robot | Not applicable. |
| Ground, marine, or other mobile platform | **Applies.** Differential-drive TurtleBot 4 Standard with the Create 3 geometry and calibrated OAK-D camera. Kinematics, footprint and speed limits are in `nav2.yaml` and `warehouse.yaml`. Create 3 docking, battery, buttons, cliff/IR and wheel-drop status are omitted (documented in `docs/architecture.md`). |
| Mobile manipulator or other hybrid | Not applicable. |

---

## 4. Data stores

| Item | Location | Format | Producer → consumer | Retention and regeneration |
| --- | --- | --- | --- | --- |
| Runtime settings | `.env` (from `.env.example`) | `KEY=value` | operator → `compose.yaml` | Created by `workshop.sh setup`; edit and recreate the stack. |
| Application parameters | `src/vlm_nav_bringup/config/*.yaml` | ROS 2 parameter YAML | author → launch files → navigator, web bridge | Source-controlled. Rebuild the image after editing. |
| Nav2 parameters | `src/vlm_nav_bringup/config/nav2.yaml` | YAML | author → Nav2 nodes | Source-controlled. Rebuild the image after editing. |
| Warehouse map | The warehouse map from the TurtleBot 4 simulator, staged at build by `scripts/runtime/prepare_tb4_assets.py` | PGM + YAML | build → `map_server` | Regenerated by a rebuild; assets pinned in `scripts/runtime/warehouse_assets.lock.json` (checksums and versions). |
| Warehouse assets | baked into the image at `/opt/vlm-tb4-assets` and copied into `src/vlm_nav_sim` during build | SDF, meshes, URDF | Fuel/GitHub at build → Gazebo | Build-time download only; runtime does not fetch them. |
| Model weights | Docker volume `vlm-workshop-ollama` (external, shared by all workshop projects) | Ollama blobs | `ollama pull` → Ollama server | Survives `workshop.sh stop`. Deleting the volume removes the model for every project using it. Regenerate with `setup`. |
| Resource measurements | `artifacts/resources.jsonl` (default `--output`) | JSONL | `measure_resources.py` → operator | Not regenerated automatically; git-ignored. |
| ROS logs | container stdout (`docker compose logs`) | text | ROS nodes → Docker | Lost when containers are removed. |
| ROS bags | not used in this repository **[open]** | — | — | — |

---

## 5. External integrations / APIs

| Interface | Owner and version | Activation | Failure behaviour | Test double |
| --- | --- | --- | --- | --- |
| Ollama HTTP API (`/v1/chat/completions`, `/v1/models`) | Ollama 0.40.18, image pinned in `compose.yaml` | `VLM_MODEL` (default `qwen3-vl:4b-instruct`), alias `vlm` created at start | timeout (`inference_timeout` 120 s) or malformed JSON ends the request; no goal sent | `vlm_nav_demo` `mock_inference` |
| Nav2 action `navigate_to_pose` | ROS 2 Jazzy Nav2 (apt `ros-jazzy-navigation2`) | `navigation.launch.py` | goal rejected or aborted → request error | mock Nav2 action in `vlm_nav_demo` (mock mode) |
| Gazebo ↔ ROS bridge (`ros_gz_bridge`) | Gazebo Harmonic 8.x, `ros_gz` 1.0.x | `sim.launch.py` with `bridge.yaml` | missing topics show as not ready in `/vlm_nav/readiness` | recorded fixture in mock mode |
| TurtleBot 4 and Create 3 descriptions and simulator | apt `ros-jazzy-turtlebot4-simulator`, `ros-jazzy-irobot-create-nodes`; warehouse assets pinned by checksum | build time | build fails if a pinned checksum changes | none |
| External robot stack (`external` profile) | operator-provided | `docker compose --profile external up -d` | readiness reports missing topics, TF or lifecycle nodes | `mock` profile |
| Operator browser | HTTP on port 8000 (`WEB_PORT`) | `start` | UI shows status and reasons | `verify_demo.py` |

Compatibility is set by the pinned base image `ros:jazzy-ros-base` and the Ollama
image tag. There is no version negotiation between the web bridge and navigator
beyond the shared `.action` and `.srv` definitions in `vlm_nav_msgs`.

---

## 6. Deployment and infrastructure

**Supported targets [source] and [runtime].**

| Item | Supported | Verified |
| --- | --- | --- |
| Host OS | Linux with Docker Engine and Compose v2 | Ubuntu 24.04.4 LTS (`docs/validation.md`) [runtime] |
| CPU | x86-64 with AVX2 (Ollama requirement) | Intel Core i7-13650HX [runtime] |
| GPU (optional) | NVIDIA with Container Toolkit | RTX 4060 Laptop, driver 580.178.04 [runtime] |
| ROS | ROS 2 Jazzy in `ros:jazzy-ros-base` | rclpy 7.1.12 [runtime] |
| Middleware | Fast DDS (`rmw_fastrtps_cpp`) over UDP (`FASTDDS_BUILTIN_TRANSPORTS=UDPv4`) | [source] |
| Simulator | Gazebo Harmonic (`ros_gz`) with software rendering (`SOFTWARE_RENDERING=1`) | Gazebo Sim 8.15.0 [runtime] |
| Physical robot | not supported in this repository | — |

**Docker build graph [source].** One Dockerfile, `docker/ros.Dockerfile`, builds
`vlm-workshop-ros:local` from `ros:jazzy-ros-base`:

1. apt installs for Nav2, cv_bridge, Flask, OpenCV, Xvfb and Mesa, then
   TurtleBot 4 and Create 3 packages (two layers, to keep cache stability).
2. `prepare_tb4_assets.py` downloads the pinned warehouse resources into
   `/opt/vlm-tb4-assets` (uses a cache mount, `/root/.gz/fuel`).
3. `COPY src/` and `colcon build --executor sequential` (Release, `/usr/bin/python3`).
4. `entrypoint.sh` is copied and set as `ENTRYPOINT`; it sources the ROS and
   workspace setup files before any command, so `docker compose exec` must pass
   `/entrypoint.sh` explicitly.

The same image is used by the `mock`, `simulation`, `application` and `external`
services; `compose.yaml` sets the launch command for each.

**Container images, mounts, and volumes [source].**

- **Image** `vlm-workshop-ros:local`, built from `ros:jazzy-ros-base`. Layers: apt packages; warehouse
  asset preparation (`prepare_tb4_assets.py`, with a build cache at `/root/.gz/fuel`); `COPY src/`;
  `colcon build`; entrypoint and scripts. Used by the `mock`, `simulation`, `application`, and `external`
  services. The base tag is not pinned by digest.
- **Build context exclusions** (`.dockerignore`): `.git`, `build`, `install`, `log`, `models`,
  `artifacts`, Python caches, `.env`.
- **Entrypoint** (`docker/entrypoint.sh`) sources `/opt/ros/jazzy/setup.bash` and `/ws/install/setup.bash`.
  With `SOFTWARE_RENDERING=1` it runs the command under `xvfb-run`. `set -u` is not used because the
  ROS setup scripts read variables that may be unset. Use `/entrypoint.sh` before any `exec` command.
- **Mounts.** The compose services mount no host source tree, so code and configuration changes need an
  image rebuild. The only bind mounts are in the optional GUI helper (`scripts/runtime/open_sim_gui.sh`): the X11
  socket and the X authority file, both read-only, and the GUI configuration file.
- **Volumes.** `vlm-workshop-ollama` is external and shared by all workshop projects. The `inference`
  service mounts it at `/root/.ollama`. Deleting it deletes the models for every project that uses it.
- **Networking.** ROS and inference use host networking, so DDS discovery and the localhost ports work
  without port mapping. Ports are set by `WEB_PORT` and the inference address in `compose.yaml`.
- **Health.** `inference` is healthy when `ollama ps` lists the `vlm` alias. `application` is healthy when
  `/status` answers.
- **Limits.** Each service has a memory limit set in `.env`. OOM kills are failed runs.

**Composition [source].** `compose.yaml` defines services in profiles:

| Profile | Services | Purpose |
| --- | --- | --- |
| `mock` | `mock` | ROS wiring and web checks without Gazebo or a model |
| `simulation` | `inference`, `simulation`, `application` | real warehouse demo |
| `external` | `inference`, `external` | run against an existing ROS stack |

`network_mode: host` is used for all ROS services, so DDS discovery works
without port mapping. Ports 8000 (web) and 8081 (inference) bind to localhost.
Memory limits per service: inference `INFERENCE_MEMORY` (default 6 g),
simulation `SIMULATION_MEMORY` (default 1536m), application `APPLICATION_MEMORY`
(default 1g, which includes the depth costmap layer). The GPU overlay `compose.gpu.yaml` adds the NVIDIA device to
inference only.

**Supervision [source].** Every service sets `restart: unless-stopped`. Docker
restarts a crashed service and restarts services after a daemon or PC reboot. An
explicit `workshop.sh stop` (which runs `down`) removes the containers, so they do
not come back on their own. Restarting a service resets its ROS state: AMCL
localization returns to the configured initial pose, so readiness must be
re-checked before a goal is submitted.

**Readiness, defined by observed behaviour [source].**
- Container health: `GET /status` on the web port (compose healthcheck); inference
  healthy when `ollama ps` lists the `vlm` alias.
- Application ready: `/status` reports `ready`, `busy` and `stationary`; the
  readiness service lists missing components with reasons. A healthy container
  does not by itself mean that camera, TF, clock, localisation and Nav2 are ready.

**Startup order [source].** `workshop.sh setup` builds the image and starts
inference, which pulls the model and creates the `vlm` alias. `workshop.sh start`
runs `run_demo.sh`, which starts the simulation and application after the
inference service is healthy. Switching CPU ↔ GPU recreates only inference.

**Health and logs.** `docker compose --profile simulation logs`, `/status`,
`ollama ps` (processor column). Diagnostics are in the readiness service and
in `scripts/runtime/measure_resources.py` output.

**Rollback [open].** No release tagging or rollback procedure is defined in the
repository. A previous state can be restored by checking out a previous revision
and running `setup` again; the model volume is kept.

**Timing measurements.** No control loop with hard deadlines is defined.
Simulation real-time factor and inference latency are recorded in
[docs/validation.md](docs/validation.md) [runtime].

---

## 7. Security considerations

- **Trust boundaries [source].** The web UI, `/infer` and `/cancel` routes have
  no authentication. They bind to `127.0.0.1` by default (`web_bridge.py`,
  `WEB_PORT`), so access is limited to the local user. Do not expose port 8000
  on a network interface.
- **Inference.** The Ollama server binds to `127.0.0.1:8081` (`OLLAMA_HOST`) and
  has no authentication. Model weights are stored in a Docker volume.
- **ROS graph.** `ROS_DOMAIN_ID` (default 77) separates discovery only. It is not
  an access control. Any process on the host network that joins domain 77 can
  publish to `/cmd_vel` or send a `vlm_navigate` goal. Host networking exposes
  the ROS graph to the local machine. Use a unique domain ID for shared hosts.
- **Command authority.** Only the navigator sends goals to Nav2, and only Nav2
  publishes motion, in simulation. The `external` profile connects to an
  existing stack, so the operator must verify that stack's authority.
- **Simulation isolation [source].** Simulation publishes to the same DDS
  domain as the application. The `mock` and `simulation` profiles must not run at
  the same time (`run_demo.sh` checks this for the mock case).
- **Physical actuation.** Not applicable here: there is no physical-robot path in
  this repository **[open]**.
- **Credentials.** None are stored in the repository. `.env` holds ports and
  limits only. The warehouse asset downloads are pinned by checksum.

---

## 8. Development and testing environment

### 8.1 Prerequisites and build

Docker is the supported and reproducible path. Native ROS 2 Jazzy development is
supported for the packages, but Docker is the path that is verified.

```bash
# Repository root
cd turtlebot4_vla_object_finder

# Build the ROS image (also builds the colcon workspace inside it)
bash scripts/runtime/workshop.sh setup cpu     # or gpu; pulls the model as well
```

Native build (not the verified path):

```bash
source /opt/ros/jazzy/setup.bash
colcon build --executor sequential --cmake-args \
  -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE=/usr/bin/python3
source install/setup.bash
PYTHONPATH=src/vlm_nav /usr/bin/python3 -m pytest -q src/vlm_nav/test
```

**What the build creates.** colcon writes `build/`, `install/` and `log/`
at the workspace root. `install/` holds Python packages, launch files,
configuration (`share/<pkg>/config`), web assets (`share/vlm_nav_web/web`),
the action and service interface headers, and the generated message code.

**Sourcing.** Source the underlay first (`/opt/ros/jazzy/setup.bash`), then the
overlay (`install/setup.bash`). A new shell must source both, or the packages
are not found. The Docker entrypoint does this automatically.

### 8.2 Configuration and model checks (before runtime)

1. Confirm the launch file for the scene: `src/vlm_nav_bringup/launch/navigation.launch.py`
   selects the map and configuration from `scene` (`warehouse` default).
2. Confirm the VLM model is served: `docker compose --profile simulation exec inference ollama list`.
   The `vlm` alias must exist and point at `qwen3-vl:4b-instruct`.
3. Confirm the image-size factor used for box mapping: `FACTOR` in `src/vlm_nav/vlm_nav/perception.py`
   **[open]** (see Section 9).

### 8.3 Node and integration tests

Unit tests (run inside the image):

```bash
docker run --rm vlm-workshop-ros:local python3 -m pytest -q /ws/src/vlm_nav/test
```

Mock integration (no Gazebo, no model):

```bash
docker compose --profile mock build mock
docker compose --profile mock up -d mock
python3 scripts/runtime/verify_demo.py --mode mock
docker compose --profile mock down
```

Mock mode covers ROS and web wiring, concurrent-request rejection and cancel.
It does not test model accuracy or Gazebo motion.

Simulation (real VLM, Gazebo and Nav2):

```bash
bash scripts/runtime/workshop.sh start cpu     # or gpu
curl -fsS http://127.0.0.1:8000/status  # wait for ready: true, busy: false
python3 scripts/runtime/verify_demo.py --mode simulation --prompt 'go to the standing person'
bash scripts/runtime/workshop.sh stop
```

The README gives the search-branch checks (`--expect-search`) and the
readiness and TF checks (`ros2 run vlm_nav_demo check_ros`).

### 8.4 Introspection commands

Run these in the application container after the simulation is ready:

```bash
docker compose --profile simulation exec -T application /entrypoint.sh ros2 node list
docker compose --profile simulation exec -T application /entrypoint.sh ros2 topic info -v /camera/aligned_depth/image_raw
docker compose --profile simulation exec -T application /entrypoint.sh ros2 action info /navigate_to_pose
docker compose --profile simulation exec -T application /entrypoint.sh ros2 param get /vlm_navigator inference_url
docker compose --profile simulation exec -T application /entrypoint.sh ros2 run vlm_nav_demo check_ros
```

Expected results: all the ROS graph contracts in Section 3 appear, the
camera and depth topics report matching sizes, and the readiness check reports
ready. Expected output has not been recorded in this repository **[open]**.

### 8.5 Hardware tests

No hardware path exists in this repository. Simulation evidence applies only to
the simulated configuration **[open]**.

### 8.6 Simulation validation

**Claim under test.** In the Gazebo TurtleBot 4 warehouse, an instruction naming a visible target makes
the robot find it through the vision model and stop about 1 m in front of it, and the stack reports
ready before any motion. The claim is limited to simulation.

**Simulation contract [source].** Gazebo Harmonic runs the warehouse and a TurtleBot 4 Standard model
with an OAK-D RGB-D camera and an RPLIDAR. `/clock` is bridged from Gazebo, and one Gazebo
differential-drive plugin owns the drive and publishes odometry. Sensor rates are reduced for CPU use
(RGB-D about 2 Hz, lidar about 5 Hz). Create 3 docking, battery, and wheel-drop status are not emulated.
Rendering uses software in Xvfb, so no GPU device is needed for simulation.

**Smoke test before any regression run.**

1. `bash scripts/runtime/workshop.sh start cpu` (or `gpu`), then `curl -fsS http://127.0.0.1:8000/status`:
   the robot is ready, idle, and stationary.
2. `ros2 run vlm_nav_demo check_ros` inside the application container: RGB-D topics, advancing clock,
   and camera-to-map transform are present.
3. Confirm the robot is at home (−3, −1). Then `python3 scripts/runtime/verify_demo.py --mode simulation`.

**Reset.** `bash scripts/runtime/workshop.sh stop`, then `start`. The robot returns to the home pose and AMCL
restarts from the initial pose.

**Pass criteria in use.** `verify_demo.py` requires: a successful result, a `thinking` status, a
`navigating` status, and video frames. Search checks add `searching_navigation` and at least two camera
checks. The distance tolerance at the goal is not recorded in the repository **[open]**.

**Evidence, kept separate.**

| Level | What was run | Result | Where recorded |
|---|---|---|---|
| Static | Unit tests (`src/vlm_nav/test/`) | 26 passed, 1 failed (box-scale test, see section 9) | this run, 2026-11-26 |
| Mock | `verify_demo.py --mode mock` (ROS and web wiring) | Passed in earlier runs | `docs/validation.md` |
| Simulation | `verify_demo.py --mode simulation` with the real model | Passed on the recorded date and model | `docs/validation.md`, 2026-10-04 section |
| Model | `scripts/spikes/measure_image_factor.py` on the pinned container | Instruct tag returns 0–1000 coordinates (mean error 3.7 px). Default tag returned no content | `docs/validation.md`, 2026-11-26 section |
| Hardware | none | Not tested | — |

The simulation pass recorded on 2026-10-04 used the model that was current then. It does not show that
the current default tag works. Re-run the simulation check after the tag is changed.

**Isolation.** `mock` runs no simulator and sends no motion. `simulation` moves only the simulated robot
inside its own containers. `external` connects to a live ROS stack and can move a real robot; do not use
it without the project's operating procedure.

### 8.7 Lint, CI and known limitations

- No CI workflow is present in the repository **[open]**. The only checks are the
  pytest unit tests and the runtime scripts above.
- Limitations: the VLM can misidentify objects. Search covers a bounded set of
  viewpoints on a known map and does not guarantee coverage. CPU timings for the
  3B model are not measured (see [docs/validation.md](docs/validation.md)).

---

## 8.8 Agent layer (dynamic missions)

Status: implemented and unit-tested on the mock world. Robot runs: see the trial log in
`docs/validation.md` (2026-11-26). Each part below is listed with its source file.

| Part | File | Role |
|---|---|---|
| Action contract | `vlm_nav/agent_actions.py` | The model answers one JSON action; unknown or invalid actions are rejected with a reason code. |
| Goal | `vlm_nav/agent_goal.py` | Targets with optional attributes and a relation (`on`, `near`) to an earlier target; final actions after the search. Relations are checked by distance. |
| Loop | `vlm_nav/agent_loop.py` | Decide, validate, act, observe, correct, stop. Budgets: 40 steps, 40 minutes, 3 identical repeats, 2 corrections per step. `finish` is refused until every target and final action is done. |
| Memory | `vlm_nav/memory.py` | Landmarks in a JSON store (exact, used by the agent and the report). Photo memory in Qdrant is designed and tested with a fake embedder, but no run writes to it yet. Operator notes through Mem0 with `infer=False` are configured and not run. Planned: a SQLite run index (plan section 20) and photo and mission search (section 21). |
| Exploration | `vlm_nav/explore.py` | Frontiers first; when none remain on a known map, coverage of the free floor. Greedy and random strategies. |
| Depth tools | `vlm_nav/depth_tools.py` | Distance ahead, clearance of the strip ahead, nearest 3D objects, a size check before "found", and which side to look from when a nearer surface hides part of a candidate. The three tools are offered only when the envelope lists them (off by default). |
| 3D objects | `vlm_nav/objects3d.py` | Each confirmed sighting kept in the map frame with height and size; repeated sightings within 0.5 m are averaged. `GET /objects` on the agent bridge. |
| Flow, handoff, replay | `static/flow.js`, `mission.js`, `RunRecorder` event lists, `GET /api/replay` | Flow graph logic shared by the live view, the replay and the tests; an event list saved with each mission and served read-only for replay. |
| Run recording | `vlm_nav/run_recording.py` | One MCAP file per agent run with its SHA-256, written by `ros2 bag record`; indexed in the run index. |
| Robot executor | `vlm_nav/robot_agent.py` | Nav2 goals, four-heading scan at each viewpoint, depth back-projection and TF to the map frame. |
| Metrics | `vlm_nav/metrics.py` | Per-mission and per-batch figures from the loop's log. |
| Fault tests | `test/test_fault_injection.py` | Model down, garbage answers, timeouts, camera and map failures, blocked navigation, stop, budgets. |

Measured results:

- Real model on the mock world (`scripts/dev/agent_mock_run.py`, 3 runs): two objects found in 12 steps, one object in 8, absent object asks the operator after 26 steps.
- Robot in simulation (`--trials`): position error from 0.03 m to 0.56 m against the known chair position. The ten-trial gate is not yet met; see `docs/validation.md`.

Rules added on 2026-11-27 (all in code, each with a test):

- **Start look.** The robot checks its start position before its first move (the chair can be in view from home).
- **Four-to-eight headings.** Each look turns through eight headings, 45 degrees apart. Four missed a chair at the edge of view.
- **Lane sweep.** The coverage search sweeps the floor in lanes, starting from the lane nearest the robot.
- **Time budget.** 40 minutes per mission (raised from 20 to fit the sweep and the eight-heading looks).
- **Range.** A sighting farther than 4 m from the robot cannot become a landmark.
- **Complete box.** A detection that touches the image edge (a partly visible object) is not used.
- **Photo.** Each sighting is saved as a photo with its box; the landmark keeps the photo path and its SHA-256, and the mission report shows one page per landmark.
- **Confirmation.** On the robot, a landmark needs two agreeing sightings from places at least 1.5 m apart (within 0.8 m of each other). One wrong detection at 3 m was stored as the chair in a trial.
- **Retry.** A failed look is retried once at the same viewpoint.

Known limits:

- Attribute and relation accuracy (for example "sitting") is not measured on real frames yet.
- The model server returned HTTP 500 under load when its memory limit was 6 GB and then 8 GB. The limit is now 12 GB; recheck `OOMKilled` after long runs.
- A single detection can still be a different object at the same distance; the confirmation rule reduces this but does not remove it.
- Nav2 can leave `bt_navigator` inactive after a partial restart. A full `stop` and `start` returns the robot home and resets localization.

## 9. Future considerations / roadmap

| Open item | Affected contract | Impact | Review trigger |
| --- | --- | --- | --- |
| **Detection convention (measured 2026-11-26).** `perception.py` sets `FACTOR = 32`, and its test expects 28. The measurement found that the instruct tag returns 0–1000 normalized coordinates, and the default tag returns no content. The resize factor is therefore not the dominant effect. See `docs/validation.md`. | VLM box mapping (`model_size`, `parse_box`) | Wrong pixel mapping shifts the box and the depth sample, so a goal can be misplaced. | Verify on the container: send frames of several sizes and compare the returned extent with `model_size()`. Fix the comment or constant to match. |
| `/cmd_vel` chain not verified. | motion command path | unknown command owner at the bridge | runtime check with `ros2 topic info -v /cmd_vel` |
| `/map` durability and QoS not recorded | search and map use | search can fail silently without a map | runtime check |
| CPU timings for qwen3-vl:4b-instruct are not measured. | latency, search timeout (900 s) | the timeout may be too short on CPU | first CPU validation run |
| Memory budget uses design allocations, not measurements on a target PC with the OS and browser present. | memory limits | OOM on an 8 GB target | `measure_resources.py` on the target |
| Upstream: TurtleBot 4 Jazzy simulator and Nav2 versions are pinned by the base image tag and apt. | all simulation | upgrades can change topics or parameters | ROS distro upgrade, or apt package update |
| `external` profile has no documented acceptance test. | external integration | unverified | first run against a real stack |

No physical-robot roadmap is recorded.

---

## 10. Project identification

| Field | Record |
| --- | --- |
| Project and owner | TurtleBot 4 VLM object finder (ROS 2 workshop demo). Owner and maintainer: **[to be filled in]**. |
| Source baseline | Local checkout (not a git repository at review time). Revision: **[to be filled in]**. Date reviewed: 2026-11-25. |
| Provenance | Adapted from [metanav/VLM_ROS_2_Dragonwing_IQ-9075](https://github.com/metanav/VLM_ROS_2_Dragonwing_IQ-9075), Apache-2.0 (see `LICENSE`, `NOTICE`). |
| Deployment modes | Simulation (Gazebo, Docker), mock (no Gazebo), external (existing stack). No physical robot. |
| Evidence | Source references are in this document. Runtime results are in [docs/validation.md](docs/validation.md) for the recorded date and host. |

---

## 11. Glossary / acronyms

| Term | Meaning |
| --- | --- |
| ROS graph | Nodes and their topic, service and action connections. |
| URDF / Xacro / SDF | Robot and simulation description formats. SDF is the Gazebo format for worlds and models. |
| TF / tf2 | Time-indexed coordinate transforms and the tooling that distributes and queries them. |
| QoS / RMW | Quality of Service settings and the ROS middleware interface. |
| DDS | Data Distribution Service, the discovery and transport layer under ROS 2 (Fast DDS here). |
| Nav2 | ROS 2 navigation stack (planner, controller, behaviours, costmaps). |
| AMCL | Adaptive Monte Carlo Localization, which publishes `map → odom`. |
| VLM | Vision-language model. Here, Qwen3-VL 4B instruct through Ollama. |
| Ollama | Local model server with an HTTP API. |
| RGB-D | Colour image plus depth, here registered to the RGB frame. |
| Underlay / overlay | The installed ROS workspace (`/opt/ros/jazzy`) and the workspace built on top of it (`install/`). |
| HIL / SIL | Hardware-in-the-loop and software-in-the-loop validation. Not used in this repository. |
| Compose profile | A named group of services in `compose.yaml` started with `--profile`. |
