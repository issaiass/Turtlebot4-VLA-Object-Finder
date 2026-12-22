# Backlog by status

Made by `scripts/dev/make_backlog.py`; [plan.md](plan.md) stays the source of truth.
Epics 20 to 42 are read from the task tables of the plan, so their status follows it.
Epics 1 to 12, R and 19, and every user story, are written in the script, because the plan does
not hold them as tables: edit them there. A test (`test_backlog.py`) fails when this file differs
from what the script makes from the plan, so run `python3 scripts/dev/make_backlog.py` after a
plan change. Epics "R" and "12" group items the plan does not number as epics.

## Epics

| Epic | Name | User story: As ... | Status | Done | Pending | Later |
|---|---|---|---|---|---|---|
| 1 | Baseline and measurement | a developer, I want measured baselines so that changes can be compared | **Done** | 1 | 0 | 0 |
| 2 | Mission core and reasoning (with 2.3) | an operator, I want to give a task and have the robot carry it out | **Done** | 2 | 0 | 0 |
| 3 | Audio and voice | an operator, I want to speak my task in Spanish or English | **Done** | 4 | 0 | 1 |
| 4 | Waypoint validation and perception accuracy | an operator, I want invalid stops refused and detections I can trust | **Done** | 4 | 0 | 0 |
| 5 | Security | an owner, I want only authorised people on my network to command the robot | **Done** | 1 | 0 | 0 |
| 6 | Web UI | an operator, I want to follow and control a mission from a browser or phone | **Done** | 4 | 0 | 0 |
| 7 | Reports and email | an operator, I want a PDF report I can email | **Done** | 1 | 0 | 0 |
| 8 | Containers and docs | a new user, I want it to run from a clean checkout with Docker | **Done** | 1 | 0 | 0 |
| 9 | Observability | an operator, I want to see why an input was rejected | **Done** | 3 | 0 | 0 |
| 10 | Depth camera upgrade | an operator, I want the robot to avoid and measure what the lidar cannot see | **Done** | 17 | 0 | 1 |
| 11 | Reproducible benchmark and CI | a reviewer, I want results I can reproduce | **Done** | 5 | 0 | 0 |
| R | Reliability items | an operator, I want known failures fixed | **Done** | 10 | 0 | 0 |
| 20 | Run index in SQLite | an operator, I want to search and compare past runs | **Done** | 12 | 0 | 1 |
| 21 | Photo and mission search | an operator, I want to find past sightings with their evidence | **Done** | 18 | 0 | 0 |
| 22 | Mid-run correction with approval | an operator, I want to correct a running mission safely | **Done** | 6 | 0 | 1 |
| 23 | Journal and position view | an operator, I want to see what the robot did and where | **Later / optional** | 0 | 0 | 9 |
| 24 | Single tabbed operator page | an operator, I want one screen for everything | **Done** | 15 | 0 | 1 |
| 25 | Map view in the Mission tab | an operator, I want to watch the robot on the map | **Done** | 6 | 0 | 0 |
| 26 | Foxglove reviewer layout | a reviewer, I want to inspect the robot in a standard tool | **Done** | 6 | 0 | 0 |
| 27 | Web-for-robotics practices | an owner, I want roles, audit, privacy and accessibility | **Done** | 19 | 0 | 0 |
| 28 | Agent path hardening | an owner, I want the agent limited to a safe envelope | **Done** | 7 | 0 | 0 |
| 29 | Semantic map, recorded runs, sim-to-hardware | a developer, I want runs recorded and moved objects remembered | **Done** | 11 | 0 | 1 |
| 30 | Navigation practices | an operator, I want safe navigation in a busy warehouse | **Done** | 12 | 0 | 3 |
| 31 | Path planning practices | an operator, I want good routes and replanning | **Done** | 7 | 0 | 4 |
| 32 | Robot control practices | an owner, I want the robot to stop safely when control is lost | **Done** | 12 | 0 | 4 |
| 33 | Localization practices | an operator, I want the robot to know where it is | **Done** | 9 | 0 | 4 |
| 34 | Perception practices | a developer, I want measured and monitored perception | **Done** | 11 | 0 | 9 |
| 36 | Free-form instructions and any object | an operator, I want to type any sentence and name any object | **Done** | 20 | 0 | 0 |
| 37 | Localization accuracy and recovery | a developer, I want localization error and recovery measured | **Done** | 9 | 0 | 0 |
| 38 | Live updates on the operator page | an operator, I want the page to show changes as they happen | **Done** | 4 | 0 | 0 |
| 39 | Browser end-to-end tests | a developer, I want the page tested in a real browser | **Done** | 9 | 0 | 0 |
| 40 | OpenAPI description | a reviewer, I want the gateway routes described in one file | **Done** | 3 | 0 | 0 |
| 41 | TypeScript operator page | a developer, I want typed page code that is checked before it runs | **Pending** | 0 | 3 | 0 |
| 42 | The 18-trial benchmark on the current code | an owner, I want the benchmark to pass on what ships | **In progress** | 1 | 4 | 0 |
| 12 | Showcase | an employer, I want to see the result quickly | **In progress** | 2 | 1 | 0 |
| 19 | Undecided candidates | an owner, I want options I can choose later | **Later / optional** | 0 | 0 | 4 |
| | **Total (lowest-level items)** | | | **252** | **8** | **43** |

## Epic 1: Baseline and measurement (Done)

As a developer, I want measured baselines so that changes can be compared.

| Task | Subtask | Status |
|---|---|---|
| Existing tests and simulation run, model box scaling measured | - | Done |

## Epic 2: Mission core and reasoning (with 2.3) (Done)

As an operator, I want to give a task and have the robot carry it out.

| Task | Subtask | Status |
|---|---|---|
| Mission state machine and tools, simulated route with PDF | - | Done |
| 2.3 Agent through the gateway | - | Done |

## Epic 3: Audio and voice (Done)

As an operator, I want to speak my task in Spanish or English.

| Task | Subtask | Status |
|---|---|---|
| 3 Audio | Speech model, audio service, push-to-talk, spoken output | Done |
| 3 Audio | Spanish and English end-to-end tests | Done |
| 3 Audio | VRAM and latency with the vision model and speech loaded | Done |
| 3 Audio | Confirm browser microphone capture | Done |
| 3 Audio | WebRTC audio stream instead of the MediaRecorder upload (optional, not built) | Later / optional |

## Epic 4: Waypoint validation and perception accuracy (Done)

As an operator, I want invalid stops refused and detections I can trust.

| Task | Subtask | Status |
|---|---|---|
| 4 Waypoint validation and approval | - | Done |
| 4.2 Perception accuracy | Attribute accuracy measured (precision 1.00, recall 0.64) | Done |
| 4.2 Perception accuracy | Relation accuracy | Done |
| 4.2 Perception accuracy | Partly hidden chairs (second look tried, not adopted) | Done |

## Epic 5: Security (Done)

As an owner, I want only authorised people on my network to command the robot.

| Task | Subtask | Status |
|---|---|---|
| PIN, session cookie, rate limit, HTTPS, plain HTTP refused | - | Done |

## Epic 6: Web UI (Done)

As an operator, I want to follow and control a mission from a browser or phone.

| Task | Subtask | Status |
|---|---|---|
| 6 Web UI | Phone layout, agent step cards, rejected inputs, settings | Done |
| 6 Web UI | Flow graph | Done |
| 6 Web UI | Replay | Done |
| 6 Web UI | Handoff | Done |

## Epic 7: Reports and email (Done)

As an operator, I want a PDF report I can email.

| Task | Subtask | Status |
|---|---|---|
| PDF per stop, send after approval | - | Done |

## Epic 8: Containers and docs (Done)

As a new user, I want it to run from a clean checkout with Docker.

| Task | Subtask | Status |
|---|---|---|
| Clean-checkout test and lint tools | - | Done |

## Epic 9: Observability (Done)

As an operator, I want to see why an input was rejected.

| Task | Subtask | Status |
|---|---|---|
| 9 Observability | Reason codes and rejected-inputs panel | Done |
| 9 Observability | Second-PC test on the LAN | Done |
| 9 Observability | Phone test on the LAN (owner: everything worked; no details recorded) | Done |

## Epic 10: Depth camera upgrade (Done)

As an operator, I want the robot to avoid and measure what the lidar cannot see.

| Task | Subtask | Status |
|---|---|---|
| 10.1 Depth obstacle layer | Design | Done |
| 10.1 Depth obstacle layer | C++ core and gtests, CI job | Done |
| 10.1 Depth obstacle layer | Costmap plugin in both costmaps | Done |
| 10.1 Depth obstacle layer | Parked and driving checks near the cone | Done |
| 10.1 Depth obstacle layer | Marks kept through recoveries, longer Nav2 wait | Done |
| 10.1 Depth obstacle layer | Benchmark with the layer: 18/18 | Done |
| 10.1 Depth obstacle layer | Back-out checks low obstacles (built, checked parked) | Done |
| 10.1 Depth obstacle layer | Driving test of the back-out | Done |
| 10.2 Detections as 3D map objects | - | Done |
| 10.3 Depth accuracy study | - | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | Three read-only depth tools (off until the envelope lists them) | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | Size check before found (off unless DEPTH_SIZE_CHECK=1) | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | Depth-based side view for a partly hidden candidate | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | Benchmark with the tools offered and the check on: 16 of 18 passed, the model used no tool | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | Control run of yellow-box-far, tools off: 3 of 3 passed (on: 1 of 3; too few trials to attribute) | Done |
| 10.4 Depth as agent tools, next-best-view, depth check before "found" | 10-trial on and off comparison of yellow-box-far: tools off 9 of 10, on 3 of 10; the model used no tool | Done |
| 10.5 Record and replay a bag with the simulated OAK-D | - | Done |
| 10.5 Real OAK-D recording and replay (optional, needs the camera) | - | Later / optional |

## Epic 11: Reproducible benchmark and CI (Done)

As a reviewer, I want results I can reproduce.

| Task | Subtask | Status |
|---|---|---|
| 11.1 Versioned scenarios | - | Done |
| 11.2 Headless trials to JSON | - | Done |
| 11.3 GitHub Actions | - | Done |
| 11.4 README table and badge | - | Done |
| 11.5 Local full benchmark, smoke subset in CI | - | Done |

## Epic R: Reliability items (Done)

As an operator, I want known failures fixed.

| Task | Subtask | Status |
|---|---|---|
| Second chair layout | - | Done |
| SLAM in simulation | - | Done |
| Decoy (yellow box) case | - | Done |
| Wheel-slip check and tight-spot viewpoint search | Built and unit tested | Done |
| Wheel-slip check and tight-spot viewpoint search | Wheel-slip check exercised with the robot moving | Done |
| Wheel-slip check and tight-spot viewpoint search | Tight-spot viewpoint search exercised with the robot moving | Done |
| Mission page connected to the agent | Built, checked with a mock robot | Done |
| Mission page connected to the agent | Your simulator run from the page confirmed and recorded | Done |
| Refuse GPU runs when the model is on the CPU | Built and unit tested | Done |
| Refuse GPU runs when the model is on the CPU | Checked against a real CPU fallback | Done |

## Epic 20: Run index in SQLite (Done)

As an operator, I want to search and compare past runs.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 20.1 Create schema on first start (`CREATE TABLE IF NOT EXISTS`) | Done |
| Tasks | 20.2 Write mission and stop rows from `mission_service.py` | Done |
| Tasks | 20.3 Write photo rows from `photos.py`, with hash | Done |
| Tasks | 20.4 Write detection rows from the existing journal reason codes and verdicts | Done |
| Tasks | 20.5 Mirror landmarks from `LandmarkStore` into `landmarks`; JSON stays the source | Done |
| Tasks | 20.6 Insert failures are logged and do not stop a mission | Done |
| Tasks | 20.7 Tests: empty and existing store, two-stop mission with one rejected detection, photo hash equals PDF hash, insert failure does not stop a run | Done |
| Tasks | 20.8 Query helper for "confirmed detections of a label across the last N runs, with photos" | Done |
| Tasks | 20.9 Optional: backfill script for existing mission folders, idempotent, lists unparseable missions | Later / optional |
| Tasks | 20.10 Write order: the file (photo, journal line, landmark JSON, PDF) is written first; the index row is written second and refers to the file by path and SHA-256. An index failure is logged and does not stop the run. | Done |
| Tasks | 20.11 Rebuild command (`python -m vlm_nav.runindex rebuild`): re-reads the mission folders and regenerates the index from the files. Safe to run at any time; it never changes a file. Running it twice gives the same result. | Done |
| Tasks | 20.12 Done condition: the query in 20.8 returns the expected rows on a simulation run | Done |
| Tasks | 20.13 Done condition: the benchmark of epic 11 writes its results into the index (needs a table) | Done |

## Epic 21: Photo and mission search (Done)

As an operator, I want to find past sightings with their evidence.

| Task | Subtask | Status |
|---|---|---|
| Phase A: Query set and baseline (before any new search method) | 21-A.1 Write 15 to 20 queries, one per label or label-and-condition (for example "red chair," "partly hidden chair," "decoy yellow box") | Done |
| Phase A: Query set and baseline (before any new search method) | 21-A.2 For each query, list the photos that should match, from the labelled frames and simulator runs | Done |
| Phase A: Query set and baseline (before any new search method) | 21-A.3 Include the known failures: partly hidden chairs (recall 0.64) and the decoy case | Done |
| Phase A: Query set and baseline (before any new search method) | 21-A.4 Record the baseline in `docs/validation.md`: recall@5 and precision@5 for image-to-image and caption text | Done |
| Phase B: Photo search | 21-B.1 Wire `PhotoMemory.add()` into photo capture: caption, labels, verdicts, pose, hash | Done |
| Phase B: Photo search | 21-B.2 Image-to-image search: given a photo, return the top matches with scores | Done |
| Phase B: Photo search | 21-B.3 Caption and label text search (plain matching first; BM25 only if the baseline shows a gap) | Done |
| Phase B: Photo search | 21-B.4 Show each result's verdict; `unverified` and `rejected` look different from `confirmed` | Done |
| Phase B: Photo search | 21-B.5 Show pose, timestamp, mission, and SHA-256 on each result, linked to the PDF | Done |
| Phase B: Photo search | 21-B.6 If the label was never detected in the indexed runs, return "no matches for this label" | Done |
| Phase C: Mission search | 21-C.1 Filters: mission, date range, label, verdict | Done |
| Phase C: Mission search | 21-C.2 List view: mission text, status, stop count, confirmed-detection count | Done |
| Phase C: Mission search | 21-C.3 Open a mission to see its stops and photos, using the Phase B result card | Done |
| Phase D: Web page | 21-D.1 Read-only `/photos` tab in the gateway web UI, behind the PIN login, with no robot commands | Done |
| Phase D: Web page | 21-D.2 Phone-width layout, as in the rest of the UI | Done |
| Phase E: Measure and decide | 21-E.1 Re-run the Phase A query set after Phase B | Done |
| Phase E: Measure and decide | 21-E.2 Add BM25 only if the caption search shows a clear gap (section 20 optional task); reranking stays out unless measured | Done |
| Phase E: Measure and decide | 21-E.3 Record results in `docs/validation.md`, including failures | Done |

## Epic 22: Mid-run correction with approval (Done)

As an operator, I want to correct a running mission safely.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 22-H.1 Correction route `POST /api/missions/<id>/correction` with validation (running or paused, text length, rate limit) | Done |
| Tasks | 22-H.2 Map the text to one typed action (`skip_stop`, `goto_zone`, `return_home`) or refuse with a reason code; unit tests | Done |
| Tasks | 22-H.3 Approve and Deny for the proposal: routes, one slot, status and 5-minute expiry, and the page card (24-M.2) | Done |
| Tasks | 22-H.4 Run an approved action at the next safe point only | Done |
| Tasks | 22-H.5 Journal entries for message, proposal, decision, and result | Done |
| Tasks | 22-H.6 Tests: stop works while a proposal waits; a denied proposal causes no motion; a correction while idle is refused | Done |
| Tasks | 22-H.7 Optional: spoken proposal read-back and voice approval under push-to-talk (section 5) | Later / optional |

## Epic 23: Journal and position view (Later / optional)

As an operator, I want to see what the robot did and where.

| Task | Subtask | Status |
|---|---|---|
| 23.1 Journal in the index | 23-J.1 Table `journal_events`: id, mission_id, seq, time, kind (tool.call, tool.result, agent.decision, mission.state, rejection), reason_code, summary, data (JSON text) | Later / optional |
| 23.1 Journal in the index | 23-J.2 Write each journal event to the table from the same code path that writes the JSON line; a failed insert is logged, not raised | Later / optional |
| 23.1 Journal in the index | 23-J.3 Secrets are never stored: fields named like secrets are dropped before insert, as the JSON journal already does | Later / optional |
| 23.1 Journal in the index | 23-J.4 Filter the journal by mission, kind, and reason code on the mission page | Later / optional |
| 23.1 Journal in the index | 23-J.5 Test: every rejection reason code in a mock run appears in the table; no secret value appears in any row | Later / optional |
| 23.2 Position view | 23-P.1 Draw the occupancy map (from the saved map used in the run) with the mission's stops, landmarks, and path | Later / optional |
| 23.2 Position view | 23-P.2 Path from the recorded robot poses at each event; poses are stored in the index as a list per mission | Later / optional |
| 23.2 Position view | 23-P.3 Click a stop or landmark to open its photo and its detections | Later / optional |
| 23.2 Position view | 23-P.4 Works on a phone width, with no horizontal scroll | Later / optional |

## Epic 24: Single tabbed operator page (Done)

As an operator, I want one screen for everything.

| Task | Subtask | Status |
|---|---|---|
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.1 Tab shell with Mission (default), Navigator, Reports, and Photos; tab state kept in the URL hash | Done |
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.2 Persistent status bar on every tab: mode (mock or simulation), robot readiness, mission state, from `/api/status` | Done |
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.3 "Last event" in the status bar: newest journal event for the open mission, from `/api/journal/<id>` | Done |
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.4 Mission tab keeps every current control: new mission, push-to-talk, agent flow, proposed route, Approve, Deny, Run, STOP, Resume, rejected inputs, timeline, Read latest aloud | Done |
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.5 Navigator tab keeps the camera, instruction, Cancel, and "What the VLM sees", moved into the shell | Done |
| Stage 1: Shell and status bar (done 2026-12-07) | 24-S.6 Test: every feature in 24-S.4 and 24-S.5 still works; phone width has no horizontal scroll; switching tabs does not stop a running mission | Done |
| Stage 2: Navigator proxy and readiness checklist (done 2026-12-07) | 24-N.1 Gateway routes under `/api/navigator/*` for camera stream, status, instruction, and Cancel, behind the PIN session and rate limit | Done |
| Stage 2: Navigator proxy and readiness checklist (done 2026-12-07) | 24-N.2 Readiness checklist: model, camera, depth, transforms, clock, Nav2, stationary | Done |
| Stage 2: Navigator proxy and readiness checklist (done 2026-12-07) | 24-N.3 Port 8000 page keeps its current behaviour, on localhost only | Done |
| Stage 3: Navigator detail (done 2026-12-07) | 24-D.1 Detection history strip: last frames with boxes and verdicts | Done |
| Stage 3: Navigator detail (done 2026-12-07) | 24-D.2 Depth overlay toggle, with invalid depth marked | Done |
| Stage 4: Mission, report, and photo views (24-M.2, 24-M.3 and 24-M.4 done 2026-12-07; 24-M.1 optional) | 24-M.1 Map with stops and robot pose, from the position view (section 23) | Later / optional |
| Stage 4: Mission, report, and photo views (24-M.2, 24-M.3 and 24-M.4 done 2026-12-07; 24-M.1 optional) | 24-M.2 Mid-run correction card with Approve and Deny (section 22) | Done |
| Stage 4: Mission, report, and photo views (24-M.2, 24-M.3 and 24-M.4 done 2026-12-07; 24-M.1 optional) | 24-M.3 Photo search tab, with verdict and evidence per result (section 21) | Done |
| Stage 4: Mission, report, and photo views (24-M.2, 24-M.3 and 24-M.4 done 2026-12-07; 24-M.1 optional) | 24-M.4 Report preview before the send button, showing recipient and PDF contents | Done |
| Stage 5: Keyboard (done 2026-12-07) | 24-K.1 Space for push-to-talk and Escape for STOP, with the rules of section 5 | Done |

## Epic 25: Map view in the Mission tab (Done)

As an operator, I want to watch the robot on the map.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 25-V.1 Read-only gateway route `GET /api/map` returning the map as PNG with origin and resolution | Done |
| Tasks | 25-V.2 Read-only routes `GET /api/map/pose` and `GET /api/map/path`, behind the PIN and rate limit | Done |
| Tasks | 25-V.3 Canvas view in the Mission tab: map, path, pose, stops, landmarks, with pan and zoom | Done |
| Tasks | 25-V.4 Layer toggles: path, stops, landmarks, costmap | Done |
| Tasks | 25-V.5 Phone width: the view fits the screen, no horizontal scroll | Done |
| Tasks | 25-V.6 Tests: pose moves during a simulated mission; path disappears when the goal ends; stops match the mission record | Done |

## Epic 26: Foxglove reviewer layout (Done)

As a reviewer, I want to inspect the robot in a standard tool.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 26-F.1 Add `foxglove_bridge` to the application container, port bound to localhost, off by default | Done |
| Tasks | 26-F.2 Save one layout file: camera, 3D view, Nav2 costmap and path, pose | Done |
| Tasks | 26-F.3 Teleop panel present in the layout but disabled by default; enabling it needs a flag in the launch file | Done |
| Tasks | 26-F.4 Test: the bridge does not answer from the LAN; the layout loads and shows live topics in a simulation run | Done |
| Tasks | 26-F.5 Record a 90-second demo of the Foxglove view (the tabbed page was left out by the owner on 2026-12-14) | Done |
| Tasks | 26-F.6 README: link the layout file and explain how to open it | Done |

## Epic 27: Web-for-robotics practices (Done)

As an owner, I want roles, audit, privacy and accessibility.

| Task | Subtask | Status |
|---|---|---|
| 27.1 Roles and audit log | 27-R.1 Two roles: operator (approve and stop) and reviewer (read-only: missions, photos, reports) | Done |
| 27.1 Roles and audit log | 27-R.2 Role check on every route listed in section 13 | Done |
| 27.1 Roles and audit log | 27-R.3 Audit record: who approved, who stopped, who corrected, when, with the mission id | Done |
| 27.1 Roles and audit log | 27-R.4 Test: a reviewer session gets 403 on the approve, stop, and correction routes | Done |
| 27.2 Tracing | 27-T.1 A span for each agent step, each VLM call, and each gateway request, with the mission id | Done |
| 27.2 Tracing | 27-T.2 Spans are written to the journal first; OpenTelemetry export is optional | Done |
| 27.2 Tracing | 27-T.3 No prompt text or secret in span attributes | Done |
| 27.2 Tracing | 27-T.4 Test: a mock mission produces one span per step, in the correct order | Done |
| 27.3 Safety documentation | 27-S.1 Document how STOP, approval, and pause relate to ISO 3691-4 and ISO 10218, and where the project does not meet them | Done |
| 27.3 Safety documentation | 27-S.2 State clearly: not certified, simulation only | Done |
| 27.3 Safety documentation | 27-S.3 Include the agent's safety monitor description from task 28-G.4 (stop path, zone check, lidar back-out limit) | Done |
| 27.4 Signed updates | 27-U.1 Document the update path: build, sign the image, deploy, roll back | Done |
| 27.4 Signed updates | 27-U.2 Sign the container image; check the signature before start | Done |
| 27.4 Signed updates | 27-U.3 Log every config change with its old and new value (not secrets) | Done |
| 27.5 Privacy for camera data | 27-P.1 Apply `RETENTION_DAYS` to photos and reports, with a delete job | Done |
| 27.5 Privacy for camera data | 27-P.2 Blur faces in reports and on the photo page by default | Done |
| 27.5 Privacy for camera data | 27-P.3 Document who can see photos (operator and reviewer roles) | Done |
| 27.6 Accessibility | 27-A.1 WCAG 2.2 AA check on the tabbed page: contrast, focus order, labels | Done |
| 27.6 Accessibility | 27-A.2 Keyboard-only run of a full mission | Done |

## Epic 28: Agent path hardening (Done)

As an owner, I want the agent limited to a safe envelope.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 28-G.1 Enforce the 3-minute per-search limit in code, with a test | Done |
| Tasks | 28-G.2 Measure stop latency during a Nav2 goal in simulation; record it in `docs/validation.md` | Done |
| Tasks | 28-G.3 One operating-envelope file: zones, speed limits, allowed actions, step and time limits. Checked at start; the agent refuses to run if it is missing or invalid | Done |
| Tasks | 28-G.4 Write the agent's safety monitor down: the stop path, the zone check, and the lidar back-out limit. Add it to section 27.3 | Done |
| Tasks | 28-G.5 Per-action approval mode, off by default, turned on per mission. Each action waits for Approve or Deny before it runs | Done |
| Tasks | 28-G.6 Tests: the model cannot call an action outside the list; an out-of-zone goal is refused | Done |
| Tasks | 28-G.7 Add failure categories to the benchmark (epic 11): unreachable target, wrong detection, stuck state, stop during motion | Done |

## Epic 29: Semantic map, recorded runs, sim-to-hardware (Done)

As a developer, I want runs recorded and moved objects remembered.

| Task | Subtask | Status |
|---|---|---|
| 29.1 Persistent semantic map | 29-M.1 Store each landmark with `last_seen`, a sighting count, and a moved flag | Done |
| 29.1 Persistent semantic map | 29-M.2 A sighting far from a stored landmark of the same label adds a "moved" record instead of overwriting | Done |
| 29.1 Persistent semantic map | 29-M.3 Test: a landmark that moves is kept with both positions and marked moved | Done |
| 29.1 Persistent semantic map | 29-M.4 Connect the landmark store to gateway missions: load it at start, store each sighting, and look again before a stored landmark is trusted (it may have moved). Needs a decision: a stored landmark skips the search, so the benchmark must start with an empty store | Done |
| 29.2 Recorded runs in MCAP | 29-B.1 Record the selected topics (camera colour and depth, odometry, TF, map, Nav2 plan) to one MCAP file per run | Done |
| 29.2 Recorded runs in MCAP | 29-B.2 Store the MCAP path and its SHA-256 in the run index | Done |
| 29.2 Recorded runs in MCAP | 29-B.3 Test: the MCAP file opens in Foxglove and contains camera and pose topics from a simulation run | Done |
| 29.3 Simulation-to-hardware test record | 29-V.1 "Test record" table in `docs/validation.md`: test, environment (simulation or hardware), run id, result | Done |
| 29.3 Simulation-to-hardware test record | 29-V.2 Fill it with the existing simulation runs; add the real-camera run when task 10.5 is done (optional) | Done |
| 29.4 Edge inference | 29-E.1 Record model latency and memory on the project's machine (partly in validation) | Done |
| 29.4 Edge inference | 29-E.2 Decide later whether an on-robot computer is worth testing | Later / optional |
| 29.4 Edge inference | 29-E.3 Decide the memory limit of the application container: with 1 GiB the agent bridge was killed (signal 9) in 7 of 7 missions on 2026-12-13, with the container at 890 to 950 MiB; with 2 GiB, 18 of 18 missions ran (peak 1.03 GiB). | Done |

## Epic 30: Navigation practices (Done)

As an operator, I want safe navigation in a busy warehouse.

| Task | Subtask | Status |
|---|---|---|
| 30.1 Keep-out and speed zones | 30-Z.1 Keep-out filter from the no-go areas in `zones.yaml`, applied to the Nav2 costmap | Done |
| 30.1 Keep-out and speed zones | 30-Z.2 Speed filter for slow lanes, from the same zone file | Done |
| 30.1 Keep-out and speed zones | 30-Z.3 Test: a goal inside a keep-out zone is refused before it is sent; the robot slows in a slow lane | Done |
| 30.2 Localization health and recovery | 30-L.1 Monitor localization quality (AMCL particle spread and pose jumps) and publish a health flag | Done |
| 30.2 Localization health and recovery | 30-L.2 On a bad flag, stop and run a recovery (spin, re-localize, or stop and ask the operator) | Done |
| 30.2 Localization health and recovery | 30-L.3 Link the open SLAM issue (section 17) to this monitor; record the cause if the monitor shows it | Done |
| 30.2 Localization health and recovery | 30-L.4 Test: a forced localization fault stops the robot and records the reason | Done |
| 30.3 Dynamic and people-aware navigation | 30-D.1 Simulated moving obstacle (a person or forklift) crosses the planned path | Done |
| 30.3 Dynamic and people-aware navigation | 30-D.2 Test: the robot slows or stops for the obstacle and resumes or replans, and the result is recorded | Done |
| 30.4 Custom behaviour tree | 30-B.1 Project behaviour tree: look for the target before moving, and back out when blocked | Done |
| 30.4 Custom behaviour tree | 30-B.2 Test: the tree runs the recovery branch when a path is blocked | Done |
| 30.5 Docking and battery | 30-X.1 Check whether the simulator models the battery; if not, add a simple battery model | Later / optional |
| 30.5 Docking and battery | 30-X.2 Return home to charge below a set level | Later / optional |
| 30.7 Navigation parameter benchmark | 30-P.1 Sweep speed, inflation, and goal tolerance; add the results to the benchmark (epic 11) | Done |
| 30.6 Multi-floor and elevators | - | Later / optional |

## Epic 31: Path planning practices (Done)

As an operator, I want good routes and replanning.

| Task | Subtask | Status |
|---|---|---|
| 31.1 Comparing global planners | 31-G.1 Compare the Nav2 global planners (NavFn, Smac, Theta*) on path length, planning time, and failure rate on the warehouse map | Done |
| 31.1 Comparing global planners | 31-G.2 Record the comparison in the benchmark (epic 11) and state which planner the project uses and why | Done |
| 31.2 Multi-stop route optimization | 31-R.1 Order stops to minimize travel, with optional time windows, instead of distance alone | Done |
| 31.2 Multi-stop route optimization | 31-R.2 Show the chosen order and the total length in the route approval step (section 4) | Done |
| 31.2 Multi-stop route optimization | 31-R.3 Test: the optimized order is never longer than the distance order on the same stops | Done |
| 31.3 Replanning when a corridor is blocked | 31-RP.1 Simulated blocked corridor on the planned path | Done |
| 31.3 Replanning when a corridor is blocked | 31-RP.2 Test: the robot replans around the block, or stops and asks the operator if no route exists | Done |
| 31.4 Coverage planning for inventory | - | Later / optional |
| 31.5 Path smoothing and speed profiles | - | Later / optional |
| 31.6 Cost-aware routing with zones | - | Later / optional |
| 31.7 Explaining a route to the operator | - | Later / optional |

## Epic 32: Robot control practices (Done)

As an owner, I want the robot to stop safely when control is lost.

| Task | Subtask | Status |
|---|---|---|
| 32.1 Command watchdog | 32-W.1 Stop the robot when no velocity command arrives within a set timeout | Done |
| 32.1 Command watchdog | 32-W.2 Test: cutting the command stream in simulation stops the robot within the timeout and records the reason | Done |
| 32.1 Command watchdog | 32-W.3 After a restart away from the start pose, refuse missions and motion until the operator confirms the position | Done |
| 32.1 Command watchdog | 32-W.4 Nav2 comes up after the application restarts on its own | Done |
| 32.2 Robot model identification | 32-I.1 Short identification run in simulation to measure speed and acceleration limits | Done |
| 32.2 Robot model identification | 32-I.2 Use the measured limits as the values in the operating envelope (section 28, task 28-G.3) | Done |
| 32.2 Robot model identification | 32-I.3 Repeat on hardware when task 10.5 or section 19 hardware work exists | Later / optional |
| 32.3 Deadman switch for manual drive | 32-D.1 Any manual drive from the browser stops when the button is released, the same rule as push-to-talk | Done |
| 32.3 Deadman switch for manual drive | 32-D.2 Test: a manual drive command stops when the release event is missed or the page is closed | Done |
| 32.5 Controller comparison | 32-C.1 Configurations for DWB, MPPI and Regulated Pure Pursuit with the same speed and acceleration limits, chosen by a launch setting; the default stays as it is | Done |
| 32.5 Controller comparison | 32-C.2 Script that drives the same routes with each controller, with and without the moving obstacle, several repeats each | Done |
| 32.5 Controller comparison | 32-C.3 Measure success rate, time, tracking error, smoothness and clearance; unit tests for the metrics | Done |
| 32.5 Controller comparison | 32-C.4 Record the report and state which controller the project uses and why; change the default only if the numbers support it | Done |
| 32.4 Safety-rated speed by distance | - | Later / optional |
| 32.6 Real-time timing | - | Later / optional |
| 32.7 Learned controllers | - | Later / optional |

## Epic 33: Localization practices (Done)

As an operator, I want the robot to know where it is.

| Task | Subtask | Status |
|---|---|---|
| 33.1 Sensor fusion with an EKF | 33-F.1 Fuse wheel odometry, IMU, and lidar match into one pose with an extended Kalman filter | Done |
| 33.1 Sensor fusion with an EKF | 33-F.2 Compare the fused pose with the current AMCL pose on the same runs; record the error in the benchmark | Done |
| 33.1 Sensor fusion with an EKF | 33-F.3 Test: a short loss of lidar matching keeps a usable pose from odometry and IMU | Done |
| 33.2 Fiducial markers at known spots | 33-K.1 Place AprilTag markers at known poses in the simulated warehouse | Done |
| 33.2 Fiducial markers at known spots | 33-K.2 Correct the pose when a marker is seen; record each correction | Done |
| 33.2 Fiducial markers at known spots | 33-K.3 Test: a drifted pose is corrected at a marker to within the goal tolerance | Done |
| 33.3 Uncertainty reporting | 33-U.1 Publish a localization uncertainty value (from the filter or from AMCL particle spread) | Done |
| 33.3 Uncertainty reporting | 33-U.2 Feed this value into the localization health monitor (section 30.2, task 30-L.1) in place of the particle spread alone | Done |
| 33.3 Uncertainty reporting | 33-U.3 Test: a rise in uncertainty triggers the health flag before the pose is wrong | Done |
| 33.4 Visual localization against stored photos | - | Later / optional |
| 33.5 Loop closure and drift correction | - | Later / optional |
| 33.6 Map maintenance over time | - | Later / optional |
| 33.7 Indoor and outdoor handoff | - | Later / optional |

## Epic 34: Perception practices (Done)

As a developer, I want measured and monitored perception.

| Task | Subtask | Status |
|---|---|---|
| 34.1 Camera calibration and extrinsics check | 34-C.1 Check the camera calibration and the camera-to-base transform at start; refuse to run the depth pipeline if they fail a set tolerance | Done |
| 34.1 Camera calibration and extrinsics check | 34-C.2 Record the check result in the run index | Done |
| 34.1 Camera calibration and extrinsics check | 34-C.3 Test: a perturbed transform in simulation is refused at start with a reason code | Done |
| 34.2 Calibrated confidence | 34-CC.1 Measure how the detector's confidence matches accuracy on the labelled frames | Done |
| 34.2 Calibrated confidence | 34-CC.2 Report whether the 0.75 confirmation threshold corresponds to the intended accuracy; change it only with the measurement | Done |
| 34.3 Open-vocabulary detector comparison | 34-OV.1 Test a fast open-vocabulary detector on the same labelled frames as the VLM | Done |
| 34.3 Open-vocabulary detector comparison | 34-OV.2 Compare accuracy and latency; record the result in validation | Done |
| 34.3 Open-vocabulary detector comparison | 34-OV.3 Decide whether the fast detector screens frames and the VLM confirms only candidates. Decision is recorded, not assumed. | Done |
| 34.4 Synthetic data for hard cases | 34-SD.1 Generate labelled simulator images of partly hidden chairs | Done |
| 34.4 Synthetic data for hard cases | 34-SD.2 Measure recall on real labelled frames before and after adding the synthetic set | Done |
| 34.4 Synthetic data for hard cases | 34-SD.3 Keep synthetic and real results separate in the report | Done |
| 34.4 Synthetic data for hard cases | 34-SD.4 Improve the identity check for partly hidden chairs (a chair 50 to 95% visible is called "red rectangular object" about half the time); keep decoy precision, check on the real frames | Later / optional |
| 34.9 Benchmark container for heavy perception tools (added 2026-12-13, later option) | 34-BC.1 Write `docker/benchmark.Dockerfile` (CUDA, torch, transformers) as a separate image, not derived from the ROS image | Later / optional |
| 34.9 Benchmark container for heavy perception tools (added 2026-12-13, later option) | 34-BC.2 Add a compose service under a `benchmark` profile that `up` never starts; mounts: labelled frames read-only, output folder, Hugging Face cache volume; same GPU override as the other services | Later / optional |
| 34.9 Benchmark container for heavy perception tools (added 2026-12-13, later option) | 34-BC.3 Run `scripts/runtime/owl_benchmark.py` in it and check that the numbers match the venv run (median time, scores) | Later / optional |
| 34.9 Benchmark container for heavy perception tools (added 2026-12-13, later option) | 34-BC.4 Document the command in `docs/open_vocabulary.md` and the developer guide; the ROS image size is unchanged | Later / optional |
| 34.5 Tracking across frames | - | Later / optional |
| 34.6 Robustness to lighting | - | Later / optional |
| 34.7 Lidar and camera fusion | - | Later / optional |
| 34.8 Perception monitoring | - | Later / optional |

## Epic 36: Free-form instructions and any object (Done)

As an operator, I want to type any sentence and name any object.

| Task | Subtask | Status |
|---|---|---|
| 36.3 Phase A: measure first (no robot) | 36-A.1 Sentence set `benchmark/sentences.json`: 30 sentences in this first version (about 60 later), English and Spanish, with the goal each should give, in groups: plain find; with a place ("check aisle A for"); colour, size or state; relation (on, near, next to, behind); several objects; end actions (come home, go to a zone, turn around); objects outside the 13 known classes; typos; long or rambling text; unsupported requests; text that tries to change the rules | Done |
| 36.3 Phase A: measure first (no robot) | 36-A.2 Runner that sends each sentence through the real model prompt and parser and scores: goal accepted, goal equal to the expected one, unsupported request refused with a clear reason. Three runs per sentence, so model variation shows | Done |
| 36.3 Phase A: measure first (no robot) | 36-A.3 Baseline result in `docs/validation.md`, with the failures listed by group | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.1 Accept the common wrong shapes: attributes as an object (use its values), as a string, or longer than 4 (keep the first 4, and say so) | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.2 Labels in any language: letters with accents, hyphen, apostrophe, digits; still no control characters, quotes, slashes or markup, and a limit of 40 characters; labels used in file names are made safe | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.3 A relation to a known zone is left out and noted (a place cannot be checked). A relation to anything else that is not an earlier target stays refused, and the retry (36-B.4) is asked to fix it; a field naming a place on a target (zone, location, aisle) is left out and noted. As built; the goal has no step before the search, so a zone is never turned into one | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.4 One retry: when parsing fails, the model is shown its answer and the reason and asked once for corrected JSON; no second retry | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.5 Prompt examples are built from the current zone list and two or three different objects, so one example does not pull every answer toward it | Done |
| 36.4 Phase B: read the model's answer more tolerantly | 36-B.6 Tests for each repair, for the safe-label rule (including an attempt to leave the photo folder), and for each rule in 36.2 | Done |
| 36.5 Phase C: tell the operator what was understood | 36-C.1 The approval card says in plain words what the robot will look for, what it will do afterwards, and what it ignored or repaired, and why | Done |
| 36.5 Phase C: tell the operator what was understood | 36-C.2 A request the robot cannot do (pick up, clean, move something, drive a set distance, change its rules) is refused before the model is asked, saying what the robot can do (reason code `TASK_UNSUPPORTED`). As built, a verb counts only at the start of a clause; a sentence that mixes a find with an unsupported part is refused whole. Also built: an end action or relation the sentence gives no word for is left out and noted; a state word ("sitting") the goal lacks is reported | Done |
| 36.5 Phase C: tell the operator what was understood | 36-C.3 An unclear sentence (no object found) gives an example that fits the current scene, and the page placeholder shows a sentence that passes | Done |
| 36.5 Phase C: tell the operator what was understood | 36-C.4 Re-run on the Phase A set and on a held-out set `benchmark/sentences_heldout.json` (34 sentences written before they were run; never used to tune): goal accepted and equal to the expected one must rise, and no unsupported or rule-changing sentence may be accepted | Done |
| 36.6 Phase D: objects the robot has not been tuned for | 36-D.1 Held-out objects: about 6 objects added to the simulated warehouse that are not in the 13 classes (for example a toolbox, a ladder, a backpack, a fire extinguisher), each with a similar-looking decoy; the models used need a licence check first | Done |
| 36.6 Phase D: objects the robot has not been tuned for | 36-D.2 Offline first: the detector and the identity check on photos of those objects (no robot), measured as in 34.2: accepted correct, accepted wrong (decoy), refused correct | Done |
| 36.6 Phase D: objects the robot has not been tuned for | 36-D.3 For an object outside the 13 classes, decide how the identity check is made and how a result the check cannot be sure of is shown (see questions below) | Done |
| 36.6 Phase D: objects the robot has not been tuned for | 36-D.4 Live trials of the held-out objects through the gateway, three each, as in the 18-trial benchmark; needs the operator's approval for robot motion | Done |
| 36.7 Phase E: a changed scene | 36-E.1 A short guide: how to add objects to the world, zones to `zones.yaml`, and a map, and which files then change (none in `src/` for zones and objects) | Done |
| 36.7 Phase E: a changed scene | 36-E.2 Test: a second zone file and a second world, nothing else changed; the sentence set is re-run with that file and the prompt, the zone check and the envelope follow it | Done |
| 36.7 Phase E: a changed scene | 36-E.3 Re-run the 18-trial benchmark; it must stay at 18 of 18, or the change is not kept | Done |

## Epic 37: Localization accuracy and recovery (Done)

As a developer, I want localization error and recovery measured.

| Task | Subtask | Status |
|---|---|---|
| 37.1 SLAM and localization accuracy report | 37-A.1 Fixed routes, including one that returns to its start so a loop can close; record the true pose, the SLAM pose and the AMCL pose on each run | Done |
| 37.1 SLAM and localization accuracy report | 37-A.2 Script for absolute trajectory error (ATE) and relative pose error (RPE) against the true pose, with unit tests | Done |
| 37.1 SLAM and localization accuracy report | 37-A.3 Report over several runs: ATE and RPE for SLAM and AMCL, map error against the world, and the effect of loop closure; limits stated | Done |
| 37.2 Kidnapped-robot test | 37-K.1 Script that moves the robot in the simulator to a new pose without telling the localization | Done |
| 37.2 Kidnapped-robot test | 37-K.2 Measure whether the health monitor detects it, how long it takes, and that the robot stops and the mission pauses | Done |
| 37.2 Kidnapped-robot test | 37-K.3 Try recovery (global re-localization or an AprilTag sighting) and record success rate and time over several poses | Done |
| 37.3 EKF in the Nav2 loop and AprilTag correction while driving | 37-F.1 Switch to let Nav2 use the EKF pose, off by default, with one owner for each transform | Done |
| 37.3 EKF in the Nav2 loop and AprilTag correction while driving | 37-F.2 Same routes with the switch off and on: pose error, goal error and failed drives; keep it only if the numbers support it | Done |
| 37.3 EKF in the Nav2 loop and AprilTag correction while driving | 37-F.3 AprilTag correction while the robot drives: corrections accepted and refused, and pose error before and after | Done |

## Epic 38: Live updates on the operator page (Done)

As an operator, I want the page to show changes as they happen.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 38-L.1 Gateway route that streams mission events, status and robot pose as server-sent events, behind the same PIN session and roles, with a limit on open streams | Done |
| Tasks | 38-L.2 The page reads the stream, reconnects without losing events (last event number), and falls back to polling | Done |
| Tasks | 38-L.3 Tests: no access without a session, reconnect without gaps, a slow or closed client does not delay a mission or Stop | Done |
| Tasks | 38-L.4 Measure the delay from event to page, with polling and with the stream; record it in `docs/validation.md` | Done |

## Epic 39: Browser end-to-end tests (Done)

As a developer, I want the page tested in a real browser.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 39-T.1 Test setup: start the gateway with the mock robot and a test PIN, one command, screenshots and a trace kept on failure | Done |
| Tasks | 39-T.2 Login: right PIN, wrong PIN, rate limit, expired session, logout | Done |
| Tasks | 39-T.3 Mission: type a task, check the plan, approve, run to done, open the report preview; also deny and cancel | Done |
| Tasks | 39-T.4 Safety: STOP by button and Escape, resume, per-action approve and deny, mid-run correction | Done |
| Tasks | 39-T.5 Manual drive: it stops on release, on leaving the button and on page close | Done |
| Tasks | 39-T.6 Roles: a reviewer sees the data and has no control that changes anything | Done |
| Tasks | 39-T.7 Failures: gateway unreachable, mission failed, rejected input, voice not connected, microphone refused | Done |
| Tasks | 39-T.8 Voice with a fake microphone, photo search and replay tabs, and phone width with no horizontal scroll | Done |
| Tasks | 39-T.9 Run the tests in CI | Done |

## Epic 40: OpenAPI description (Done)

As a reviewer, I want the gateway routes described in one file.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 40-O.1 OpenAPI file for the gateway routes: request and reply shapes, error codes, login and role of each route | Done |
| Tasks | 40-O.2 Test that fails when a route is missing from the file, or is in the file and not in the gateway | Done |
| Tasks | 40-O.3 Link it from the README | Done |

## Epic 41: TypeScript operator page (Pending)

As a developer, I want typed page code that is checked before it runs.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 41-S.1 TypeScript build with strict checks, inside the container build and CI | Pending |
| Tasks | 41-S.2 Convert the page scripts one at a time, starting with the map view; types for replies follow the OpenAPI file | Pending |
| Tasks | 41-S.3 Browser tests of section 39 pass unchanged after the conversion | Pending |

## Epic 42: The 18-trial benchmark on the current code (In progress)

As an owner, I want the benchmark to pass on what ships.

| Task | Subtask | Status |
|---|---|---|
| Tasks | 42-B.1 Run the 18 trials on the current code and record the failures from the journals | Done |
| Tasks | 42-B.2 Find the cause: the same 18 with `VLM_SCAN_CHECK=0` for comparison. Needs the owner's approval, because it switches a safety check off for the run | Pending |
| Tasks | 42-B.3 Examine the two failures with no check message (red chair trial 2, orange cone trial 3) and the 0.29 m tag correction at the start of cone trial 3 | Pending |
| Tasks | 42-B.4 Fix what the cause needs (for example a limit measured on the benchmark scene, or the two tag boards and the objects added to the map). A change to the check's limits is the owner's decision | Pending |
| Tasks | 42-B.5 Re-run the 18 trials; the result must be back to 18 of 18 on defaults, or the cause is stated | Pending |

## Epic 12: Showcase (In progress)

As an employer, I want to see the result quickly.

| Task | Subtask | Status |
|---|---|---|
| Demo recording in the README | - | Done |
| README with benchmark | - | Done |
| Showcase post (owner confirmed text, places, link, public repository; plans 29 Jan 2027) | - | Pending |

## Epic 19: Undecided candidates (Later / optional)

As an owner, I want options I can choose later.

| Task | Subtask | Status |
|---|---|---|
| VLA policy comparison | - | Later / optional |
| Real-hardware run | - | Later / optional |
| Course listed as evidence | - | Later / optional |
| Architecture write-up linked from the README | - | Later / optional |
