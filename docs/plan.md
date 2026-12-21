# Plan: agentic mission assistant with voice, reports, and LAN control

Status: proposed. No runtime behaviour has changed. This document is the only change in Phase 0.

## 1. Decisions

| Topic | Decision |
|---|---|
| Robot | TurtleBot 4 in the Gazebo warehouse simulation. The physical robot is out of scope until simulation tests pass. |
| Cloud | None. Inference runs locally through the Ollama and audio containers. No cloud API keys. |
| Vision and classification | Qwen3-VL, served by Ollama, classifies the objects in each photo. |
| Reasoning and planning | A local LLM served by Ollama turns the transcribed or typed mission into a plan. |
| Voice input | Browser microphone recorded with `MediaRecorder`, uploaded to the gateway over HTTPS, then sent to Whisper for transcription. Spanish and English. WebRTC was planned and not built (section 5). |
| Translation | The transcript is translated to English by the LLM before planning. |
| Spoken replies | Local text to speech (Piper) in the audio container. |
| Navigation | Dynamic waypoints. The agent builds them, each is checked, then sent to Nav2. |
| Access | LAN only, HTTPS with a local CA (mkcert), PIN login. Full control from a phone. |
| Reports | English PDF, built as photos are captured. Each page holds a photo and the VLM's classification. A final summary is added at the end. |
| Email | Gmail SMTP over TLS. Recipient stored in settings. Sent only after an explicit click, and logged. |
| First milestone | Mission and report flow in simulation. Voice follows once the mission works. |

## 2. Verified findings

- **Ollama works in the current pinned container.** The project runs Qwen3-VL in `ollama/ollama:0.40.18` today, as recorded in `docs/validation.md`.
- **Ollama has no verified audio input.** Its speech documentation covers text-to-speech output only ([Ollama speech docs](https://docs.ollama.com/capabilities/speech.md)). Audio-input models such as Qwen2.5-Omni are documented for llama.cpp, with audio described as experimental ([llama.cpp multimodal docs](https://mintlify.com/ggml-org/llama.cpp/inference/multimodal)). So audio goes to a separate container.
- **Version numbers to check.** The Ollama library says Qwen3-VL requires Ollama 0.12.7 or later ([Qwen3-VL on Ollama](https://ollama.com/library/qwen3-vl:235b-a22b-thinking)). The project's pin reads 0.40.18. Phase 1 records the real `ollama --version` output inside the container, so the document matches the software.
- **Qwen3-VL tool calls are unreliable in some reports.** An unofficial issue describes corrupted multi-turn tool-call prompts ([Ollama issue 14493](https://github.com/ollama/ollama/issues/14493)). Its current status is unknown. The plan therefore never trusts a model's tool call without the code-side checks in section 5.

## 3. Architecture

```text
Phone or PC browser ── HTTPS (mic clip upload) ── LAN, PIN login
        │
application (ROS image) ── web gateway · mission service · navigator (Nav2) · report and email
        │                      │
        │                      ├── inference (Ollama) ── vision model (Qwen3-VL) + reasoning LLM
        │                      │
        │                      └── audio ── Whisper (speech to text) · Piper (text to speech)
        │
simulation ── Gazebo TurtleBot 4 warehouse
```

Container responsibilities are in section 7. Every name and port in this diagram is a placeholder
defined in section 8.

## 4. Reasoning navigation

This is the core of the mission. The agent works in these steps, and each step is visible in
the flow view (section 12).

1. **Intake.** The operator speaks or types a mission, for example "check the aisles for the red
   chair and the green crate, then come home". Speech goes to the audio container for
   transcription. The transcript is the input text, with its language recorded.
2. **Translation and understanding.** The LLM translates the text to English if needed and
   extracts the goals, the constraints, and the objects to classify.
3. **Plan.** The LLM proposes an ordered list of **stops**. Each stop has a map pose, a reason,
   and the checks to run there. The proposal is shown to the operator, who approves or edits it.
4. **Waypoint check.** The code, not the model, validates every stop: inside the map bounds,
   not in unknown or occupied cells, at least `${WAYPOINT_CLEARANCE_M}` from walls, and reachable
   through Nav2 `ComputePathToPose` from the previous stop.
5. **Execution.** Validated stops are sent to Nav2 as a route, one stop at a time. At each stop
   the robot is stationary, then the agent runs the checks below.
6. **Per-stop checks.**
   - **Detect:** the VLM locates the target objects in the RGB image, as in the current navigator.
   - **Photo:** the RGB image with its boxes is saved, with the depth-based position.
   - **Classify:** the VLM assigns each detected object a label from the mission's label list and
     a verdict: `confirmed`, `unverified`, or `rejected`. Its output is a fixed JSON schema;
     anything else is recorded as a bad input (section 10).
7. **Report page.** The stop's photo, boxes, labels, and verdicts are written to the PDF at once,
   so the report grows during the mission.
8. **Replan or finish.** The LLM may propose extra stops if a check finds something unexpected,
   subject to the same validation and approval. When all stops are done, the robot returns home.
9. **Summary.** The LLM writes the English summary of all findings. The PDF is completed.
10. **Email.** The operator clicks Send. The recipient from settings is shown before sending.

### Dynamic waypoints

- The agent creates waypoints at runtime. They are never hard-coded in the mission.
- Each waypoint carries the stop id, the pose in the `map` frame, the reason, and its checks.
- Only validated waypoints reach Nav2. The navigator's single-goal action is extended to a
  route: a list of validated poses, executed in order, cancellable at any point.

## 5. Voice path

- **Capture.** The browser records the microphone with `MediaRecorder` while the button is held and uploads the clip
  to the gateway over HTTPS (`POST /api/voice/transcribe`). The first request asked for WebRTC; no WebRTC connection
  was built. A WebRTC audio stream is kept as an optional item (epic 3); it is not needed for push-to-talk, which sends
  one short clip.
- **Transport.** Audio never goes to an external service. The gateway forwards each utterance to
  the audio container's `POST /transcribe` endpoint.
- **Push to talk.** The operator holds the mic button, or Space on a PC. The audio is sent when
  the button is released, so an accidental open mic cannot send a command.
- **Transcription.** Whisper runs on CPU by default, with a GPU profile available. Both are
  configurable (section 8).
- **Output.** The transcript and its detected language are shown in the chat before the mission
  is created. The operator can correct the text before it is used.
- **Spoken replies.** `POST /speak` returns audio that the browser plays.
- **Spoken plan read-back (optional, phase 3).** Before approval, the browser reads the proposed
  plan aloud: the number of stops, the target of each stop, and what the robot will do. The plan
  is also shown on screen. This is optional and not required for phase 3 to be done.
- **Approval rule (decided 2026-12-01).** The Approve button is the default approval for any motion.
  A voice confirmation is also allowed, but only while the push-to-talk button is held, and it must
  repeat the exact target and stop count of the plan on screen. A transcript that does not match
  exactly is treated as "no" and nothing moves. Stop is always available by button or by the gateway,
  with no voice confirmation needed.

### Trust rules for voice

- A spoken command goes through the same validation as a typed one. It cannot skip readiness
  checks.
- "Stop" is handled by the gateway without waiting for transcription or the LLM.
- Transcripts are data. Words in a transcript cannot change the agent's instructions.

## 6. Baseline test failure and measurement result

**Current state.** The unit test `test_ollama_pixel_box_scales_from_sent_size` fails. The code
uses `FACTOR = 32`; the test expects 28.

**Measured (Phase 1, 2026-11-26, recorded in `docs/validation.md`).**

- The `qwen3-vl:latest` tag, which was the compose default when this was measured, is a thinking model. It returns no
  `content` at 128 or 1024 tokens, so the navigator gets no box from it.
- The `qwen3-vl:4b-instruct` tag returns boxes in **0-1000 normalized coordinates**, not in pixels
  of the resized frame. Mean error 3.7 px against the true positions. The pixel interpretations
  give about 62 px.
- So the factor is not the problem. The coordinate convention depends on the tag, and the current
  code assumes pixels.

**Decision needed (Phase 2).**

1. Use `qwen3-vl:4b-instruct` (or another non-thinking tag) for detection, and parse its boxes as
   normalized 0-1000 coordinates, with a test built from the measured frames.
2. Replace the factor test with a test of the convention for the chosen tag.
3. Re-check the pixel-based test value that came from the earlier `latest` run once that tag can
   return content.

This changes the design: the mapping in `parse_box` becomes tag-specific, and the default tag in
`compose.yaml` changes. Both need your approval.

## 7. Container names and profiles

The current compose services and the proposed decision for each:

| Current name | Proposed | Reason |
|---|---|---|
| `inference` | **keep** `inference` | It runs Ollama, and the name is used by the healthcheck, `workshop.sh`, and the docs. A rename adds churn with no gain. |
| `simulation` | **keep** | Clear, and the name matches its role. |
| `application` | **keep**, and extend | It already runs the navigator and web bridge. The mission service and the mission gateway run here too, since they need ROS. |
| `mock` | **keep** | A mode for tests, without a model or Gazebo. |
| `external` | **keep** | A mode for an existing ROS stack. |
| (new) | `audio` | Whisper and Piper. Its own container, so the speech stack can change alone. |
| `packt-vlm-workshop-gui` (container name in `scripts/lib/common.sh`) | **rename** to `vlm-workshop-gui` | "packt" is left over from another project and does not describe this one. Every script and doc that uses it changes together. |

**Profiles.** Compose profiles select a **mode**, not a device. The current modes are `mock`,
`simulation`, and `external`. The device is a separate choice:

- `cpu` is the default and needs no overlay.
- `gpu` adds `compose.gpu.yaml`, which gives the GPU to the `inference` and `audio` services.

So the commands stay as they are: `workshop.sh start cpu` or `workshop.sh start gpu`, with the
mode still selected by the profile. No new profile names are added for devices.

**Shared volume.** The volume `vlm-workshop-ollama` is shared by all workshop projects and keeps
its name.

## 8. Placeholders

Every configurable value is written as a placeholder in this plan and in the config templates.
The real value comes from `.env` or the settings page. Nothing secret is written here.

| Placeholder | Meaning | Where the value lives | Example (not real) |
|---|---|---|---|
| `${WEB_PORT}` | Gateway HTTPS port on the LAN | `.env` | `8443` |
| `${LAN_HOST}` | LAN address the gateway binds to | `.env` | `192.168.x.y` |
| `${TLS_CERT}` / `${TLS_KEY}` | self-signed certificate and key (made by `scripts/runtime/make_certs.sh`) | `.env` (paths) | `certs/lan.pem` |
| `${PIN_HASH}` | Hash of the operator PIN | `.env` or secret | not stored in plain text |
| `${SESSION_TTL_MIN}` | Login session length | `.env` | `30` |
| `${RATE_LIMIT_PER_MIN}` | Failed PIN attempts allowed per minute | `.env` | `5` |
| `${VLM_MODEL}` | Vision model tag (the code asks Ollama for the alias `vlm`) | `.env` | `qwen3-vl:4b-instruct` |
| `${REASONING_MODEL}` | Planning LLM tag | `.env` | chosen in Phase 2 |
| `${STT_MODEL}` | Whisper size | `.env` | `small` (CPU), `medium` (GPU) |
| `${STT_LANGUAGES}` | Languages accepted | `.env` | `en,es` |
| `${TTS_VOICE}` | Piper voice | `.env` | a voice name from Piper |
| `${WAYPOINT_CLEARANCE_M}` | Minimum distance from walls | `.env` | `0.45` |
| `${REPORT_RECIPIENT}` | Email recipient | settings page | set by the operator |
| `${GMAIL_ADDRESS}` | Sending account | `.env` or secret | set by the operator |
| `${GMAIL_APP_PASSWORD}` | Gmail app password | secret, never logged | set by the operator |
| `${MISSION_STORE}` | Folder for mission records | `.env` | `data/missions` |
| `${REPORT_DIR}` | Folder for PDFs and photos | `.env` | `data/reports` |
| `${RETENTION_DAYS}` | How long records are kept | `.env` | `30` |
| `${LOG_LEVEL}` | Logging detail | `.env` | `info` |

**Rules.** A placeholder without a value stops startup with a message that names it. Secrets are
read at runtime only. They are never printed, logged, or put in an image layer.

## 9. Mission concurrency

The existing bridge accepts one request at a time and answers a second with 409. With chat,
voice, and the agent all able to send requests, the rules are:

- **One active mission at a time.** A second mission is queued, with its position shown.
- **Commands run in this order:** `stop` (always runs at once), then a queued operator command,
  then the agent's next step.
- **`stop`** cancels the current Nav2 goal, cancels any pending inference, and sets the mission
  to `paused`. It does not discard the mission. Resuming asks the operator first.
- **Chat during a mission** is accepted and queued. It is not executed as a robot command until
  the agent reaches a safe point. The one exception is an operator correction that has been
  approved; see section 22.
- **Readiness** (localized, stationary, camera fresh) is checked before every motion.

## 10. Observability for bad inputs

Every input is recorded, so a rejected or misread input can be found and fixed. Inputs are
grouped by source:

- **Operator inputs:** typed text, spoken transcripts, PIN attempts, settings changes.
- **Model inputs and outputs:** prompts (without secrets), tool calls, classification JSON,
  waypoint proposals.
- **Sensor inputs:** image age, depth validity, TF freshness, localization state.
- **Outbound actions:** Nav2 goals, emails sent, PDFs written.

**Each record carries:** a trace id (one per mission), the source, a timestamp, a hash of the
input, the validation result, and a **reason code** from a fixed list. Examples:
`TRANSCRIPT_LOW_CONFIDENCE`, `TOOL_ARG_OUT_OF_BOUNDS`, `WAYPOINT_UNREACHABLE`,
`CLASSIFY_SCHEMA_INVALID`, `DEPTH_INVALID`, `IMAGE_STALE`, `PIN_RATE_LIMITED`.

**Where it shows:**
- A **Rejected inputs** panel in the web UI, grouped by reason code, with the input text (or
  its photo) and a link to the mission.
- Structured JSON logs (one record per line) under `${MISSION_STORE}`.
- A counter per reason code, on the metrics page.

**Privacy and retention:** audio is not stored by default. Only the transcript is kept, for
`${RETENTION_DAYS}` days. Photos are kept with the mission record. The PIN and the email password
are never logged.

**Debug bundle:** one click exports a mission's inputs, events, and validation results as a zip
file. This lets a bad input be reproduced in simulation, and then added to the regression tests
(Phase 9).

## 11. Phases

| Phase | Work | Done when |
|---|---|---|
| **0. Plan** | This document. | Reviewed. |
| **1. Baseline and measurement** | Run the existing tests and simulation unchanged. Record `ollama --version` and Qwen3-VL output in the pinned container. Measure how the model scales boxes (section 6). Record results in `docs/validation.md`. | Baseline recorded. Coordinate convention per tag measured (done, 2026-11-26). |
| **2. Mission core and reasoning** | Mission schema and state machine. Tools `plan_route`, `navigate_to`, `detect`, `photo`, `classify`, `stop`, `go_home`, `report`. Route execution through Nav2. Reasoning LLM chosen and checked against the tool-call tests. Event schema defined. | Mock mission runs every state. A simulated mission completes with a PDF and a summary. |
| **3. Audio container and voice capture** | `audio` service with Whisper and Piper, CPU and GPU profiles. Browser capture and push to talk. Spanish and English tested. VRAM and latency measured with the reasoning model loaded. Optional: spoken plan read-back before approval, with the button as the only approval (section 5). | A spoken Spanish command gives the same mission as typed text. Latency and VRAM recorded. |
| **4. Waypoint validation and approval** | LLM proposes stops. Code checks each one (section 4). Operator approves or edits. | An invalid stop is rejected with its reason code. |
| **5. Security** | PIN with HttpOnly session cookie, rate limit, HTTPS on the LAN, explicit bind to `${LAN_HOST}`, `stop` always available. | Wrong PIN rejected and rate-limited. Plain HTTP refused for non-local access. |
| **6. Web UI and flow view** | Phone-first layout: PIN, live camera, map with stops and findings, chat, push to talk, flow view, settings, dark and light themes. | Full control works on a phone at phone width. |
| **7. Reports and email** | PDF built per stop, summary at the end, settings for the recipient, Gmail SMTP over TLS with the app password from a secret. Send only after a click, logged. | PDF generated. Test email received after one click. |
| **8. Containers and docs** | `audio` service and profiles, placeholders wired, health checks, GUI rename, README and ARCHITECTURE updated to Section 8. | `docker compose config` passes for every mode and device. Clean checkout starts. |
| **9. Observability and verification** | Reason codes, Rejected inputs panel, debug bundle, unit tests, mock and simulation runs, phone and second-PC tests on the LAN. | Results recorded separately for each mode. Each rejected input type has a regression test. |
| **10. Depth camera upgrade** (decided 2026-12-01, section 18) | Depth-based Nav2 obstacle layer as a C++ costmap plugin with gtest tests. Detections stored as 3D map objects. Measured depth accuracy. Depth as an agent tool, next-best-view, and depth-based verification of "found". Real-camera bag replay. | Plugin tested in simulation and on a recorded bag. Depth error table recorded in `docs/validation.md`. |
| **11. Reproducible benchmark and CI** (decided 2026-12-01, section 18) | Versioned benchmark scenarios, headless Gazebo trials writing JSON, and a CI workflow running lint, unit tests, and the benchmark. | CI passes on a clean checkout. README results match the latest CI artifact. |

Sections 20 to 34 hold the proposed and decided work that is not yet in this table.

## 12. Agent flow view (web)

The operator sees the agent's workflow as a live diagram: what it is doing, what it did, and why.
In the tabbed page (section 24), the flow view is part of the Mission tab.

- **Flow graph.** Each step of section 4 is a node: `intake → translate → plan → approve →
  checks at stop → report → summary → email`. The current node pulses. A completed node is
  filled, a pending one is outlined, and a failed or waiting node uses a distinct shape as well
  as colour.
- **Stops.** Each stop is a card with its pose, its reason, its photo with boxes, its labels
  and verdicts, and the time taken.
- **Decisions.** One line per decision with its reason, for example "route ordered by distance,
  4 stops" or "classification unverified: below threshold". The reason comes from the code or a
  short structured field from the model. Raw model reasoning is **not** shown.
- **Handoff.** When the agent waits for the operator (approve a route, confirm an email), the
  node shows "waiting for you" with Approve and Deny.
- **Feed.** The mission service emits `mission.state`, `agent.decision`, `tool.call`,
  `tool.result`, and `handoff.request` events, over the same NDJSON stream as today. Each event
  has a mission id, a sequence number, and a timestamp, so a reconnect resumes without duplicates.
- **Replay.** A stored mission can be opened and stepped through with the same graph.
- **Presentation.** The graph sits beside the chat on desktop and becomes a tab on a phone. It
  has a text equivalent for screen readers, supports keyboard navigation, and respects reduced
  motion. It is drawn in SVG with no external CDN, so it works without internet.

**Acceptance:** an event appears within 200 ms on the LAN. A reconnect shows no duplicate or
missing step. A replay matches the live event list exactly. The view is usable on a phone, with
the handoff buttons reachable by thumb.

## 13. Safety and security rules

- Voice and chat pass through the same validation as the buttons.
- `stop` is handled in the gateway and never waits for a model.
- Tool calls use typed arguments. Anything not on the list is rejected and recorded.
- Scene text and operator text are data. They cannot change the agent's instructions.
- Every waypoint is checked in code before any motion (section 4).
- Email is sent only after a click that shows the recipient and the attachments.
- PDF hashes show that a photo has not changed since capture. They do not prove the report is
  authentic. A signature with a key would be needed for that, and it is not in this plan.
- Secrets live in `.env` or a secret store, are read at runtime, and are never logged or baked
  into an image.
- **Every new route needs the PIN session and the rate limit.** This covers the correction route
  (section 22), `/api/navigator/*` (section 24), `/api/map/*` (section 25), and `/photos`
  (section 21).
- **The navigator page on port 8000 is bound to localhost.** It is reached from the LAN only
  through the gateway, behind the PIN.
- **No route sends a robot command without approval.** A correction is a proposal until the
  operator approves it (section 22).
- **The Foxglove bridge is off by default and is not exposed on the LAN** (section 26).
- **Acceptance test:** a LAN client without the PIN gets 401 on every new route.
- **Role check (section 27.1):** approve, stop, correction, and manual-drive routes need the operator
  role; a reviewer session gets 403 on them.

## 14. Risks

- **Latency.** CPU speech and VLM calls are slow. Measured per stage; the UI shows progress.
- **Model switching.** Loading two models on an 8 GB GPU adds delay. Measured in Phase 3.
- **Tool-call reliability.** Mitigated by typed validation and the reason codes in section 10.
- **Version numbers.** Section 2. Changing the pinned Ollama version changes validated behaviour,
  so it needs approval.
- **Privacy.** The report contains photos. The recipient is shown before sending.

## 15. Open questions

Answered 2026-11-27/28:

1. Non-thinking tag and normalised coordinates: approved (section 6).
2. Reasoning model: approved as a separate model; the tag is chosen in Phase 2.
3. GUI container name: `vlm-workshop-gui` (done).
4. Gmail account: the current user's personal account, used from the current session.
5. Simulation: keep running until the user closes it.

## 16. Code quality gate (decided 2026-11-27)

- **Lint gate:** `bash scripts/dev/lint.sh` runs pyflakes (errors and unused names), pycodestyle (lines over 120 columns), and the call-style rule. It must pass before a change is merged.
- **Call-style rule:** in a call with two or more arguments, name any argument that is a literal `True`, `False`, `None`, or number. `f(text)` is not flagged. The check is `scripts/dev/check_call_style.py`. Existing violations are kept in `scripts/dev/call_style_baseline.txt`, so only new ones fail; refresh the baseline only when the change is intended (`--update`).
- **Two robot executors, kept for now:** `ros_executor.py` runs the fixed-route missions (planning, path checks, navigation, photos); `robot_agent.py` runs the agent. Both create ROS nodes, so they must not run in the same process until they share one node. Merging them is a separate task.

## 17. Status as of 2026-12-01

Sections 20 to 34 are not in the table below. Their status is in each section.

This table replaces the 2026-11-28 snapshot. The dated log in section 17 holds the evidence for each row.

| Phase | Status | Evidence |
|---|---|---|
| 1 Baseline and measurement | Done | Log 2026-11-26 |
| 2 Mission core and reasoning | Done for simulation: simulated route completes with a PDF (4 pages, 2 photos); report emailed after approval | Log 2026-11-28 |
| 2.3 Agent through the gateway | Done (closed 2026-11-28): agent runs via `agent_bridge` on port 8091, live red-chair run 0.3 m from true position | Epic 2.3 closed |
| 3 Audio | Done in simulation (2026-12-14, [voice_e2e.md](voice_e2e.md)): Spanish and English end to end (40 clips, language right 40 of 40, word error 0 to 5.4%), through the gateway (20 of 20), browser capture with a fake microphone exact in both languages, GPU memory 5.5 GiB of 12 with the vision model and speech together (vision 0.22 to 0.37 s, speech 0.12 to 0.20 s). The owner reported on 2026-12-14 that the voice steps worked on a phone (no details recorded). Not tested: real Spanish speech with a measured transcript. **WebRTC was not built**: capture is `MediaRecorder` plus an HTTPS upload (section 5); a WebRTC stream is an optional item, not planned now | Log 2026-12-14 |
| 4 Waypoint validation | Done | Section 4 |
| 4.2 Perception accuracy | Done in simulation (2026-12-14). Precision 1.00, recall 0.55 on the real labelled frames (0.64 before the complete-box rule). Relation accuracy measured ([relation_accuracy.md](relation_accuracy.md)): left or right 84%, nearer or farther 77%, so relations come from depth and boxes, not the model. Partly hidden chairs: a second look at refused candidates was tried and **not adopted** (recall unchanged, one decoy accepted); recall stays 0.55 ([synthetic_occlusion.md](synthetic_occlusion.md)) | Log 2026-12-14 |
| 5 Security | Done: PIN, HttpOnly cookie, rate limit, HTTPS on the LAN, plain-HTTP refusal tested (2026-11-29) | Log 2026-11-29 |
| 6 Web UI | Done in simulation (2026-12-14, [flow_view.md](flow_view.md)): phone-width layout, agent step cards, rejected-inputs panel, settings panel (2026-11-29); flow graph with node shapes as well as colour, handoff strip with Approve and Deny, replay of stored missions that matches the live list. Checked on a mock robot and on a real simulator mission; the owner reported on 2026-12-14 that it worked on a phone (details not recorded) | Log 2026-12-14 |
| 7 Reports and email | Done: PDF built per stop with summary; sent once after approval | Log 2026-11-26 and 2026-11-28 |
| 8 Containers and docs | Done: clean-checkout test passed and lint tools added (2026-11-29) | Log 2026-11-29 |
| 9 Observability | Done for reason codes and the rejected-inputs panel. All five reason codes are wired and tested (2026-11-28). Second-PC LAN check passed (2026-12-08, `lan_check.py`). Phone test on the LAN done 2026-12-14: the owner reported that everything worked (no device, browser or timings recorded) | Log 2026-11-28 |
| SLAM in simulation (the log calls it "epic 5.3"; it is not a security task) | Fixed 2026-12-06: `scan_queue_size: 20` in `slam.yaml`. With the default queue (1) the map had 0 known cells after a 1.7 m move; with 20 it had 9176 | Log 2026-11-29 and 2026-12-06 |
| AMCL stall with `base_footprint` (2026-12-10) | Fixed 2026-12-10: AMCL's base frame was `base_footprint`, which this robot's TF tree does not have, so AMCL stopped publishing while the robot moved. Now `base_link`. A stall now shows as a localization fault ([localization_health.md](localization_health.md)) | Log 2026-12-10 |
| Second chair layout (-1, 4.5) | Fixed in the sim: 5 of 5 (first layout 4 of 5) | Log 2026-12-01 |
| Decoy (yellow box) | Checked 2026-12-06: 6 of 6 live-path trials (3 yellow box, 3 red chair, second layout) within 0.5 m, no identity error. The original geometry (chair about 11 m away) was not reproduced | Log 2026-11-29 |

Simulation results on 2026-11-28 (warehouse, GPU inference, full restart before each run):
- `verify_demo` simulation: blue barrel passes; red chair (about 11 m) passes after the direct path steps closer (3 m steps, up to 3).
- Agent trial (`robot_agent`, red chair, `--trials 1`): done, position error 0.288 m, 497 s.
- Exploration on a partly mapped warehouse (offline, 0.12 m cells, east half unknown): both greedy and random reveal 100% of the eastern floor in 137–158 viewpoints. Simplifications: no occlusion, straight-line travel.

### Epic 2.3 closed (2026-11-28): agent through the gateway

- The agent runs in the application container as `agent_bridge` (a second process-side HTTP surface on
  127.0.0.1:8091). The gateway is the only client; every call needs the shared token `AGENT_TOKEN`
  (in `.env`, never printed). Unauthenticated calls get 401. Stop reaches the robot without waiting for a goal.
- The gateway's stop route reports `agent_stop: sent | unreachable`.
- Fixes made while closing it: zone-named targets become zone steps; a zone named as a landmark is a zone
  step; the goal prompt has one worked example (without it the 4B model returned empty targets); robot-side
  errors return HTTP 500 with the cause (not 400); no sighting for unusable depth; an agent crash pauses the
  mission and is logged (it used to leave the mission "running").
- Live run (warehouse, red chair, "find the red chair and come home"): done. Red chair seen at (7.8, -1.6),
  about 0.3 m from its true position (8, -2). Route: home, search, found, stored, home, finished.
- Limit: a goal the 4B model cannot read is refused with a reason code, not guessed.

### 2026-11-28 status update

- Reason codes: all five wired and tested (DEPTH_INVALID, IMAGE_STALE, TASK_NAVIGATION_FAILED,
  TASK_ROTATION_FAILED, TASK_RELATION_AMBIGUOUS). Every coded rejection reaches the journal.
- Agent lock released when an agent mission finishes.
- Agent bridge moved to port 8091 (the audio service uses 8090).
- Speech model (faster-whisper small) downloaded to the `vlm-workshop-whisper` volume; the audio service reports healthy.
- Trial set through the gateway: 0 of 5 within 0.5 m (see validation.md). Open: false identification of
  the red chair near the yellow box. Not fixed.

- Option 2 (close-range storing, approach to confirm far sightings) added. Gateway trial set: 4 of 5 within
  0.5 m; trial 3 at 0.51 m. Trials 2 to 5 did not search (they start next to the chair). A fair set starts each
  trial from home; to be run next.
- 2026-11-28: partly-hidden rule (threshold 0.2) and real-frame fixtures added. Fair trial set from home: 5 of 5 within
  0.5 m (0.32 to 0.42 m). The agent's identity gap on this path is closed for this set; repeat in a later session.
- 2026-11-28: packages moved from setup.py/setup.cfg (ament_python) to CMakeLists.txt (ament_cmake with
  ament_cmake_python). Console scripts became files in each package's scripts/ folder, so `ros2 run` names are unchanged.
  Verified by the image build and the start checks (see validation log).
- 2026-11-28: agent PDF report built on finish (Epic 2.3 / 3.2); photos shared with the gateway through the agent-photos volume.
- 2026-11-28: voice route `/api/voice/transcribe` and push-to-talk button added; speech service in the demo start.
- 2026-11-28: speech output (Piper) in the audio service, verified by round trip. Not yet in the page or gateway.
- 2026-11-28: "come home" phrasing works with the 4B planning model; a larger model was tested and gave no gain. Kept the 4B model.
- 2026-11-29: epic 5.3 not complete. SLAM does not process scans in the simulation (cause open); explorer min-distance fix added; stack back in normal mode.
- 2026-11-29: warehouse regression set after the explorer change: 4 of 5 within 0.5 m; trial 5 is the decoy (yellow box) again.
- 2026-11-29: settings panel added to the web page (epic 8.4), tested in the browser.
- 2026-11-29: plain-HTTP refusal tested (epic 8.5): live and in the launcher.
- 2026-11-29: clean-checkout test passed (epic 9.6). Lint tools added to the dev requirements.
- 2026-11-29: speech output in the web page (Read latest aloud); voice noise varies the synthesis between runs (open).
- 2026-11-29: decisions applied (explorer rule kept, 8B model removed, fixed voice setting). Identity run 5 of 5; clean frames saved for the next decoy.
- 2026-11-29: attribute accuracy on labelled frames (epic 4.2): precision 1.00, recall 0.64 (partly hidden chairs missed). Relation accuracy not measured on perception.
- 2026-11-29: second chair layout (-1, 4.5): first trial not found (search did not see the chair); open.
- 2026-11-29: closer look after a partly hidden sighting added; second layout still not found (trial 1). Open.
- 2026-12-01: far sightings (4 to 8 m) are now approached on the live path; second layout 5 of 5, first layout 4 of 5 (docs/validation.md).
- 2026-12-01: plan review. Epics 10 (depth camera upgrade) and 11 (benchmark and CI) added as committed (section 18), with phases 10 and 11 in section 11. Optional candidates listed in section 19, not committed. No work on these epics has started.
- 2026-12-01: optional spoken plan read-back and spoken confirmation added to section 5 (phase 3). The Approve button stays the only approval for motion. Not started.
- 2026-12-01: SQLite run index proposed as optional section 20 (tasks 20.1–20.9), with defaults: existing missions volume, recording from the next run, placed under epic 11. Not started.
- 2026-12-01: photo and mission search proposed as optional section 21 (phases A–E), with defaults: query set drafted from labelled frames; `/photos` page optional. Not started.
- 2026-12-01: decisions recorded. Mid-run correction: typed first, section 22 (decided, not started). Voice approval: push-to-talk only, button by default (section 5). Depth work keeps the OAK-D camera (task 10.5). Benchmark: full runs on the local GPU machine, smoke subset in CI (task 11.5). `/photos` is in scope behind the gateway PIN (section 21). Real hardware stays optional (section 19).
- 2026-12-01: image rebuilt and stack recreated with the back-out rule and benchmark files. Box-spot repeats with exclusive access: 3 of 3 reached the spot and home (no back-out was needed, so it is not shown to clear the spot). Benchmark preflight passed; smoke trial blue-barrel-near: 0 of 1 (budget, 1403 s, first look from home saw no target). The runner now saves each trial's decision log beside the result; a rerun is needed to see why the first look missed the barrel. Task 11.2 stays partly done. See docs/validation.md.
- 2026-12-01: box-spot test and benchmark smoke found invalid: a second Nav2 client (another session's gateway trial loop) cancelled their goals, and each failure triggered a 1 m back-out. Loop stopped, robot stopped, container code restored to the image. Source changes (not deployed): back-out only after a stuck start, at most once per mission; clear-side escape; benchmark preflight (NAV2_BUSY, LOCALIZATION_UNCERTAIN). Next: rebuild the image, repeat the box-spot test three times, then the smoke trial. Planned follow-up: one motion owner for all Nav2 goals (S2, not yet a task). See docs/validation.md.
- 2026-12-01: benchmark tasks run in order (section 18, epic 11). 11.1 done (`benchmark/scenarios.yaml`). 11.2 runner written; smoke trial on blue-barrel-near aborted by the fair-start rule (robot not home after back-out; the known pocket and back-out issue, reliability step 1). The smoke record is `artifacts/benchmark/benchmark-smoke.json`, and it is not a baseline. 11.3 CI file written, not run on GitHub. 11.4 renderer written and checked. 11.5 (full local run) waits for step 1. The runner was copied into the running container for the smoke run; a rebuilt image is needed before a reproducible run.
- 2026-12-01: approvals recorded. Section 20 and section 23 are decided (they were optional); sections 30 to 34 are approved; the delivery order is section 35, with the benchmark (epic 11) second.
- 2026-12-01: plan consistency pass. Task IDs in sections 21 to 34 now carry their section number (for example `27-R.1`), because 33 IDs were used in more than one section. Cross-references updated. Section 24 "phases" renamed to "stages" so they do not clash with the project phases in section 11. Pointers in sections 11, 17, and 19 now cover sections 20 to 34. Added 27-S.3 (safety monitor from 28-G.4), a role-check rule in section 13, and a note that 32.3 applies to the Foxglove teleop panel because no browser manual drive exists. Earlier log lines keep their original task IDs.
- 2026-12-01: perception practices added as section 34 (items 1, 3, 5, 7 planned; 2, 4, 6, 8 later options). Not started.
- 2026-12-01: localization practices added as section 33 (items 1, 3, 6 planned; 2, 4, 5, 7 later options). Not started.
- 2026-12-01: robot control practices added as section 32 (items 1, 5, 6 planned; 2, 3, 4, 7 later options). Not started.
- 2026-12-01: path planning practices added as section 31 (items 1, 2, 5 planned; 3, 4, 6, 7 later options). Not started.
- 2026-12-01: navigation practices added as section 30 (items 1 to 4 planned; 5 and 6 later options; 7 in the benchmark). Not started.
- 2026-12-01: persistent semantic map, MCAP recording, sim-to-hardware test record, and edge-inference measurement approved and added as section 29. Not started.
- 2026-12-01: agent path hardening added as section 28 (goal-only approval default, per-action approval option, envelope enforced at start, per-search limit in code). Not started.
- 2026-12-01: web-for-robotics practices added as section 27 (roles and audit, tracing, safety documentation, signed updates, privacy, accessibility). Not started.
- 2026-12-01: plan contradictions fixed (sections 9, 11, 12, 17, 19, 25) and security rules for the new routes added to section 13. Foxglove reviewer layout added as section 26. Not started.
- 2026-12-01: Nav2 map view added as section 25 (read-only, Mission tab; RViz stays a developer tool; Foxglove optional). Not started.
- 2026-12-01: single tabbed operator page added as section 24 (decided: gateway proxy with PIN, Mission default; phase 1 first). Not started.
- 2026-12-01: section 20 gains the write order (20.10) and a rebuild command that regenerates the index from the files (20.11). Not started.
- 2026-12-01: journal rows and position view proposed as optional section 23 (tasks J.1–J.5, P.1–P.4). Meaning-based text search is recorded as a later option, not planned. Not started.
- 2026-12-01: section 17 status table rewritten from the log. Corrected: reason codes (all five wired, 2026-11-28), plain-HTTP refusal, settings panel, clean-checkout test (done, 2026-11-29). The SLAM item from the log's "epic 5.3" is listed by name, since it is not a security task.
- 2026-12-02: port 8000 page rebuilt as a navigation dashboard with a Nav2 view and scored detection marks (not section 25, which is the gateway Mission tab). Dashboard server load cut to 5–9% of a core. `scripts/runtime/benchmark_live.py` added (gateway path). blue-barrel-near smoke: failed, then passed after two agent-path detection fixes (377 s, 0.25 m, one trial). See docs/validation.md.
- 2026-12-02: full live-path benchmark: 12 of 18 passed (cardboard-box-centre 0 of 3, green-crate-remote 0 of 3, the other four scenarios 3 of 3). See docs/validation.md.
- 2026-12-02: fixed: the gateway path never reset the robot side between missions (`clear_stop`); this affected the full benchmark. Model response time is now recorded. README has the results table.
- 2026-12-02: green crate fix ("cube" as a box/crate word, side view of a refused candidate of the right colour). Unit-tested; not yet run in simulation.
- 2026-12-02: green-crate-remote re-run: 2 of 3 with the fix, then 3 of 3 with "block" added (before: 0 of 3). Extra scenario green-object-remote: 2 of 3. Full benchmark not yet re-run.
- 2026-12-02: second full benchmark incomplete: robot wedged after a better-look drive and a back-out; 7 of 10 run trials passed, 8 not run. See docs/validation.md.
- 2026-12-02: final benchmark report 16 of 18 (three scenarios repeated after a simulation restart; 9 of 9). Wedge causes not fixed; cardboard-box-centre 1 of 3.
- 2026-12-02: benchmark scenarios version 2: woman-sitting-on-chair ("person sitting") replaces cardboard-box-centre. Not yet run; version 1 kept in benchmark/scenarios_v1.yaml.
- 2026-12-02: sitting rule added; woman-sitting-on-chair 2 of 3 (one miss: crop seen as legs only). See docs/validation.md.
- 2026-12-03: back-out lidar arcs fixed (sensor turned 90 degrees), closer looks checked against the map, step-back look added. Full version-2 benchmark started.
- 2026-12-03: full benchmark version 2: 17 of 18 (green crate 2 of 3). Back-out fix not exercised in simulation.
- 2026-12-03: operator approved the version 2 benchmark (17 of 18) as the baseline.
- 2026-12-03: local git repository created (project folder is the root); unit tests added to CI; real test PIN and LAN address replaced by dummies in tracked files. Nothing pushed.
- 2026-12-03: pushed to GitHub; first CI run passed. Status badge added to the README. Tasks 11.3 and 11.4 done; 11.5 lacks a mock-world run in CI.
- 2026-12-03: two-sighting rule turned on for gateway missions with a directed second view; ROS 2 limited to loopback by a Fast DDS profile. Unit-tested and stack ready; not yet driven or benchmarked.
- 2026-12-07: mid-run correction (section 22) built: proposal, Approve and Deny, one slot with a 5-minute expiry, run at the next safe point for route and agent missions, journal entries, and the page card. Live on the simulator: `goto_zone` (waited 67 s for the action in flight, then arrived) and, on 2026-12-08, `return_home` (arrived, mission paused). A first `return_home` run failed in Nav2 and was reported correctly.
- 2026-12-08: map view in the Mission tab built (section 25): map, costmap, path, robot, stops, landmarks, layer toggles, zoom and pan. Checked in a browser on a mock navigator and on the live simulator. The path is drawn only while the navigator has a goal.
- 2026-12-08: sighting policy per mission (`sighting_policy`: `flag` default or `ask`) built and checked live on the page; the question 36.8 item 2 is closed. Not run on the robot with a real unnamed sighting.
- 2026-12-08: roles and audit (27-R) built: operator and optional read-only reviewer sessions, a role check on every changing route, and an audit record. Checked live with the operator session; the reviewer session was tested only in unit tests (no reviewer PIN is set on the live gateway).
- 2026-12-08: manual takeover with a deadman built (32-D): *Take over* pauses the mission and stops the robot, a hold-to-drive pad sends heartbeats, the robot stops by itself 0.5 s after they stop, low speed caps, lidar block, operator role only, audited. Driven on the simulator: 0.15 m/s held, zero about 1 s after the page was closed mid-hold.

## 18. Committed backlog: depth and benchmark (decided 2026-12-01)

These two epics are committed. They appear in section 11 as phases 10 and 11.

### Epic 10: Depth camera upgrade

| Task | Work | Status |
|---|---|---|
| 10.1 | Depth-based Nav2 obstacle layer as a C++ costmap plugin, with gtest unit tests | Done in simulation ([depth_layer_design.md](depth_layer_design.md)): `vlm_nav_costmap` core and plugin, 19 gtests, in both costmaps, checked in simulation without motion (2026-12-04). Driven near the cone 2026-12-04. Marks kept through recoveries. Benchmark with the layer on: 18 of 18 (2026-12-04). Back-out checks the depth marks; driving test passed (2026-12-04). Real camera: task 10.5 |
| 10.2 | Store VLM detections as 3D objects in the map frame, using the depth point and TF | Done in simulation ([objects3d.md](objects3d.md)): `objects3d.py`, `GET /objects`, 10 tests; one live look put the red chair 0.08 m from the truth (2026-12-13). Merging of repeated sightings checked by tests only. |
| 10.3 | Measure depth error against known distances in simulation and publish the table | Done in simulation ([depth_accuracy.md](depth_accuracy.md)): flat panel at 10 distances and 3 angles; 0 degrees within 2 mm to 7 m, no frame-to-frame noise (the simulated sensor is exact); the nearest-20% rule reads short on slanted surfaces (2026-12-13). Real error waits for 10.5. |
| 10.4 | Depth as an agent tool (`measure_distance`, `check_clearance`, `query_3d_map`), next-best-view from depth, and depth-based check before "found" | Done in simulation ([depth_tools.md](depth_tools.md)): the three tools (off until the envelope lists them), a size check (off unless `DEPTH_SIZE_CHECK=1`) and a depth-based side view; tools matched the true distances (56 of 56 clearance answers, distance within 2 mm); 22 tests (2026-12-13). Benchmark with the tools offered and the check on: 16 of 18 passed; the model used no tool; 2 failures in yellow-box-far; the control with the tools off passed 3 of 3, too few trials to attribute them.. **10-trial comparison 2026-12-14: tools off 9 of 10, tools on 3 of 10 on `yellow-box-far`, the model used no tool; cause open, so the tools stay off the envelope. Repeated 2026-12-15 with the start heading fixed (`/pose` returns the heading, `--start-heading`): off 8 of 10, on 5 of 10; the heading is not the cause** |
| 10.5 | Record a bag from the OAK-D (depth and RGB), replay it through the pipeline, measure depth error | Simulated OAK-D: **Done 2026-12-14** ([rosbag.md](rosbag.md)): a 9-distance, 2-angle bag recorded in the simulator, depth error and the camera check measured from the file alone in the ROS container (square-on within 2 mm to 7 m, the same as live). Instructions for both the simulator and a real camera are in `docs/rosbag.md`. **Real OAK-D: optional, not run** (needs the camera; the steps are written, not tried) |

The earlier proposal for a separate C++ costmap epic (Epic 12) is merged into task 10.1, so it is not tracked as its own epic.

### Epic 11: Reproducible benchmark and CI

| Task | Work | Status |
|---|---|---|
| 11.1 | Define benchmark scenarios (object, start pose, decoy) in a versioned file | Done: `benchmark/scenarios.yaml`, version 2 (six scenarios); version 1 kept in `benchmark/scenarios_v1.yaml` |
| 11.2 | Headless Gazebo trials write results to JSON: task success rate, navigation time, VLM latency per trial | Done: `scripts/runtime/benchmark_live.py`, version 2 run of 2026-12-03 on commit d44a2f6: 16 of 18 passed (earlier code: 17 of 18, which the operator approved as the baseline on 2026-12-03), with model response time. |
| 11.3 | GitHub Actions workflow runs lint, unit tests, and the benchmark | Done: `.github/workflows/ci.yml` runs the lint gate, the unit tests, a scenario check and the renderer; first GitHub run passed on 2026-12-03 (commit a941302). The simulation benchmark stays local, as decided in 11.5. |
| 11.4 | Results table and status badge in the README, taken from the CI artifact | Done, with one difference: the badge shows the CI status; the results table is added by hand from the local run, because CI does not run the benchmark and publishes no artifact. |
| 11.5 | Where the benchmark runs (decided 2026-12-01): the full benchmark runs on the local machine with the GPU, and its JSON results are committed as the published numbers. CI runs a short smoke subset on every push (lint, unit tests, a few scenarios if they fit the runner; otherwise the mock world). A CI runner with a GPU is added only if one is available. | Done for the mock-world form: full runs are local and their JSON and Markdown are committed; CI runs lint and unit tests. CI also runs two missions on the mock world with a scripted model (`scripts/dev/mock_mission_smoke.py`, added 2026-12-04). Gazebo scenarios do not run in CI. |

## 19. Optional candidates and undecided items

Items decided on 2026-12-01 are listed in their own sections (sections 18, 20 to 34). This section
holds only the options that are not decided.

These are options only. Each needs a decision before it enters section 11 or the status table.

| Candidate | Purpose | Decision needed |
|---|---|---|
| VLA comparison: a VLA policy (for example SmolVLA) against the VLM pipeline on the same benchmark scenarios | Compare approaches with the same metrics | Choose the model and confirm it runs in the container |
| Real-hardware run on a physical robot | Show the work beyond simulation | Hardware and access (phase 14, optional, not decided) |
| Showcase post with demo video and benchmark table on the Open Robotics forum | Public review by employers | Approval to publish |
| Course completion listed as evidence (for example The Construct Nav2 course) | Supporting credential | Choice of course |
| Short architecture write-up linked from the README | Easier review | None; can be done with the README update |
| SQLite index of missions, stops, photos, detections, and landmarks (section 20) | Search and compare runs; feeds the benchmark and photo search | Defaults used: existing `vlm-workshop-missions` volume, recording from the next run, optional task under epic 11 |
| Photo and mission search with a query set, verdict and evidence on each result, and measured recall (section 21) | Usable and measurable search over past runs | Decided 2026-12-01: query set drafted from labelled frames; `/photos` in scope behind the PIN |
| Journal rows and position view in the index (section 23) | Searchable step-by-step history and a map of each mission; meaning-based text search stays a later option | Optional, proposed 2026-12-01, not started |
| Mid-run human correction with approval (section 22) | Operator corrects a running mission; the robot moves only after approval | Done 2026-12-07 (typed; voice stays optional, 22-H.7) |

## 20. Run index in SQLite (decided 2026-12-01)

A SQLite index of runs, so results can be searched and compared. Photo files and the JSON landmark
file stay as the record of truth; the index is added beside them. The vector photo search (Qdrant,
section 19 candidate and the earlier spike) reads its rows from here later.

### Decisions (defaults until changed)
- **File location:** a single `runs.sqlite` file in the existing `vlm-workshop-missions` volume.
- **Backfill:** not included in this task. Recording starts with the next run. A backfill script is a
  separate optional task.
- **Placement:** an optional task under epic 11 (benchmark), because the benchmark writes its results here.

### Schema (first version)

| Table | Key fields |
|---|---|
| `missions` | id, text, mode (plan or agent), status, started_at, finished_at |
| `stops` | id, mission_id, x, y, yaw, reason, outcome |
| `photos` | id, stop_id (nullable), path_clean, path_annotated, sha256, taken_at, pose_x, pose_y |
| `detections` | id, photo_id, label, bbox, depth_m, verdict (confirmed, unverified, rejected), reason_code |
| `landmarks` | name (unique), label, x, y, photo_id, found_at |

`photos.sha256` is the same hash the PDF prints.

### As built (2026-12-05)
- The gateway had no mission file (missions lived in memory), so each mission is now saved as
  `records/<id>.json` in the store, and the index is made from that file and the journal (`run_record.py`,
  `runindex.py`). `missions` also has `created_at`; `photos` and `detections` also have `mission_id`.
- Detections are the verdicts of plan missions, the landmarks of agent missions (confirmed), and the journal
  rejections about perception (`CLASSIFY_SCHEMA_INVALID`, `DEPTH_INVALID`, `IMAGE_STALE`,
  `TASK_RELATION_AMBIGUOUS`; no label or photo, except the stop's photo in a plan mission).
- Not in the index: photos of sightings that did not become a landmark, candidates the identity check refused
  (they are only marked on the dashboard), and `depth_m`, which no run file records.
- The running system keeps no landmark file; landmarks come from the mission records.
- Photo names are no longer reused: the robot's numbering restarted with each application start and plan
  missions reused `stop<n>.png`, so older photos were overwritten.

### Tasks

| Task | Work | Status |
|---|---|---|
| 20.1 | Create schema on first start (`CREATE TABLE IF NOT EXISTS`) | Done (2026-12-05) |
| 20.2 | Write mission and stop rows from `mission_service.py` | Done (2026-12-05) |
| 20.3 | Write photo rows from `photos.py`, with hash | Done (2026-12-05): photos that a stop or a landmark refers to |
| 20.4 | Write detection rows from the existing journal reason codes and verdicts | Done (2026-12-05) |
| 20.5 | Mirror landmarks from `LandmarkStore` into `landmarks`; JSON stays the source | Done (2026-12-05): agent landmarks, and a landmark file when there is one |
| 20.6 | Insert failures are logged and do not stop a mission | Done (2026-12-05) |
| 20.7 | Tests: empty and existing store, two-stop mission with one rejected detection, photo hash equals PDF hash, insert failure does not stop a run | Done (2026-12-05) |
| 20.8 | Query helper for "confirmed detections of a label across the last N runs, with photos" | Done (2026-12-05) |
| 20.9 | Optional: backfill script for existing mission folders, idempotent, lists unparseable missions | Optional, pending |
| 20.10 | Write order: the file (photo, journal line, landmark JSON, PDF) is written first; the index row is written second and refers to the file by path and SHA-256. An index failure is logged and does not stop the run. | Done (2026-12-05) |
| 20.11 | Rebuild command (`python -m vlm_nav.runindex rebuild`): re-reads the mission folders and regenerates the index from the files. Safe to run at any time; it never changes a file. Running it twice gives the same result. | Done (2026-12-05) |
| 20.12 | Done condition: the query in 20.8 returns the expected rows on a simulation run | Done (2026-12-05): mission `e088064bc884` |
| 20.13 | Done condition: the benchmark of epic 11 writes its results into the index (needs a table) | Done (2026-12-05): `benchmark_live.py` publishes after every scenario; checked with a stored result, not with a new benchmark run |

### Done when
The query in 20.8 returns the expected rows on a mock run and a simulation run, and the benchmark
in epic 11 writes its results into the same file.

State on 2026-12-05: the query part is met, on a mock run and a simulation run. The benchmark writes into the index
through `publish_to_index` (tables `benchmarks`, `benchmark_scenarios`, `benchmark_trials`; the file is kept as
`benchmarks/<name>.json` in the store). No full benchmark has run since. `benchmark.py` runs in the application
container, which does not mount the store: its result file is added by hand with `add-benchmark`.

## 21. Photo and mission search (decided 2026-12-01)

Makes photo and mission search usable and measurable. Depends on the run index (section 20) for
mission, stop, and photo rows, and on the photo index (`PhotoMemory`, CLIP in Qdrant) for
image-to-image search. Seed data: the labelled frames in `artifacts/labelled/`.

### Decisions (2026-12-01)
- **Query set:** drafted from the labelled frames and simulator runs, then confirmed by the operator.
- **Web page `/photos`:** in scope. It is served by the mission gateway behind the PIN login, not on the open navigator page (port 8000).

### Phase A: Query set and baseline (before any new search method)

| Task | Work | Status |
|---|---|---|
| 21-A.1 | Write 15 to 20 queries, one per label or label-and-condition (for example "red chair," "partly hidden chair," "decoy yellow box") | Done 2026-12-05 |
| 21-A.2 | For each query, list the photos that should match, from the labelled frames and simulator runs | Done 2026-12-05 |
| 21-A.3 | Include the known failures: partly hidden chairs (recall 0.64) and the decoy case | Done 2026-12-05 |
| 21-A.4 | Record the baseline in `docs/validation.md`: recall@5 and precision@5 for image-to-image and caption text | Done 2026-12-05 |

As drafted (2026-12-05): `benchmark/photo_queries.json` holds 18 queries over a frozen set of 233 photos (26
labelled frames and 207 clean robot photos, each with its SHA-256). Objects under about 30 pixels are ignored by the
score. The photos stay local in `artifacts/search/corpus/`; `artifacts/search/review/index.html` shows every query
with its photos. The expected photos were labelled by eye by the assistant; the operator confirmed
the set and its rules on 2026-12-05. `scripts/dev/photo_search_baseline.py` scores it. Baseline (precision@5):
image to image 0.60 over 17 queries, 0.40 over 13 queries once photos taken within 0.5 m of the example are removed
(0.62 on the same 13 with them); caption text 0.56. Details in `docs/validation.md`.

### Phase B: Photo search

| Task | Work | Status |
|---|---|---|
| 21-B.1 | Wire `PhotoMemory.add()` into photo capture: caption, labels, verdicts, pose, hash | Done 2026-12-05 |
| 21-B.2 | Image-to-image search: given a photo, return the top matches with scores | Done 2026-12-05 |
| 21-B.3 | Caption and label text search (plain matching first; BM25 only if the baseline shows a gap) | Done 2026-12-05 |
| 21-B.4 | Show each result's verdict; `unverified` and `rejected` look different from `confirmed` | Done 2026-12-05 |
| 21-B.5 | Show pose, timestamp, mission, and SHA-256 on each result, linked to the PDF | Done 2026-12-05 |
| 21-B.6 | If the label was never detected in the indexed runs, return "no matches for this label" | Done 2026-12-05 |

As built (2026-12-05):
- An optional `search` service (compose profile `search`) runs `photosearch sync --watch 30`. It reads the mission
  records and the robot photo folder, both read-only, and keeps vectors in its own volume. It is a separate
  container because the image model needs about 710 MB and the gateway, which controls missions, is limited to
  768 MB.
- Photos are picked up from the saved files, not inside the capture code, so a mission cannot be slowed or stopped
  by search. While the service is not running, nothing is indexed; it catches up when it starts.
- The caption is what is stored today: the searched label, the findings' labels and the identity answer.
- A photo that no mission record mentions is `unverified`. The robot saves no sighting photo for a rejected
  candidate, so `rejected` appears only on photos that a mission record holds.
- Results are text or JSON from the command line. The report is given as its file path; links come with the web
  page (phase D).

### Phase C: Mission search

| Task | Work | Status |
|---|---|---|
| 21-C.1 | Filters: mission, date range, label, verdict | Done 2026-12-05 |
| 21-C.2 | List view: mission text, status, stop count, confirmed-detection count | Done 2026-12-05 |
| 21-C.3 | Open a mission to see its stops and photos, using the Phase B result card | Done 2026-12-05 |

As built (2026-12-05):
- `python3 -m vlm_nav.missionsearch list` and `show`. It reads the mission records and journals into an index in
  memory; the store is not written. Dates are UTC days, both ends included.
- A label and a verdict must hold for the same detection. A rejection from the journal counts for the label of its
  stop photo.
- Agent missions have no planned stops: their photos are listed as not tied to a stop.
- Missions without a record are not searched; the list gives their number of journals.

### Phase D: Web page

| Task | Work | Status |
|---|---|---|
| 21-D.1 | Read-only `/photos` tab in the gateway web UI, behind the PIN login, with no robot commands | Done 2026-12-05 |
| 21-D.2 | Phone-width layout, as in the rest of the UI | Done 2026-12-05 (not yet looked at in a browser) |

As built (2026-12-05):
- `/photos` page and `/api/photos/{search,missions,missions/<id>,file/<root>/<name>,report/<id>}`, all GET, all behind the
  session. Photos are served only from the robot photo folder and the store `photos` folder, by file name; the cards
  carry URLs, not server paths.
- Words, label and mission search only. Image similarity needs the offline `search` container and is not on the page.
- Needs a gateway rebuild; a link `Photos` sits in the mission page header.

### Phase E: Measure and decide

| Task | Work | Status |
|---|---|---|
| 21-E.1 | Re-run the Phase A query set after Phase B | Done 2026-12-06 |
| 21-E.2 | Add BM25 only if the caption search shows a clear gap (section 20 optional task); reranking stays out unless measured | Done 2026-12-06: not added |
| 21-E.3 | Record results in `docs/validation.md`, including failures | Done 2026-12-06 |

### Done when
Every query in the set has a recorded recall@5 and precision@5, every result shows its verdict and
evidence, and "no match" is shown for labels that were never detected.

## 22. Mid-run human correction with approval (decided 2026-12-01; built and run on the simulator 2026-12-07 and 2026-12-08)

The operator can correct a running mission, not only stop it. Stop (section 9) still works at any
time. Decisions: typed corrections first; voice later as optional task 22-H.7; first actions limited to
`skip_stop`, `goto_zone`, and `return_home`.

### Rules
- A correction is a proposal. The robot moves only after the operator approves it (Approve button).
- Approval by voice is allowed only with the push-to-talk button held, under section 5.
- A correction is accepted only while a mission is running or paused; otherwise it is refused with a reason code.
- The correction route is served by the gateway behind the PIN login and the rate limit.
- An approved action runs at the next safe point, never by cancelling a goal in flight.
- Every message, proposal, decision, and result is written to the mission journal.

### Tasks

| Task | Work | Status |
|---|---|---|
| 22-H.1 | Correction route `POST /api/missions/<id>/correction` with validation (running or paused, text length, rate limit) | Done 2026-12-07 (tests; not run on the robot) |
| 22-H.2 | Map the text to one typed action (`skip_stop`, `goto_zone`, `return_home`) or refuse with a reason code; unit tests | Done 2026-12-07 (fixed rules, no model) |
| 22-H.3 | Approve and Deny for the proposal: routes, one slot, status and 5-minute expiry, and the page card (24-M.2) | Done 2026-12-07 (service, routes and card) |
| 22-H.4 | Run an approved action at the next safe point only | Done 2026-12-07 (route and agent missions on the mock world, tests; one live run on the simulator) |
| 22-H.5 | Journal entries for message, proposal, decision, and result | Done 2026-12-07 (message, proposal, approve or deny, executing and result are journaled) |
| 22-H.6 | Tests: stop works while a proposal waits; a denied proposal causes no motion; a correction while idle is refused | Done 2026-12-07 (unit tests, and a live run on the simulator) |
| 22-H.7 | Optional: spoken proposal read-back and voice approval under push-to-talk (section 5) | Optional, pending |

Design of tasks 22-H.3 to 22-H.5 (owner accepted the three recommended decisions 2026-12-07): [correction_design.md](correction_design.md).

### Done when
In a simulation run, the operator skips a stop, or redirects to a zone, with one correction. The robot
moves only after Approve, a denied proposal causes no motion, and stop still works while a proposal waits.

## 23. Mission journal and position view in the index (decided 2026-12-01)

Adds what the robot did step by step, and a map of where it went, to the run index (section 20) and
the mission search (section 21). Decided: include both as optional tasks; meaning-based text search
stays a later option (section 23.4).

### 23.1 Journal in the index

The journal already records every event and rejection as JSON lines under `MISSION_STORE`
(`observability.py`). This task copies those rows into the index so they can be searched.

| Task | Work | Status |
|---|---|---|
| 23-J.1 | Table `journal_events`: id, mission_id, seq, time, kind (tool.call, tool.result, agent.decision, mission.state, rejection), reason_code, summary, data (JSON text) | Optional, pending |
| 23-J.2 | Write each journal event to the table from the same code path that writes the JSON line; a failed insert is logged, not raised | Optional, pending |
| 23-J.3 | Secrets are never stored: fields named like secrets are dropped before insert, as the JSON journal already does | Optional, pending |
| 23-J.4 | Filter the journal by mission, kind, and reason code on the mission page | Optional, pending |
| 23-J.5 | Test: every rejection reason code in a mock run appears in the table; no secret value appears in any row | Optional, pending |

### 23.2 Position view

| Task | Work | Status |
|---|---|---|
| 23-P.1 | Draw the occupancy map (from the saved map used in the run) with the mission's stops, landmarks, and path | Optional, pending |
| 23-P.2 | Path from the recorded robot poses at each event; poses are stored in the index as a list per mission | Optional, pending |
| 23-P.3 | Click a stop or landmark to open its photo and its detections | Optional, pending |
| 23-P.4 | Works on a phone width, with no horizontal scroll | Optional, pending |

### 23.3 Done when
For a mock run and a simulation run, the mission page shows the journal rows in order, the stop
positions and path on the map, and each stop links to its photo and detections.

### 23.4 Later option (not planned): meaning-based text search
A text embedding index over VLM captions, mission text, and report summaries, so that a query such as
"where did the robot see something blocking an aisle" returns matches by meaning. It needs a text
embedding model to be approved and kept in sync with the index. Add it only if the query set in
section 21 shows that plain label and caption search misses too many results.

## 24. Single tabbed operator page (decided 2026-12-01)

One page with tabs replaces the separate navigator (port 8000) and mission (port 8443) pages for
the operator. Decided: the gateway proxies the navigator through the PIN (option 1), and Mission is
the default tab.

### Decisions
- Mission is the default tab. Navigator, Reports, and Photos are the other tabs.
- The navigator is reached through the gateway with the PIN session and rate limit. Port 8000 stays on localhost, unchanged.
- Stage order: 1 first, then 2 to 5. Items 24-M.2 and 24-M.3 waited for sections 22 and 21; both are done.

### Stage 1: Shell and status bar (done 2026-12-07)

| Task | Work | Status |
|---|---|---|
| 24-S.1 | Tab shell with Mission (default), Navigator, Reports, and Photos; tab state kept in the URL hash | Done 2026-12-07 |
| 24-S.2 | Persistent status bar on every tab: mode (mock or simulation), robot readiness, mission state, from `/api/status` | Done 2026-12-07 |
| 24-S.3 | "Last event" in the status bar: newest journal event for the open mission, from `/api/journal/<id>` | Done 2026-12-07 |
| 24-S.4 | Mission tab keeps every current control: new mission, push-to-talk, agent flow, proposed route, Approve, Deny, Run, STOP, Resume, rejected inputs, timeline, Read latest aloud | Done 2026-12-07 |
| 24-S.5 | Navigator tab keeps the camera, instruction, Cancel, and "What the VLM sees", moved into the shell | Done 2026-12-07 |
| 24-S.6 | Test: every feature in 24-S.4 and 24-S.5 still works; phone width has no horizontal scroll; switching tabs does not stop a running mission | Done 2026-12-07 |

### Stage 2: Navigator proxy and readiness checklist (done 2026-12-07)

| Task | Work | Status |
|---|---|---|
| 24-N.1 | Gateway routes under `/api/navigator/*` for camera stream, status, instruction, and Cancel, behind the PIN session and rate limit | Done 2026-12-07 |
| 24-N.2 | Readiness checklist: model, camera, depth, transforms, clock, Nav2, stationary | Done 2026-12-07 |
| 24-N.3 | Port 8000 page keeps its current behaviour, on localhost only | Done 2026-12-07 |

### Stage 3: Navigator detail (done 2026-12-07)

| Task | Work | Status |
|---|---|---|
| 24-D.1 | Detection history strip: last frames with boxes and verdicts | Done 2026-12-07 (fake navigator in a browser; not on the live robot) |
| 24-D.2 | Depth overlay toggle, with invalid depth marked | Done 2026-12-07 (also checked on the live robot) |

### Stage 4: Mission, report, and photo views (24-M.2, 24-M.3 and 24-M.4 done 2026-12-07; 24-M.1 optional)

| Task | Work | Status |
|---|---|---|
| 24-M.1 | Map with stops and robot pose, from the position view (section 23) | Optional, pending |
| 24-M.2 | Mid-run correction card with Approve and Deny (section 22) | Done 2026-12-07 |
| 24-M.3 | Photo search tab, with verdict and evidence per result (section 21) | Done 2026-12-07 (live gateway, real photos) |
| 24-M.4 | Report preview before the send button, showing recipient and PDF contents | Done 2026-12-07 (code and tests; not yet seen in a browser) |

### Stage 5: Keyboard (done 2026-12-07)

| Task | Work | Status |
|---|---|---|
| 24-K.1 | Space for push-to-talk and Escape for STOP, with the rules of section 5 | Done 2026-12-07 (mock gateway in a browser; the owner's phone test of 2026-12-14 reported that the page worked, voice included; details not recorded) |

### Done when
Stage 1 is done when every feature of the two current pages works on the single tabbed page at
desktop and phone width, and the status bar shows mode, readiness, and the last event on every tab.

## 25. Nav2 map view in the Mission tab (decided 2026-12-01; built 2026-12-08, checked live)

A read-only 2D view of the map, planned path, robot pose, stops, and landmarks, inside the Mission
tab (section 24). Decided: the view is read-only, nothing on it sends a robot command, and RViz
stays a developer tool in the GUI container. Foxglove is an optional later task.

### Layers

| Layer | Source | Notes |
|---|---|---|
| Occupancy map | `/map` (OccupancyGrid) | Sent as a PNG with origin and resolution, not raw cells |
| Planned path | Nav2 plan of the current goal | Shown only while a goal is active |
| Robot pose | `/amcl_pose` or TF pose | Updated about once per second |
| Stops and landmarks | Mission record and landmark store | From sections 20 and 23 |
| Costmap | Local or global costmap | Off by default; toggled on the page |

### Tasks

| Task | Work | Status |
|---|---|---|
| 25-V.1 | Read-only gateway route `GET /api/map` returning the map as PNG with origin and resolution | Done 2026-12-08 (served as `GET /api/navigator/map.png` and `/api/navigator/costmap/global.png` and `local.png`, passed on from the navigator behind the session; the origin and resolution come in the telemetry) |
| 25-V.2 | Read-only routes `GET /api/map/pose` and `GET /api/map/path`, behind the PIN and rate limit | Done 2026-12-08 (pose, path and trail are in `GET /api/navigator/telemetry`; read only, behind the session) |
| 25-V.3 | Canvas view in the Mission tab: map, path, pose, stops, landmarks, with pan and zoom | Done 2026-12-08 (new Map card and `mapview.js`: map, costmap, path, trail, robot, stops, landmarks; zoom buttons, wheel and drag) |
| 25-V.4 | Layer toggles: path, stops, landmarks, costmap | Done 2026-12-08 (Path, Stops, Landmarks, Costmap) |
| 25-V.5 | Phone width: the view fits the screen, no horizontal scroll | Done 2026-12-08 (390 px wide, 0 px sideways scroll, mock and live; the owner's phone test of 2026-12-14 reported that everything worked, details not recorded) |
| 25-V.6 | Tests: pose moves during a simulated mission; path disappears when the goal ends; stops match the mission record | Done 2026-12-08 (watched live on the simulator: the robot marker and trail moved while a mission drove 3.4 m, the pose line followed, no path was drawn for a look's drive, and after the mission it said no active goal and 1 landmark, which matches the record; phone not tried) |
| 25-V.7 | Foxglove bridge for reviewers: moved to section 26 | Moved |

### Dependencies
- The tabbed page (section 24, phase 1) for the Mission tab.
- Position data (section 23, task 23-P.2) for the recorded path.
- `ros_executor.py` already holds a ROS connection to the map and planner. The view adds read-only subscriptions.

### Done when
In a simulation run, the Mission tab shows the warehouse map, the robot moving along the planned path
to each stop, and each stop linking to its photo, on a phone and on a desktop.

### Not in this plan
- RViz inside the browser. It is not recommended; RViz stays in the GUI container for developers.
- Foxglove: see section 26.

## 26. Foxglove reviewer layout (decided 2026-12-01)

A saved Foxglove layout that lets a reviewer open the robot in a standard tool. Decided: use
`foxglove_bridge`, keep it off by default, bind it to localhost, and reach it only through the
gateway with the PIN. Teleop from Foxglove is off by default and is never used during a mission.
Mission motion still goes through the approval rule (section 5) and section 22.

### Tasks

| Task | Work | Status |
|---|---|---|
| 26-F.1 | Add `foxglove_bridge` to the application container, port bound to localhost, off by default | Done 2026-12-08 (in the image, port 8765 on 127.0.0.1, off by default; [foxglove.md](foxglove.md)) |
| 26-F.2 | Save one layout file: camera, 3D view, Nav2 costmap and path, pose | Done 2026-12-12 (`foxglove/reviewer_layout.json`, imported in Foxglove Studio by the operator; screenshot `docs/images/foxglove_reviewer_layout.png`) |
| 26-F.3 | Teleop panel present in the layout but disabled by default; enabling it needs a flag in the launch file | Done 2026-12-08 (panel present; the bridge accepts no publishing unless `FOXGLOVE_TELEOP=true`, and then only `/cmd_vel_teleop`, which drives nothing) |
| 26-F.4 | Test: the bridge does not answer from the LAN; the layout loads and shows live topics in a simulation run | Done 2026-12-12 (LAN address refused 2026-12-08; on 2026-12-12 Studio connected to `ws://localhost:8765` with `reviewer_layout`: camera image, 3D view with map and costmaps, `/amcl_pose` message; screenshot in `docs/images/`) |
| 26-F.5 | Record a 90-second demo of the Foxglove view (the tabbed page was left out by the owner on 2026-12-14) | Done 2026-12-14: the owner screen-recorded Foxglove Studio playing back a recorded real mission (133 s); it is `docs/media/foxglove_mission_demo.gif` (90 s, 1.2 MB, cropped to the window). Foxglove only, from the recorded file rather than the live bridge; a clip of the tabbed page is not planned for now |
| 26-F.6 | README: link the layout file and explain how to open it | Done 2026-12-08 (README and foxglove.md) |

### Done when
The bridge is off by default and reachable only on localhost, the layout file loads in Foxglove and shows
live topics in a simulation run, and the demo recording exists.

## 27. Web-for-robotics practices (decided 2026-12-01)

Industry-facing practices for the web side: roles and audit, tracing, safety documentation, signed
updates, privacy for camera data, and accessibility. Scope is one robot, simulation only. No
safety certification is claimed. Fleet management (item 1) and digital twin replay (item 5) are later options.

### Decisions
- Two roles only: operator (approve, stop, correct) and reviewer (read-only).
- Tracing goes to the journal first; OpenTelemetry export is optional.
- Safety documentation states what the project does and does not meet. It is not a certification.

### 27.1 Roles and audit log

| Task | Work | Status |
|---|---|---|
| 27-R.1 | Two roles: operator (approve and stop) and reviewer (read-only: missions, photos, reports) | Done 2026-12-08 (operator PIN gives the operator role; an optional `REVIEWER_PIN_HASH` gives a read-only reviewer session) |
| 27-R.2 | Role check on every route listed in section 13 | Done 2026-12-08 (one check in the session wrapper: any changing request needs the operator role; a test walks every POST, PUT, PATCH and DELETE route) |
| 27-R.3 | Audit record: who approved, who stopped, who corrected, when, with the mission id | Done 2026-12-08 (`audit.jsonl`: time, role, client, session hash, route, mission id, result; no bodies; `GET /api/missions/<id>/audit`) |
| 27-R.4 | Test: a reviewer session gets 403 on the approve, stop, and correction routes | Done 2026-12-08 (reviewer gets 403 on stop, approve, resume, run, plan, cancel and the correction routes; state unchanged) |

### 27.2 Tracing

| Task | Work | Status |
|---|---|---|
| 27-T.1 | A span for each agent step, each VLM call, and each gateway request, with the mission id | Done 2026-12-08 (agent step, `vlm.decide` for each model answer, `tool.<action>` for each action including the look that runs the vision model, and each changing gateway request; read requests are not traced; [tracing_design.md](tracing_design.md)) |
| 27-T.2 | Spans are written to the journal first; OpenTelemetry export is optional | Done 2026-12-08 (journal file first; an exporter hook exists and a failing exporter is ignored; no OpenTelemetry exporter is built) |
| 27-T.3 | No prompt text or secret in span attributes | Done 2026-12-08 (scalars only, 64 characters at most, prompt, text, answer, message, token, pin and similar names dropped and counted) |
| 27-T.4 | Test: a mock mission produces one span per step, in the correct order | Done 2026-12-08 (`test_tracing.py`) |

### 27.3 Safety documentation

| Task | Work | Status |
|---|---|---|
| 27-S.1 | Document how STOP, approval, and pause relate to ISO 3691-4 and ISO 10218, and where the project does not meet them | Done 2026-12-08 ([safety.md](safety.md); written from the code, standards not checked against their texts, no expert review) |
| 27-S.2 | State clearly: not certified, simulation only | Done 2026-12-08 (the first section of [safety.md](safety.md); the README says it too) |
| 27-S.3 | Include the agent's safety monitor description from task 28-G.4 (stop path, zone check, lidar back-out limit) | Done (2026-12-04): [safety_monitor.md](safety_monitor.md) |

### 27.4 Signed updates

| Task | Work | Status |
|---|---|---|
| 27-U.1 | Document the update path: build, sign the image, deploy, roll back | Done 2026-12-08 for build, deploy and roll back ([update_path.md](update_path.md), `scripts/runtime/update_images.sh`, rollback tried on the gateway); the sign step waits for 27-U.2 |
| 27-U.2 | Sign the container image; check the signature before start | Done 2026-12-08 ([update_path.md](update_path.md): SSH-signed manifest of image IDs, `start_verified.sh` refuses a changed image; the check runs only through the wrapper) |
| 27-U.3 | Log every config change with its old and new value (not secrets) | Done 2026-12-08 (`config.jsonl`: operator settings and watched `.env` values at each gateway start; secrets only as `[secret]`; `GET /api/config/changes`) |

### 27.5 Privacy for camera data

| Task | Work | Status |
|---|---|---|
| 27-P.1 | Apply `RETENTION_DAYS` to photos and reports, with a delete job | Done 2026-12-08 (gateway job live; the robot-photo job is in the application image and starts at its next recreate; [privacy.md](privacy.md)) |
| 27-P.2 | Blur faces in reports and on the photo page by default | Done 2026-12-08 (frontal cascade, fail closed; recall on real faces not measured) |
| 27-P.3 | Document who can see photos (operator and reviewer roles) | Done 2026-12-08 ([privacy.md](privacy.md)) |

### 27.6 Accessibility

| Task | Work | Status |
|---|---|---|
| 27-A.1 | WCAG 2.2 AA check on the tabbed page: contrast, focus order, labels | Done 2026-12-08 (own script `scripts/dev/a11y_audit.py`, not a full WCAG audit; see validation.md) |
| 27-A.2 | Keyboard-only run of a full mission | Done 2026-12-08 (login, mission create, map, takeover card reached by keyboard; mock robot) |

### Later options (not planned)
- Fleet and traffic management (item 1), for a multi-robot project.
- Digital twin replay (item 5), after the map view in section 25 exists.

### Done when
Roles and the audit record work on every route in section 13, tracing gives one span per step, signed
images are checked at start, photos are deleted after retention, and the accessibility check passes
with its results recorded.

## 28. Agent path hardening (decided 2026-12-01)

Hardens the agent path found in the 2026-12-01 review. Decided: goal-only approval stays the default,
per-action approval is an option, and the operating envelope is enforced at start, not only documented.

### Decisions
- Goal-only approval is the default for agent missions. Per-action approval is available per mission.
- The operating envelope is checked when the agent starts. If it is missing or invalid, the agent does not run.
- The per-search limit (3 minutes) is enforced in code, not only documented.

### Tasks

| Task | Work | Status |
|---|---|---|
| 28-G.1 | Enforce the 3-minute per-search limit in code, with a test | Done (2026-12-04): per `look` and per `search_step`, unit tests; cutting a drive and a turn run in simulation |
| 28-G.2 | Measure stop latency during a Nav2 goal in simulation; record it in `docs/validation.md` | Done (2026-12-04): 8 drives halted 0.43 to 0.54 s after the stop call to the agent bridge |
| 28-G.3 | One operating-envelope file: zones, speed limits, allowed actions, step and time limits. Checked at start; the agent refuses to run if it is missing or invalid | Done (2026-12-04): `config/envelope.yaml`; refusals checked in unit tests and with the robot parked |
| 28-G.4 | Write the agent's safety monitor down: the stop path, the zone check, and the lidar back-out limit. Add it to section 27.3 | Done (2026-12-04): [safety_monitor.md](safety_monitor.md), with its known gaps |
| 28-G.5 | Per-action approval mode, off by default, turned on per mission. Each action waits for Approve or Deny before it runs | Done (2026-12-05): unit tests, a browser check, and one mission on the simulated robot. Adds "Approve all remaining". That mission showed the robot driving for better views inside an approved `look`; each such drive now asks, checked in a second mission on the simulated robot |
| 28-G.6 | Tests: the model cannot call an action outside the list; an out-of-zone goal is refused | Done (2026-12-04): `test_agent_safety.py`; a goal ending outside the envelope is refused before approval |
| 28-G.7 | Add failure categories to the benchmark (epic 11): unreachable target, wrong detection, stuck state, stop during motion | Done (2026-12-04): `scripts/runtime/failure_category.py`, unit tests and earlier results; no benchmark run with it yet |

### Done when
The envelope file is checked at start and refuses an invalid config, the per-search limit stops a search
at 3 minutes, the stop latency is recorded, and per-action approval blocks an action until the operator answers.

## 29. Persistent semantic map, recorded runs, and sim-to-hardware record (approved 2026-12-01)

Three approved items from the 2027–2030 review: a landmark map that keeps moved objects, a standard
MCAP recording per run, and a record of what was tested in simulation and on hardware. Edge inference
(29-E.1 and 29-E.2) is approved as measurement only.

### Decisions
- Moved objects are kept with both positions, not overwritten.
- MCAP is written per run and referenced from the run index (section 20).
- Edge inference is measured, not built.

### 29.1 Persistent semantic map (item 3)

| Task | Work | Status |
|---|---|---|
| 29-M.1 | Store each landmark with `last_seen`, a sighting count, and a moved flag | Done 2026-12-13: `Landmark` has `last_seen`, `sightings`, `moved` and `moves`; a landmark file from before still loads (`docs/semantic_map.md`). Not yet used by gateway missions |
| 29-M.2 | A sighting far from a stored landmark of the same label adds a "moved" record instead of overwriting | Done 2026-12-13: a sighting of the same label more than `MOVED_M` = 1.0 m from the stored position sets `moved`, makes the new position current and keeps the old one in `moves` with when it was last seen there; nearer sightings refresh it. 1.0 m is chosen, not measured |
| 29-M.3 | Test: a landmark that moves is kept with both positions and marked moved | Done 2026-12-13: unit tests: both positions kept and the flag set, survives a restart, a second move adds a second record, the 1.0 m limit, another label replaces, old files load (7 tests in `test_memory.py`). Not run in the simulator: no mission uses the store |
| 29-M.4 | Connect the landmark store to gateway missions: load it at start, store each sighting, and look again before a stored landmark is trusted (it may have moved). Needs a decision: a stored landmark skips the search, so the benchmark must start with an empty store | Done 2026-12-21 (unit tests only; not run in the simulator): `LANDMARK_STORE=1` (default 0, so the benchmark runs without a store); gateway missions store each sighting and treat an earlier landmark as a place to look again, not as found (`AgentLoop(trust_stored=False)`; [semantic_map.md](semantic_map.md)) |

### 29.2 Recorded runs in MCAP (item 5)

| Task | Work | Status |
|---|---|---|
| 29-B.1 | Record the selected topics (camera colour and depth, odometry, TF, map, Nav2 plan) to one MCAP file per run | Done 2026-12-13: each agent run through the gateway is recorded with `ros2 bag record` to one MCAP file (colour, depth, camera info, odometry, AMCL pose, TF, map, Nav2 plan); `RECORD_RUNS=0` turns it off (`docs/run_recording.md`) |
| 29-B.2 | Store the MCAP path and its SHA-256 in the run index | Done 2026-12-13: path, size, SHA-256, times and topics kept as `recordings/<name>.json` and indexed in `recordings`; rebuilt from the files; `runindex recordings` lists them; the mission event log gets `recording.saved` |
| 29-B.3 | Test: the MCAP file opens in Foxglove and contains camera and pose topics from a simulation run | Done 2026-12-13, with one part not done by me: a real run (find the blue barrel, 33 s, 17.4 MiB, 2404 messages) holds the camera colour and depth, odometry, AMCL pose, TF, map and plan, and the index hash verified. Not opened in Foxglove by me: the sample is `artifacts/mcap-sample/blue_barrel_run.mcap` for you to open. **Opened in Foxglove by the owner 2026-12-14: a 385 s real mission plays and, per the owner, everything worked** (no panel list or screenshot given; a 90 s GIF of the playback is in the README) |

### 29.3 Simulation-to-hardware test record (item 7)

| Task | Work | Status |
|---|---|---|
| 29-V.1 | "Test record" table in `docs/validation.md`: test, environment (simulation or hardware), run id, result | Done 2026-12-13: the "Test record" table is in `docs/validation.md` (date, test, environment, run id, result), made by `scripts/dev/make_test_record.py`, which reads benchmark results from their files; `--check` says whether it is out of date |
| 29-V.2 | Fill it with the existing simulation runs; add the real-camera run when task 10.5 is done (optional) | Done 2026-12-14 for the runs: the table holds 52 rows from the simulation and mock runs (benchmark files and the measurements of 12-12 to 12-14, including the rosbag replay, relation accuracy, voice and recording runs); the hardware rows are marked not run, and the real-camera row is optional (needs the camera). Older checks without a result file (sections 20 to 33) are not carried over |

### 29.4 Edge inference (item 4, measurement only)

| Task | Work | Status |
|---|---|---|
| 29-E.1 | Record model latency and memory on the project's machine (partly in validation) | Done 2026-12-13: on this machine (i7-9700F, 32 GB, RTX 5070) the current model (Qwen3-VL 4B, Q4_K_M, Ollama) answers detect in 0.33 s, the identity check in 0.18 s and a text rating in 0.04 s (medians, warm); the model takes 4.3 GiB of GPU memory; the inference container holds 8.5 GiB of RAM (`docs/model_latency.md`). Not measured: a cold start, or during a drive |
| 29-E.2 | Decide later whether an on-robot computer is worth testing | Later option |
| 29-E.3 | Decide the memory limit of the application container: with 1 GiB the agent bridge was killed (signal 9) in 7 of 7 missions on 2026-12-13, with the container at 890 to 950 MiB; with 2 GiB, 18 of 18 missions ran (peak 1.03 GiB). | Done 2026-12-14: default raised to 2 GiB in `compose.yaml`, `.env.example` and `.env`. Only 2 GiB was tested; whether 1.5 GiB is enough is not known. |

### Out of scope for now
- Mobile manipulation (item 1): needs an arm and grasp planning.
- Multi-robot coordination (item 2): needs a second robot and a traffic model.
- Safety certification (item 6): covered by documentation in section 27.3.

### Done when
The landmark store keeps moved objects with both positions; each run has an MCAP file with a checked
hash that opens in Foxglove; the validation doc has a test record with simulation and hardware entries;
and edge inference has measured latency and memory for this machine.

## 30. Navigation practices (approved 2026-12-01)

Navigation items for industrial use that are not yet in the plan. Items 1 to 4 are planned now.
Items 5 and 6 are later options because they depend on simulator or hardware features that may not exist.

### 30.1 Keep-out and speed zones (item 1)

| Task | Work | Status |
|---|---|---|
| 30-Z.1 | Keep-out filter from the no-go areas in `zones.yaml`, applied to the Nav2 costmap | Done 2026-12-11: `areas` in `zones.yaml` (approved by the operator), mask and filter nodes made at launch, cost 100 at the mouth in the global costmap; `docs/keepout_and_slow_areas.md` |
| 30-Z.2 | Speed filter for slow lanes, from the same zone file | Done 2026-12-11: absolute limit in m/s from the same file; measured 0.15 m/s in the lane and 0.20 m/s outside |
| 30-Z.3 | Test: a goal inside a keep-out zone is refused before it is sent; the robot slows in a slow lane | Done 2026-12-11: `test_areas.py` (20 tests) for the refusal, the masks and the filter set-up; live runs in the validation record |

### 30.2 Localization health and recovery (item 2)

| Task | Work | Status |
|---|---|---|
| 30-L.1 | Monitor localization quality (AMCL particle spread and pose jumps) and publish a health flag | Done 2026-12-10: stale, jump and spread rules on AMCL against the odometry; flag on `/vlm_nav/localization_health` ([localization_health.md](localization_health.md)) |
| 30-L.2 | On a bad flag, stop and run a recovery (spin, re-localize, or stop and ask the operator) | Done 2026-12-10: a fault refuses motion and cancels a running goal; the mission pauses and the stop is retried on Resume; the operator confirms the position (stop and ask, no automatic spin) |
| 30-L.3 | Link the open SLAM issue (section 17) to this monitor; record the cause if the monitor shows it | Done 2026-12-10: no SLAM issue is open (closed 2026-12-06); the AMCL stall of 2026-12-10 is recorded in section 17 and the monitor would show it |
| 30-L.4 | Test: a forced localization fault stops the robot and records the reason | Done 2026-12-10: forced fault in simulation stopped the robot in about 2 s and recorded `LOCALIZATION_LOST`; recovery finished the mission |

### 30.3 Dynamic and people-aware navigation (item 3)

| Task | Work | Status |
|---|---|---|
| 30-D.1 | Simulated moving obstacle (a person or forklift) crosses the planned path | Done 2026-12-11: a 0.5 m box walks across the route at 0.4 m/s (`scripts/dev/moving_obstacle*.py`); `docs/moving_obstacle.md` |
| 30-D.2 | Test: the robot slows or stops for the obstacle and resumes or replans, and the result is recorded | Done 2026-12-11: 3 of 3 runs stopped 3.7 to 4.3 s and resumed to the goal; no reaction without the box; `test_obstacle_reaction.py` (5 tests) and `docs/moving_obstacle_2026-12-11_result.json` |

### 30.4 Custom behaviour tree (item 4)

| Task | Work | Status |
|---|---|---|
| 30-B.1 | Project behaviour tree: look for the target before moving, and back out when blocked | Done 2026-12-11: stock-node tree (goal check, 360 degree look-around, replanning, back-out recovery), used for route stops; `docs/behavior_tree.md`. Look means a turn, not the VLM (operator's choice). Found and fixed: the smoother cut every reverse command |
| 30-B.2 | Test: the tree runs the recovery branch when a path is blocked | Done 2026-12-11: sealed goal, 6 recovery rounds with back-outs of 0.21 to 0.39 m, goal failed after the sixth; `test_behavior_tree.py` (7 tests) and `docs/behavior_tree_blocked_path_result.json` |

### 30.5 Docking and battery (item 5, later option)

| Task | Work | Status |
|---|---|---|
| 30-X.1 | Check whether the simulator models the battery; if not, add a simple battery model | Later option |
| 30-X.2 | Return home to charge below a set level | Later option |

### 30.6 Multi-floor and elevators (item 6, later option)

Not planned. Needs a multi-floor map and an elevator interface.

### 30.7 Navigation parameter benchmark (item 7)

| Task | Work | Status |
|---|---|---|
| 30-P.1 | Sweep speed, inflation, and goal tolerance; add the results to the benchmark (epic 11) | Done 2026-12-12: 8 configurations, 63 drives (`scripts/runtime/nav_sweep.py`, `benchmark/navigation_sweep.yaml`); the baseline held, inflation 0.3 m failed on open floor (0 of 4); `docs/navigation_sweep.md` |

### Done when
Keep-out and speed zones are enforced; a localization fault stops the robot and records a reason; a
moving obstacle is handled and recorded; a custom behaviour tree runs its recovery branch; and a
parameter sweep is in the benchmark results.

## 31. Path planning practices (approved 2026-12-01)

Path planning items for industrial use that are not yet in the plan. Items 1, 2, and 5 are planned now.
Items 3, 4, 6, and 7 are later options.

### 31.1 Comparing global planners (item 1)

| Task | Work | Status |
|---|---|---|
| 31-G.1 | Compare the Nav2 global planners (NavFn, Smac, Theta*) on path length, planning time, and failure rate on the warehouse map | Done 2026-12-08 ([planner_comparison.md](planner_comparison.md): 30 pairs, 3 planners, planning only) |
| 31-G.2 | Record the comparison in the benchmark (epic 11) and state which planner the project uses and why | Done 2026-12-08 (NavFn kept; reasons in [planner_comparison.md](planner_comparison.md)) |

### 31.2 Multi-stop route optimization (item 2)

| Task | Work | Status |
|---|---|---|
| 31-R.1 | Order stops to minimize travel, with optional time windows, instead of distance alone | Done 2026-12-08 (`route_order.py`: exact search up to 8 stops, 2-opt above that, optional latest-arrival times; not yet used by missions) |
| 31-R.2 | Show the chosen order and the total length in the route approval step (section 4) | Done 2026-12-10 (route card shows the order that runs, its straight-line length, and a shorter order if one exists; nothing is reordered; checked live through the API, see validation.md) |
| 31-R.3 | Test: the optimized order is never longer than the distance order on the same stops | Done 2026-12-08 (`test_route_order.py`: never longer than the given order or nearest neighbour, 200 and 100 random cases) |

### 31.3 Replanning when a corridor is blocked (item 5)

| Task | Work | Status |
|---|---|---|
| 31-RP.1 | Simulated blocked corridor on the planned path | Done 2026-12-10 ([blocked_corridor.md](blocked_corridor.md): 2 m corridor with a barrier; the planner detours 0.51 m, 1.25 m from the barrier; robot not moved) |
| 31-RP.2 | Test: the robot replans around the block, or stops and asks the operator if no route exists | Done 2026-12-10 ([blocked_corridor_rp2_2026-12-10.md](blocked_corridor_rp2_2026-12-10.md)): the robot replanned round a 3-box corridor while moving and reached the dock (AMCL 0.21 m); the stop check and the pause on an unreachable stop are in place |

### 31.4 Coverage planning for inventory (item 3, later option)

Not planned now. Needs a coverage metric and a scan route for every aisle.

### 31.5 Path smoothing and speed profiles (item 4, later option)

Not planned now. Depends on the speed filter in section 30.1 and the Nav2 velocity settings.

### 31.6 Cost-aware routing with zones (item 6, later option)

Not planned now. Depends on the zone costs in section 30.1.

### 31.7 Explaining a route to the operator (item 7, later option)

Not planned now. Would add a short reason per leg to the agent flow view (section 12).

### Done when
The global planner choice is recorded in the benchmark, route optimization is shown in the approval step and
never longer than distance ordering, and a blocked corridor is replanned or reported to the operator.

## 32. Robot control practices (approved 2026-12-01)

Control items for industrial use that are not yet in the plan. Items 1, 5, and 6 are planned now; item 3 was added
on 2026-12-14. Items 2, 4, and 7 are later options.

### 32.1 Command watchdog (item 1)

Design, built and tested in simulation 2026-12-05: [watchdog_design.md](watchdog_design.md). After an application restart away from home, motion is refused until confirmed (32-W.3).

| Task | Work | Status |
|---|---|---|
| 32-W.1 | Stop the robot when no velocity command arrives within a set timeout | Done (2026-12-05): 0.5 s at the simulated base, with a gateway lease and a restart on a dead bridge |
| 32-W.2 | Test: cutting the command stream in simulation stops the robot within the timeout and records the reason | Done (2026-12-05): at rest 0.59 s after the last command, reason logged |
| 32-W.3 | After a restart away from the start pose, refuse missions and motion until the operator confirms the position | Done (2026-12-05): refused in simulation 4.7 m from home, no movement |
| 32-W.4 | Nav2 comes up after the application restarts on its own | Done (2026-12-05): 15 of 15 application restarts in simulation |

### 32.2 Robot model identification (item 5)

| Task | Work | Status |
|---|---|---|
| 32-I.1 | Short identification run in simulation to measure speed and acceleration limits | Done 2026-12-08 ([identification.md](identification.md): no speed cap up to 0.5 m/s and 2.0 rad/s; acceleration limit 0.38 m/s^2 and 0.58 rad/s^2 in the positive direction only; one run each) |
| 32-I.2 | Use the measured limits as the values in the operating envelope (section 28, task 28-G.3) | Done 2026-12-08 (envelope `acceleration` section, refused if raised, checked against Nav2 at start; Nav2 smoother acceleration lowered to 0.4 and 0.6; speed ceilings unchanged because the base has none) |
| 32-I.3 | Repeat on hardware when task 10.5 or section 19 hardware work exists | Later, after hardware |

### 32.3 Deadman switch for manual drive (item 6)

The project had no browser manual-drive feature until 2026-12-08, when the takeover below was built (owner's choice: autonomous by default, manual only as an override). The other planned manual drive is the Foxglove
teleop panel (task 26-F.3), which is off by default. These tasks apply to that panel and to any manual
drive added later.

| Task | Work | Status |
|---|---|---|
| 32-D.1 | Any manual drive from the browser stops when the button is released, the same rule as push-to-talk | Done 2026-12-08 (built as an explicit takeover; design in [manual_drive_design.md](manual_drive_design.md); mock robots, a browser, and a live drive on the simulator) |
| 32-D.2 | Test: a manual drive command stops when the release event is missed or the page is closed | Done 2026-12-08 (unit tests, bridge and gateway tests; a browser check closed the page mid-hold and the velocity was zero 0.8 s later) |

### 32.4 Safety-rated speed by distance (item 2, later option)

Not planned now. Would limit speed by the distance to a person, using the lidar.

### 32.5 Controller comparison (item 3)

Added 2026-12-14 at the owner's request. Compares Nav2 local controllers in simulation, with section 31.1. Runs that
move the robot need the operator's approval. Done 2026-12-20: [controller_comparison.md](controller_comparison.md); RPP stays the default.

| Task | Work | Status |
|---|---|---|
| 32-C.1 | Configurations for DWB, MPPI and Regulated Pure Pursuit with the same speed and acceleration limits, chosen by a launch setting; the default stays as it is | Done 2026-12-20 (launch argument `controller` (rpp, dwb or mppi), compose `CONTROLLER`; `controllers.py`; DWB and MPPI at Nav2 defaults, not tuned) |
| 32-C.2 | Script that drives the same routes with each controller, with and without the moving obstacle, several repeats each | Done 2026-12-20 (`scripts/dev/controller_probe.py`; 18 route drives and 3 crossings with and without the box for each controller, each box drive in its own container) |
| 32-C.3 | Measure success rate, time, tracking error, smoothness and clearance; unit tests for the metrics | Done 2026-12-20 (`controller_metrics.py`, `test_controller_metrics.py`, `scripts/dev/controller_report.py`) |
| 32-C.4 | Record the report and state which controller the project uses and why; change the default only if the numbers support it | Done 2026-12-20 (RPP stays: MPPI as fast and smoother but 1 failed route and 1 first-goal timeout in 27 drives; DWB slower and zigzags; the box scenario mostly tested the behavior tree, 1 of 9 reached the goal) |

### 32.6 Real-time timing (item 4, later option)

Not planned now. Would measure control-loop jitter in the containers.

### 32.7 Learned controllers (item 7, later option)

Not planned. Classical control stays for this project.

### Done when
The watchdog stops the robot within its timeout, the operating envelope uses measured limits, and manual drive
stops on release or page close, each with a recorded test.

## 33. Localization practices (approved 2026-12-01)

Localization items for industrial use that are not yet in the plan. Items 1, 3, and 6 are planned now.
Items 2, 4, 5, and 7 are later options.

### 33.1 Sensor fusion with an EKF (item 1)

| Task | Work | Status |
|---|---|---|
| 33-F.1 | Fuse wheel odometry, IMU, and lidar match into one pose with an extended Kalman filter | Done 2026-12-12: IMU added to the simulated robot (`/imu`, 20 Hz, noise chosen not measured); `robot_localization` EKF in the map frame fusing odometry speeds (forward, sideways, yaw rate), IMU yaw rate and the AMCL pose through `ekf_inputs` (covariance floors); publishes `/ekf/filtered`, no transform; `docs/ekf_fusion.md`. Found and fixed: unmeasured sideways speed made it run away at rest |
| 33-F.2 | Compare the fused pose with the current AMCL pose on the same runs; record the error in the benchmark | Done 2026-12-12: against Gazebo's true pose over a 25 m drive the EKF mean error was 0.060 m and AMCL's 0.066 m (about the same, not clearly better; max heading 0.07 against 0.114 rad); wheel odometry alone drifted to 1.0 m. Report in `artifacts/benchmark/ekf-fusion-2026-12-12/`. After an AMCL jump the EKF follows it (no outlier gate yet) |
| 33-F.3 | Test: a short loss of lidar matching keeps a usable pose from odometry and IMU | Done 2026-12-12: with AMCL frozen 3.5 s (0.5 m of travel) the EKF stayed within the 0.25 m goal tolerance in 3 of 3 runs (0.01 to 0.13 m); the stale AMCL pose was 0.52 to 0.61 m off. Open-loop coast, because Nav2 aborts when AMCL stops. A short freeze only |

### 33.2 Fiducial markers at known spots (item 3)

| Task | Work | Status |
|---|---|---|
| 33-K.1 | Place AprilTag markers at known poses in the simulated warehouse | Done 2026-12-12: two tag36h11 boards (0.5 m tag, collision geometry) in the default scene at the places of `config/tags.yaml` (2.2 m ahead of the dock; 2.0 m beyond the aisle A stop); the same file gives the localizer their known poses. They are new obstacles in the scene; `docs/tag_localization.md` |
| 33-K.2 | Correct the pose when a marker is seen; record each correction | Done 2026-12-12: `apriltag_ros` plus `tag_localizer` correct AMCL through `/initialpose` when a tag differs from it by 0.20 m or 0.10 rad (threshold from a measurement of 28 sightings); each correction and rejection is a JSON line on `/vlm_nav/tag_correction` and in a file in the container. Not shown in the gateway |
| 33-K.3 | Test: a drifted pose is corrected at a marker to within the goal tolerance | Done 2026-12-12: 6 wrong poses of 0.44 to 0.60 m given to AMCL with the robot standing still, at two tags: all 6 corrected to under the 0.25 m goal tolerance (final error at most 0.124 m), median 1.24 s; without the localizer all 6 stayed. Stationary and simulation only |

### 33.3 Uncertainty reporting (item 6)

| Task | Work | Status |
|---|---|---|
| 33-U.1 | Publish a localization uncertainty value (from the filter or from AMCL particle spread) | Done 2026-12-12: `uncertainty_m = hypot(AMCL spread, distance moved since its last update)` and the same for heading; published as `/vlm_nav/localization_uncertainty_m` (5 Hz) and in the health JSON; `docs/localization_uncertainty.md` |
| 33-U.2 | Feed this value into the localization health monitor (section 30.2, task 30-L.1) in place of the particle spread alone | Done 2026-12-12: the spread rule and a new `uncertain` warning level use the combined value; limits from a 1697-sample recording (largest normal gap 0.071 m, value 0.287 m). Particle spread itself is still not read |
| 33-U.3 | Test: a rise in uncertainty triggers the health flag before the pose is wrong | Done 2026-12-12: unit tests (14) and 3 live runs: the warning rose 1.0 to 1.9 s before the latched fault, before the 0.25 m tolerance in 2 of 3 runs (0.005 m late in the third). Not guaranteed; documented |

### 33.4 Visual localization against stored photos (item 2, later option)

Not planned now. Would match a live image to the photo index (section 21) for a second position estimate.

### 33.5 Loop closure and drift correction (item 4, later option)

Not planned now. Needed for the longest missions in section 28.

### 33.6 Map maintenance over time (item 5, later option)

Not planned now. Builds on the moved-object record in section 29.1.

### 33.7 Indoor and outdoor handoff (item 7, later option)

Not planned. Needs GNSS and a site with outdoor areas.

### Done when
The fused pose is compared with AMCL in the benchmark, a fiducial correction brings a drifted pose back within
tolerance, and the health monitor uses the uncertainty value; each with a recorded test.

## 34. Perception practices (approved 2026-12-01)

Perception items for industrial use that are not yet in the plan. Items 1, 3, 5, and 7 are planned now.
Items 2, 4, 6, and 8 are later options. Section 34.9 (a benchmark container) was added later as an option.

### 34.1 Camera calibration and extrinsics check (item 1)

| Task | Work | Status |
|---|---|---|
| 34-C.1 | Check the camera calibration and the camera-to-base transform at start; refuse to run the depth pipeline if they fail a set tolerance | Done 2026-12-12: `camera_check` at launch compares the camera info and the camera to base transform with `config/camera.yaml` and fits the floor in the depth image against the transform; a failure leaves the depth layer out of both costmaps and makes the agent refuse sightings with a reason code (`docs/camera_check.md`). Tolerances chosen, not measured on a robot |
| 34-C.2 | Record the check result in the run index | Done 2026-12-12: each start check is kept as a file in the store and indexed in `camera_checks` (time, result, reason code, floor numbers, problems); also on the gateway status and the topic `/vlm_nav/camera_check`; `runindex camera-checks` lists them |
| 34-C.3 | Test: a perturbed transform in simulation is refused at start with a reason code | Done 2026-12-12: with the transform tree perturbed in the simulator (5 cm up, 5 cm forward, 3 degrees pitch, 3 degrees roll) the start check refused in 4 of 4 with `CAMERA_EXTRINSICS_MISMATCH`, the depth layer was off in both costmaps and the agent refused a look; 2 cases inside the tolerance passed. Floor test alone sees height, pitch, roll only |

### 34.2 Calibrated confidence (item 3)

| Task | Work | Status |
|---|---|---|
| 34-CC.1 | Measure how the detector's confidence matches accuracy on the labelled frames | Done 2026-12-12: 26 labelled frames, 3 answers each through the mission classification prompt (`scripts/runtime/confidence_calibration.py`, `docs/confidence_calibration.md`): the model gives only 0, 0.85 or 0.98; it is right on 66% of its 0.98 answers and 0% of its 0.85 answers, so the number carries no graded information |
| 34-CC.2 | Report whether the 0.75 confirmation threshold corresponds to the intended accuracy; change it only with the measurement | Done 2026-12-12: 0.75 corresponds to no accuracy level: every threshold from 0.01 to 0.85 gives the same decisions (precision 0.56, recall 0.82 per answer). Threshold left at 0.75: the data (3 frames at 0.85) is too thin to move it to 0.9, and the agent path does not use it (`docs/confidence_calibration.md`) |

### 34.3 Open-vocabulary detector comparison (item 5)

| Task | Work | Status |
|---|---|---|
| 34-OV.1 | Test a fast open-vocabulary detector on the same labelled frames as the VLM | Done 2026-12-12: OWLv2 base (`google/owlv2-base-patch16-ensemble`) on the 26 labelled frames, query 'a photo of a red chair' (`scripts/runtime/owl_benchmark.py`, separate venv; `docs/open_vocabulary.md`) |
| 34-OV.2 | Compare accuracy and latency; record the result in validation | Done 2026-12-12: OWLv2 ranks poorly here (AUC 0.73; every positive kept means 11 of 15 negatives pass); 0.14 s median against about 0.24 s for the VLM, 0.8 GB GPU; the VLM at frame level: 9 of 11 found, 7 of 15 false |
| 34-OV.3 | Decide whether the fast detector screens frames and the VLM confirms only candidates. Decision is recorded, not assumed. | Done 2026-12-12: decision recorded: do not screen with OWLv2. At full recall it rejects only 4 of 15 empty frames, which saves about 0.06 s per frame and costs 0.14 s, so the search gets slower |

### 34.4 Synthetic data for hard cases (item 7)

| Task | Work | Status |
|---|---|---|
| 34-SD.1 | Generate labelled simulator images of partly hidden chairs | Done 2026-12-13: 560 labelled frames (colour, aligned depth, label) of the red chair behind a low box or a tall panel, 5 bearings x 4 distances x 2 headings x 7 sideways offsets (`scripts/dev/synth_occlusion.py`, `docs/synthetic_occlusion.md`); the label is the measured share of the chair still visible (85 hidden, 465 partly hidden, 10 clear). One chair pose and background only |
| 34-SD.2 | Measure recall on real labelled frames before and after adding the synthetic set | Done 2026-12-13: the agent's look step on the 26 real frames: precision 1.00, recall 0.55 (6 of 11), the same at every partly-hidden threshold from 0.05 to 1.01, so tuning on the 560 synthetic frames changes nothing there; on the synthetic frames the current 0.15 is the best setting (1 wrong sighting; rule off: 26). The misses are the identity check (`docs/synthetic_occlusion.md`) |
| 34-SD.3 | Keep synthetic and real results separate in the report | Done 2026-12-13: `occlusion.md` reports the real frames and the synthetic frames in separate tables, never pooled; synthetic truth is from the simulator |
| 34-SD.4 | Improve the identity check for partly hidden chairs (a chair 50 to 95% visible is called "red rectangular object" about half the time); keep decoy precision, check on the real frames | Later option |

### 34.5 Tracking across frames (item 2, later option)

Not planned now. Would let an agent confirm a sighting over time with an ID.

### 34.6 Robustness to lighting (item 4, later option)

Not planned now. Would test detection under simulated lighting changes.

### 34.7 Lidar and camera fusion (item 6, later option)

Not planned now. Would combine lidar and depth for range where depth is invalid.

### 34.8 Perception monitoring (item 8, later option)

Not planned now. Would track detection and depth-validity rates over runs and flag drift.

### 34.9 Benchmark container for heavy perception tools (added 2026-12-13, later option)

Story: as a developer, I want the OWLv2 comparison (and any later heavy model test) to run in its own container so that
anyone can reproduce it, without torch and CUDA (about 6 GB) going into the ROS image that the application, simulation
and gateway share. Decided 2026-12-13: a new container, not an existing one. Not planned now: OWLv2 is not adopted
(`docs/open_vocabulary.md`), so the venv `.venv-owl` (in the project folder, git-ignored) is enough until someone needs to reproduce it.

| Task | Work | Status |
|---|---|---|
| 34-BC.1 | Write `docker/benchmark.Dockerfile` (CUDA, torch, transformers) as a separate image, not derived from the ROS image | Later option |
| 34-BC.2 | Add a compose service under a `benchmark` profile that `up` never starts; mounts: labelled frames read-only, output folder, Hugging Face cache volume; same GPU override as the other services | Later option |
| 34-BC.3 | Run `scripts/runtime/owl_benchmark.py` in it and check that the numbers match the venv run (median time, scores) | Later option |
| 34-BC.4 | Document the command in `docs/open_vocabulary.md` and the developer guide; the ROS image size is unchanged | Later option |

### Done when
The camera check refuses a bad transform at start, the confidence threshold is backed by a measurement, the fast detector
decision is recorded with its numbers, and synthetic-data recall is reported separately from real-frame recall.

## 35. Delivery order (decided 2026-12-01)

The order in which the work is done. Earlier sections say what; this section says when. The benchmark
(epic 11) is second, so every later change is measured against it.

| Order | Work | Section | Why this position |
|---|---|---|---|
| 1 | Reliability fixes: SLAM in simulation (open), second chair layout, decoy case, default model tag | 17 | The benchmark would measure known failures |
| 2 | Benchmark and CI: scenarios, headless trials, smoke test in CI, full run on the local GPU machine | 18 (epic 11) | Gives the baseline every later change is measured against |
| 3 | Run index and journal in SQLite; rebuild command; position view | 20, 23 | Stores the benchmark results and the history |
| 4 | Tabbed page, stage 1 (shell and status bar) | 24 | The single operator screen |
| 5 | Photo and mission search | 21 | Needs the index from step 3 |
| 6 | Agent path hardening: envelope at start, per-search limit, stop latency, per-action approval | 28 | Safety before wider use |
| 7 | Mid-run correction with approval | 22 | Done 2026-12-07 (simulator runs of `goto_zone` 2026-12-07 and `return_home` 2026-12-08) |
| 8 | Depth upgrade: costmap plugin, depth accuracy study, OAK-D recording | 10 (epic 10) | Largest change; measured against the benchmark |
| 9 | Navigation, localization, perception, control, and path planning items | 30–34 | Each measured against the benchmark |
| 10 | Web-for-robotics practices | 27 | Roles, tracing, privacy, accessibility |
| 11 | Map view and Foxglove layout | 25, 26 | Presentation; needs the tabbed page |
| 12 | Demo video, showcase post, README | 18 (epic 15) | Last, so it shows the measured result |

Optional items (sections 19, 29.4 edge measurement after the benchmark, 33.4–33.7, 34.5–34.8, 31.4–31.7,
32.4–32.7, 30.5–30.6) are done only if time remains after step 12.
- 2026-12-03: after short trials (slow, one near-target failure) the two-sighting rule on gateway missions was made
  optional (`AGENT_TWO_SIGHTINGS=1`) and off by default. The loopback profile stays.
- 2026-12-03: full version-2 benchmark on commit d44a2f6: 16 of 18 over three sessions (two jams near obstacles).
  Published in the README; replaces 17 of 18, measured on earlier code. Jam fixes are open.
- 2026-12-03: both benchmark jams analysed; wheel-slip check in the back-out and viewpoint search from a tight spot
  added. Unit-tested and built, not yet run in motion.
- 2026-12-04: the two failed trials rerun on the jam-fix build (orange cone passed, sitting person failed at the step
  limit). Counted with reruns: 17 of 18; original run 16 of 18.
- 2026-12-04: seated person refused as "partly hidden" traced to wall depth beside the outline; rule changed. One
  three-object run then finished (921 s). Demo GIF recorded. Benchmark not rerun on this change.

- 2026-12-04: agent steps published while the mission runs; GPU-profile runs refused while the model is on the CPU
  (`MODEL_NOT_ON_GPU`). Unit-tested and built; no mission driven on this build.
- 2026-12-04: live agent steps verified through the agent API. Found: the gateway web page starts fixed-route
  missions, not agent missions; connecting it to the agent is open.
- 2026-12-04: mission page connected to the agent. Checked with a mock robot in a headless browser; not yet run
  from the page in the simulator.
- 2026-12-08: the reviewer role was tested live (reviewer PIN set in `.env`): reads 200, every changing route 403, audit lines written, page controls hidden.
- 2026-12-08: the mission page ran two agent missions in the simulator (red chair, orange cone), both to done with a report; the map was watched during the second (25-V.6).
- 2026-12-04: CI runs two mock-world missions through the gateway, bridge, and agent loop (task 11.5).
- 2026-12-04: depth layer step 1: `vlm_nav_costmap` core and gtests, with a CI job. Benchmark postponed.
- 2026-12-04: depth layer steps 2 and 3: plugin in both costmaps, `DEPTH_LAYER` switch, application memory 1 GiB.
- 2026-12-04: depth layer step 4: goals driven beside the cone with the layer on and off.
- 2026-12-04: full version-2 benchmark with the depth layer (src of commit 656f458): 18 of 18 in one session.
  Published in the README.
- 2026-12-04: the back-out checks the depth layer for low obstacles. Unit-tested and checked parked; not driven.
- 2026-12-04: back-out driving test in simulation, three runs passed. Task 10.1 closed for simulation.
- 2026-12-04: task 28-G.1: each search action limited to 3 minutes, in the agent loop and on the robot.
- 2026-12-04: task 28-G.2: stop latency measured in simulation; the search limit run with the robot moving.
- 2026-12-04: task 28-G.3: operating envelope file, checked when the agent starts.
- 2026-12-04: tasks 28-G.4, 28-G.6, 27-S.3. Found and fixed: a stop arriving while a goal was being accepted did
  not cancel it. Found, open: a login expires after 30 minutes, shorter than the 40-minute mission limit.
- 2026-12-04: a login valid when a mission run begins now stays valid until the run ends (operator chose this).
- 2026-12-04: task 28-G.7: failure categories in the benchmark; the mission log records whether Stop cancelled a
  motion.
- 2026-12-05: task 28-G.5: optional approval of each agent action, with "Approve all remaining".
- 2026-12-05: tasks 32-W.1 and 32-W.2: command watchdog, gateway lease, and restart on a dead bridge.
- 2026-12-05: task 32-W.3 added: check of the start position after a restart.
- 2026-12-05: task 32-W.4 added: Nav2 bring-up after an application restart, found while testing 32-W.3.
- 2026-12-05: section 20: run index built (20.1 to 20.8, 20.10, 20.11); tasks 20.12 and 20.13 added for the rest of its done condition.
- 2026-12-05: task 20.12 checked with one simulation mission.
- 2026-12-05: task 20.13: benchmark results are kept in the store and indexed.
- 2026-12-05: section 21 phase B: photo search built as an optional service.
- 2026-12-05: section 21 phase C: mission search.
- 2026-12-14: recording on at the 2 GiB memory limit: a 443 s mission finished `done`, peak 1.116 GiB, recording 238.7 MB, no out-of-memory event (run_recording.md).
- 2026-12-14: epic 3 closed in simulation: Spanish and English voice end to end (40 clips), gateway route, browser capture, GPU memory and latency with the vision model loaded (voice_e2e.md). Real Spanish speech, a real microphone and a phone were not tested.
- 2026-12-14: epic 4.2 closed in simulation: relation accuracy measured (84% left or right, 77% nearer or farther; depth and boxes are used for relations); a second look at refused partly hidden chairs tried and not adopted (recall 0.55 unchanged, one decoy accepted).
- 2026-12-14: epic 6 and section 12 done in simulation: flow graph, handoff strip and replay of stored missions (event lists are saved with each mission), checked in the real page on a mock robot (flow_view.md).
- 2026-12-16: the port-8000 dashboard moved into the Navigator tab (owner's request): old page deleted, port 8000 redirects to the tab and keeps serving data; ROS 2 graph unchanged; 7 browser tests added.
- 2026-12-16: epic 39: 49 browser tests against the real page on the mock robot (48 pass, 1 strict expected failure), 39-T.1 to 39-T.8 done, CI job written and not yet run. Three page findings recorded in 39-T.2, 39-T.4 and 39-T.6; the page was not changed.
- 2026-12-15: epic 40 done: `docs/openapi.yaml` describes every gateway route; `test_openapi.py` fails on a route missing from the file or only in it. The unknown mission answers 409, not 404 (documented as it is).
- 2026-12-15: 10.4 repeated with the start heading fixed (`/pose` now returns the heading; `--start-heading`): off 8 of 10, on 5 of 10, false first look 1 of 10 against 3 of 10. The heading is not the cause; the mechanism is still unknown; tools stay off (docs/depth_tools.md).
- 2026-12-14: 10.4 follow-up, no mission: false "yellow box" sightings come from the detector on warehouse pictures (12 of 15 sweeps from the start pose; one heading gave 10 of 10) and the start heading is not fixed or recorded by the benchmark; the on/off gap itself is still unexplained (docs/depth_tools.md).
- 2026-12-14: 26-F.5 closed with the Foxglove GIF only (docs/media/foxglove_mission_demo.gif); the owner left the tabbed page out for now.
- 2026-12-14: phone test closed: the owner reported that everything worked on the phone (page, replay, handoff, voice) and in Foxglove (a recorded mission); details not recorded.
- 2026-12-14: 29-B.3 closed: the owner opened a recorded real mission (213 MB, 385 s) in Foxglove Studio and it plays.
- 2026-12-14: 10.4 comparison, 10 trials each on `yellow-box-far`: tools off 9 of 10, tools on 3 of 10; no depth tool was called, 7 of 8 failures are a false first sighting 2 m from the start; cause not found, tools stay off (depth_tools.md).
- 2026-12-14: 10.5 and 29-V.2 done for the simulated OAK-D: rosbag recorded and replayed in the ROS container, depth error from the file alone; real-camera recording is optional (rosbag.md).

## 36. Free-form instructions and any object (proposed 2026-12-06)

Goal: the operator types an ordinary sentence, in English or Spanish, naming any object or place, and the robot either
does it or says plainly what it did not understand. The warehouse, its zones and its objects can change without a code
change.

### 36.1 What is wrong today (measured 2026-12-06)

- "check aisle A for the red chair, then come home" is refused. The model answered `"attributes":{"color":"red"}`
  (an object, not a list) and `"relation":"on","relation_to":"aisle A"` three times out of three; the check reports
  "attributes must be a list of at most 4 words", which blames the sentence. "find the red chair and come home" passed
  three times out of three. The page's own placeholder is the failing sentence.
- A label may only be lower-case a to z, digits and spaces, up to 40 characters (`agent_goal._WORDS`). Spanish
  accents and "ñ", hyphens ("t-shirt") and apostrophes are refused, so "señal" or "caja de herramientas" may fail.
- The model prompt has one example (a blue barrel, a central crossing). The zone list comes from `zones.yaml`, which has
  two zones; a place the model names that is not a zone ("aisle A") has no meaning for the robot.
- The identity check knows 13 object classes (`perception.CLASS_GROUPS`). For any other object it falls back to a text
  comparison by the model. How well that works has not been measured.
- Not measured: how the system treats requests it cannot do (pick up, clean, drive 5 m left), unclear sentences, typos,
  or text that tries to change the rules.

### 36.2 Rules that stay

The validated goal keeps its limits: at most 8 targets, 6 end actions, 4 attributes, known zones only, the operating
envelope (28-G.3), the operator's approval before the robot moves, and the stop button. The parser may repair the model's
formatting; it may not invent a place, an object or an action that the sentence does not say. Anything repaired or
ignored is shown to the operator before approval; nothing is dropped silently.

### 36.3 Phase A: measure first (no robot)

| Task | Work | Status |
|---|---|---|
| 36-A.1 | Sentence set `benchmark/sentences.json`: 30 sentences in this first version (about 60 later), English and Spanish, with the goal each should give, in groups: plain find; with a place ("check aisle A for"); colour, size or state; relation (on, near, next to, behind); several objects; end actions (come home, go to a zone, turn around); objects outside the 13 known classes; typos; long or rambling text; unsupported requests; text that tries to change the rules | Done 2026-12-06 |
| 36-A.2 | Runner that sends each sentence through the real model prompt and parser and scores: goal accepted, goal equal to the expected one, unsupported request refused with a clear reason. Three runs per sentence, so model variation shows | Done 2026-12-06 |
| 36-A.3 | Baseline result in `docs/validation.md`, with the failures listed by group | Done 2026-12-06 |

### 36.4 Phase B: read the model's answer more tolerantly

| Task | Work | Status |
|---|---|---|
| 36-B.1 | Accept the common wrong shapes: attributes as an object (use its values), as a string, or longer than 4 (keep the first 4, and say so) | Done 2026-12-06 |
| 36-B.2 | Labels in any language: letters with accents, hyphen, apostrophe, digits; still no control characters, quotes, slashes or markup, and a limit of 40 characters; labels used in file names are made safe | Done 2026-12-06 |
| 36-B.3 | A relation to a known zone is left out and noted (a place cannot be checked). A relation to anything else that is not an earlier target stays refused, and the retry (36-B.4) is asked to fix it; a field naming a place on a target (zone, location, aisle) is left out and noted. As built; the goal has no step before the search, so a zone is never turned into one | Done 2026-12-06 |
| 36-B.4 | One retry: when parsing fails, the model is shown its answer and the reason and asked once for corrected JSON; no second retry | Done 2026-12-06 |
| 36-B.5 | Prompt examples are built from the current zone list and two or three different objects, so one example does not pull every answer toward it | Done 2026-12-06 |
| 36-B.6 | Tests for each repair, for the safe-label rule (including an attempt to leave the photo folder), and for each rule in 36.2 | Done 2026-12-06 |

### 36.5 Phase C: tell the operator what was understood

| Task | Work | Status |
|---|---|---|
| 36-C.1 | The approval card says in plain words what the robot will look for, what it will do afterwards, and what it ignored or repaired, and why | Done 2026-12-06 |
| 36-C.2 | A request the robot cannot do (pick up, clean, move something, drive a set distance, change its rules) is refused before the model is asked, saying what the robot can do (reason code `TASK_UNSUPPORTED`). As built, a verb counts only at the start of a clause; a sentence that mixes a find with an unsupported part is refused whole. Also built: an end action or relation the sentence gives no word for is left out and noted; a state word ("sitting") the goal lacks is reported | Done 2026-12-06 |
| 36-C.3 | An unclear sentence (no object found) gives an example that fits the current scene, and the page placeholder shows a sentence that passes | Done 2026-12-06 |
| 36-C.4 | Re-run on the Phase A set and on a held-out set `benchmark/sentences_heldout.json` (34 sentences written before they were run; never used to tune): goal accepted and equal to the expected one must rise, and no unsupported or rule-changing sentence may be accepted | Done 2026-12-06 |

### 36.6 Phase D: objects the robot has not been tuned for

| Task | Work | Status |
|---|---|---|
| 36-D.1 | Held-out objects: about 6 objects added to the simulated warehouse that are not in the 13 classes (for example a toolbox, a ladder, a backpack, a fire extinguisher), each with a similar-looking decoy; the models used need a licence check first | Done 2026-12-06 (as built: 12 models from boxes, cylinders and spheres made by `scripts/dev/make_heldout_models.py`, so no licence to check; not yet placed in the launch file) |
| 36-D.2 | Offline first: the detector and the identity check on photos of those objects (no robot), measured as in 34.2: accepted correct, accepted wrong (decoy), refused correct | Done 2026-12-06 |
| 36-D.3 | For an object outside the 13 classes, decide how the identity check is made and how a result the check cannot be sure of is shown (see questions below) | Done 2026-12-06 (as built: the photo record says whether the description named the object; nothing else changes) |
| 36-D.4 | Live trials of the held-out objects through the gateway, three each, as in the 18-trial benchmark; needs the operator's approval for robot motion | Done 2026-12-07 (16 of 18 trials found the object; see validation) |

### 36.7 Phase E: a changed scene

| Task | Work | Status |
|---|---|---|
| 36-E.1 | A short guide: how to add objects to the world, zones to `zones.yaml`, and a map, and which files then change (none in `src/` for zones and objects) | Done 2026-12-07 (docs/guide_changed_scene.md; the object list moved out of `sim.launch.py` into `src/vlm_nav_sim/config/objects.yaml`, so objects are data too) |
| 36-E.2 | Test: a second zone file and a second world, nothing else changed; the sentence set is re-run with that file and the prompt, the zone check and the envelope follow it | Done 2026-12-07 (offline, plus the second object file checked in the running simulation; see validation) |
| 36-E.3 | Re-run the 18-trial benchmark; it must stay at 18 of 18, or the change is not kept | Done 2026-12-07 (18 of 18 on the second run, after a fix; see validation) |

### 36.8 Questions for the operator (answers change Phases C and D)

1. A request that cannot be done or is unclear: refuse with a reason (proposed), or ask one clarifying question first?
2. An object whose identity the check cannot name: store it as "unverified" and say so (proposed, as photo search
   already does), or refuse to store it? **Decided 2026-12-08:** a choice per mission, made when the mission is created:
   `flag` (the default: use the sighting and mark it in the report) or `ask` (ask the operator before storing it; a
   denied sighting is dropped and the search goes on). The page has a checkbox in the composer.
3. Languages: English and Spanish only, or any language the model reads?
4. New simulation objects: use free models with a compatible licence (proposed), or objects built for this project?

### Done when

Phase A and C show the sentence set accepted and correct at a rate recorded in `docs/validation.md`, with no
unsupported or rule-changing sentence accepted; the held-out objects are measured offline and live with failures
listed; a changed scene needs no code change; and the 18-trial benchmark still passes.

## 37. Localization accuracy and recovery (added 2026-12-14)

Added at the owner's request. All three parts are done in simulation. Live runs that move the robot need the operator's
approval. The error script and the first recorded drives are done.

### 37.1 SLAM and localization accuracy report

| Task | Work | Status |
|---|---|---|
| 37-A.1 | Fixed routes, including one that returns to its start so a loop can close; record the true pose, the SLAM pose and the AMCL pose on each run | Done 2026-12-14 (six drives, simulation; [trajectory_error.md](trajectory_error.md)) |
| 37-A.2 | Script for absolute trajectory error (ATE) and relative pose error (RPE) against the true pose, with unit tests | Done 2026-12-14 ([trajectory_error.md](trajectory_error.md); run on the EKF recordings and on six drives with SLAM) |
| 37-A.3 | Report over several runs: ATE and RPE for SLAM and AMCL, map error against the world, and the effect of loop closure; limits stated | Done 2026-12-15: ATE, RPE and map error reported 2026-12-14; loop closure on and off compared on three double-loop drives (small effect) |

### 37.2 Kidnapped-robot test

| Task | Work | Status |
|---|---|---|
| 37-K.1 | Script that moves the robot in the simulator to a new pose without telling the localization | Done 2026-12-16 (`scripts/dev/kidnapped_robot.py move`; [kidnapped_robot.md](kidnapped_robot.md)) |
| 37-K.2 | Measure whether the health monitor detects it, how long it takes, and that the robot stops and the mission pauses | Done 2026-12-16 in simulation: of 54 moves, 18 detected and paused, 16 marked the stop done in the wrong place; 0 of 18 mid-drive moves detected ([kidnapped_robot.md](kidnapped_robot.md)) |
| 37-K.3 | Try recovery (global re-localization or an AprilTag sighting) and record success rate and time over several poses | Done 2026-12-16 in simulation: tags 6 of 6 up to 1.4 m and 0 of 4 from 2 m; global relocalization 1 of 12 ([kidnapped_robot.md](kidnapped_robot.md)) |

### 37.3 EKF in the Nav2 loop and AprilTag correction while driving

| Task | Work | Status |
|---|---|---|
| 37-F.1 | Switch to let Nav2 use the EKF pose, off by default, with one owner for each transform | Done 2026-12-18 (launch argument `nav_pose` (amcl or ekf), compose `NAV_POSE`; with `ekf` the EKF publishes `map -> odom` dated 0.1 s ahead and AMCL's transform is off; `pose_source.py`, [ekf_in_nav2.md](ekf_in_nav2.md)) |
| 37-F.2 | Same routes with the switch off and on: pose error, goal error and failed drives; keep it only if the numbers support it | Done 2026-12-18 in simulation: healthy drives, 18 each: no difference (goal error 0.222 and 0.234 m, 18 of 18 arrivals both); AMCL stopped for 3.5 s mid-drive, 12 each: Nav2 on AMCL ends within 0.25 m in 0 of 12, on the EKF in 10 of 12, but the localization monitor still refuses every arrival. Kept as a switch, off by default; the first run with the EKF aborted 3 of 18 drives on a transform that was not dated ahead (fixed) |
| 37-F.3 | AprilTag correction while the robot drives: corrections accepted and refused, and pose error before and after | Done 2026-12-19 in simulation (32 drives, Nav2 on AMCL and on the EKF): at 0.6 and 1.0 m wrong, 7 of 8 drives corrected to within 0.25 m, against 0 of 8 without the localizer; at 2 m wrong the tag never came into range, so nothing was corrected (the 1.5 m guard was not reached); the localization monitor stopped 5 of the 7 corrected drives at 0.6 and 1.0 m wrong as a jump, rule not changed ([tag_localization.md](tag_localization.md)) |

### Done when

The accuracy report, the kidnapped-robot results and both comparisons are recorded in `docs/validation.md` with their
limits, and the 18-trial benchmark still passes with any change that is kept.

## 38. Live updates on the operator page (added 2026-12-14)

Added at the owner's request. The mission page asks for new data on a timer: mission events every 1 s, status and robot
position every 5 s. The gateway now pushes these instead (built and measured 2026-12-18). The camera stream is already
continuous and does not change. Server-sent events, since the data goes one way and commands stay as they are. Polling
stays as the fallback.

| Task | Work | Status |
|---|---|---|
| 38-L.1 | Gateway route that streams mission events, status and robot pose as server-sent events, behind the same PIN session and roles, with a limit on open streams | Done 2026-12-18 (`GET /api/stream`, `event_stream.py`: events with their number as the id, `status` and `position` when they change, a `ping` every 5 s, at most 8 open streams; "robot pose" is the start-position report, as the page polled it; the event log now numbers events inside its lock) |
| 38-L.2 | The page reads the stream, reconnects without losing events (last event number), and falls back to polling | Done 2026-12-18 (`EventSource` in `mission.js`; the timers run only while the stream is not open; an event already taken is ignored; events of another mission are ignored; 12 s without any event and it polls again) |
| 38-L.3 | Tests: no access without a session, reconnect without gaps, a slow or closed client does not delay a mission or Stop | Done 2026-12-18 (14 server tests and 6 browser tests: blocked, refused and dropped streams; the main ones were run against a broken version and failed) |
| 38-L.4 | Measure the delay from event to page, with polling and with the stream; record it in `docs/validation.md` | Done 2026-12-18 (60 events each: median 624 ms with polling, 1 ms with the stream) |

### Done when

The page shows events, status and pose from the stream, the tests pass, and the measured delay is recorded.

## 39. Browser end-to-end tests (added 2026-12-14)

Added at the owner's request. The tests drive the real operator page in a browser against the mock robot, with no
simulator. Playwright (Python) drives Chromium. Built 2026-12-16, 49 tests; only the first CI run is open; see `src/vlm_nav/test/e2e/`.

| Task | Work | Status |
|---|---|---|
| 39-T.1 | Test setup: start the gateway with the mock robot and a test PIN, one command, screenshots and a trace kept on failure | Done 2026-12-16 (`src/vlm_nav/test/e2e/conftest.py`: a gateway on a free port per test, a slow mock robot, a screenshot and a trace in `artifacts/e2e/<test>/` on a failure; one command: `PYTHONPATH=src/vlm_nav python -m pytest src/vlm_nav/test/e2e`; the tests skip when Playwright or Chromium is missing) |
| 39-T.2 | Login: right PIN, wrong PIN, rate limit, expired session, logout | Done 2026-12-16 (6 tests, also the reviewer PIN. **Finding:** when the server has forgotten the login, the page keeps showing the app with the pill "connected"; the next action only gives the toast "Log in with your PIN first." and the page does not go back to the PIN form. The test records this as it is; the page was not changed) |
| 39-T.3 | Mission: type a task, check the plan, approve, run to done, open the report preview; also deny and cancel | Done 2026-12-16 (5 tests: stops in order, approve and run to done, report preview and the PDF behind it, deny then end, a second mission afterwards) |
| 39-T.4 | Safety: STOP by button and Escape, resume, per-action approve and deny, mid-run correction | Done 2026-12-16 (12 tests: STOP by button, Escape also from another tab, resume, per-action approve, deny, approve all and the STOP on the approval card, a correction approved and denied in mid-run, words that are no correction. **Finding:** a Resume pressed while the stopped run is still unwinding is undone, and the mission pauses again) |
| 39-T.5 | Manual drive: it stops on release, on leaving the button and on page close | Done 2026-12-16 (7 tests, buttons and arrow keys: heartbeats while held; a zero and then silence on release, on lost focus and on page close. Dragging off the button does not stop the robot, because the page captures the pointer; lifting anywhere does) |
| 39-T.6 | Roles: a reviewer sees the data and has no control that changes anything | Done 2026-12-16 (6 tests: a reviewer sees the mission; Run, STOP, Create and Save settings are refused with 403; no manual drive card. **Finding:** the page still shows a reviewer Create, the microphone and Run; kept as a strict expected failure until the page hides or disables them. **Fixed 2026-12-18:** the page puts the role on `<body>` and `mission.css` hides the 20 controls whose request the gateway refuses for a reviewer; STOP stays; the expected failure is now a plain test, plus one that an operator still has them all) |
| 39-T.7 | Failures: gateway unreachable, mission failed, rejected input, voice not connected, microphone refused | Done 2026-12-16 (6 tests: gateway unreachable, a stop that cannot be reached, a plan with a place not on the map, an empty task, speech service down, microphone refused) |
| 39-T.8 | Voice with a fake microphone, photo search and replay tabs, and phone width with no horizontal scroll | Done 2026-12-16 (6 tests: Chromium's fake microphone into a stand-in speech service, the text fills the box and creates nothing; photos tab; replay event by event; no sideways scroll at 320 and 390 px on the login and all four tabs) |
| 39-T.9 | Run the tests in CI | Done 2026-12-16 (job `browser` in `.github/workflows/ci.yml`; green on GitHub in run 49846645323 at `bb49d74`: 70 passed, 1 expected failure) |

### Done when

The tests pass in CI on a clean checkout.

## 40. OpenAPI description of the gateway (added 2026-12-14)

Added at the owner's request. Done 2026-12-15.

| Task | Work | Status |
|---|---|---|
| 40-O.1 | OpenAPI file for the gateway routes: request and reply shapes, error codes, login and role of each route | Done 2026-12-15 (`docs/openapi.yaml`, OpenAPI 3.1: all 56 operations on 55 paths, 41 always present and 15 that exist only with the navigator or photo option; reply shapes are exact for status, login, missions and errors and loose (`additionalProperties`) where the robot, the speech service or the navigator answer; an independent OpenAPI validator was not run) |
| 40-O.2 | Test that fails when a route is missing from the file, or is in the file and not in the gateway | Done 2026-12-15 (`test_openapi.py`, 6 tests: routes both ways, the option-only routes, roles, references, every reason code listed, and the statuses of 15 real answers) |
| 40-O.3 | Link it from the README | Done 2026-12-15 ("Test the API" section) |

### Done when

Every gateway route is described and the test passes.

## 41. TypeScript for the operator page (added 2026-12-14; done last)

Added at the owner's request. It starts only after the other pending work, including the browser tests of section 39,
which show that the page still behaves the same.

| Task | Work | Status |
|---|---|---|
| 41-S.1 | TypeScript build with strict checks, inside the container build and CI | Pending |
| 41-S.2 | Convert the page scripts one at a time, starting with the map view; types for replies follow the OpenAPI file | Pending |
| 41-S.3 | Browser tests of section 39 pass unchanged after the conversion | Pending |

### Done when

No hand-written page script is left in plain JavaScript and the browser tests pass.

## 42. The 18-trial benchmark fell to 11 of 18 (found 2026-12-21)

The benchmark of epic 11 was run on the merged code for the first time since 2026-12-07: 11 of 18 passed, where 18 of 18
did before ([validation.md](validation.md), last section; [README](../README.md)). Five of the seven failures cite the
lidar-versus-map arrival check. Section 36 says the 18 must hold for any change that is kept, so this is open until the
cause is known.

| Task | Work | Status |
|---|---|---|
| 42-B.1 | Run the 18 trials on the current code and record the failures from the journals | Done 2026-12-21 (11 of 18; `benchmark/mission-18-2026-12-21/`) |
| 42-B.2 | Find the cause: the same 18 with `VLM_SCAN_CHECK=0` for comparison. Needs the owner's approval, because it switches a safety check off for the run | Pending (owner's decision; not run) |
| 42-B.3 | Examine the two failures with no check message (red chair trial 2, orange cone trial 3) and the 0.29 m tag correction at the start of cone trial 3 | Pending |
| 42-B.4 | Fix what the cause needs (for example a limit measured on the benchmark scene, or the two tag boards and the objects added to the map). A change to the check's limits is the owner's decision | Pending |
| 42-B.5 | Re-run the 18 trials; the result must be back to 18 of 18 on defaults, or the cause is stated | Pending |

### Done when

The 18 trials pass on the shipped defaults again, or the owner accepts a stated lower result and the reason.
