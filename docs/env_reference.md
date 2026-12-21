# `.env` reference

`.env` holds the settings and secrets for this PC. Create it from the template with `bash scripts/runtime/workshop.sh setup gpu` (or `cpu`),
or copy `.env.example` to `.env` yourself. **Never commit `.env`** (git ignores it). Each value is read when a container starts, so after a change
recreate the container that uses it (`docker compose ... up -d --force-recreate --no-deps <service>`). Check the required values with
`python3 scripts/runtime/check_placeholders.py`.

| Variable | Default | What it does | Used by | Needed? |
|---|---|---|---|---|
| `DEPTH_SIZE_CHECK` | 0 | 1 refuses a sighting whose measured size cannot be the thing named (plan 10.4, docs/depth_tools.md). | gateway | optional |
| `LANDMARK_STORE` | 0 | 1 keeps every sighting an agent mission stores in `landmarks.json` of the mission store, and offers an earlier find as a place to look again (never as found). Leave it 0 for the benchmark (docs/semantic_map.md). | gateway | optional |
| `ROS_DOMAIN_ID` | 77 | Separates this ROS network from other ROS apps on the LAN. | all ROS containers | change if another ROS app runs here |
| `INFERENCE_MEMORY` | 6g | Memory limit for the model server. | inference | only if the PC has less RAM |
| `SIMULATION_MEMORY` | 1536m | Memory limit for the Gazebo simulator. | simulation | only if it runs out |
| `APPLICATION_MEMORY` | 2g | Memory limit for the robot application. With 1g the agent bridge was killed during missions (the container reached 0.9 to 1.0 GiB; 2g ran 18 missions, peak 1.03 GiB). | application | only if it runs out |
| `DEPTH_LAYER` | true | Adds depth-camera obstacles to the Nav2 costmap. `false` turns it off. | application | no |
| `WEB_PORT` | 8000 | Port of the robot-side web service (inside the robot PC). | application | no |
| `VLM_MODEL` | qwen3-vl:4b-instruct | Vision-language model that looks at the camera. Must be a model you have pulled. | application, inference | yes, check the tag |
| `REASONING_MODEL` | qwen3-vl:4b-instruct | Model that chooses the agent's next action. Must be the instruct tag. | application, inference | yes, check the tag |
| `STT_MODEL` | small | Speech-to-text model size (Whisper). | audio | no |
| `STT_LANGUAGES` | en,es | Languages the speech recogniser accepts. | audio | no |
| `TTS_VOICE` | en_US-lessac-medium | Voice for spoken replies. | audio | no |
| `LAN_HOST` | 192.168.x.y | This PC's address on the LAN; the gateway listens on it. | gateway | **yes**: replace `x.y` |
| `GATEWAY_PORT` | 8443 | HTTPS port of the operator page. | gateway | no |
| `NAVIGATOR_PAGE_URL` | blank: `https://LAN_HOST:GATEWAY_PORT/#navigator` | Where `http://127.0.0.1:WEB_PORT/` sends a browser: the Navigator tab of the operator page. | application | no |
| `TLS_CERT`, `TLS_KEY` | certs/lan.pem, certs/lan-key.pem | HTTPS certificate and key. Made by `scripts/runtime/make_certs.sh`. | gateway | **yes** (create them first) |
| `SESSION_TTL_MIN` | 30 | Minutes a login lasts after the PIN is typed. | gateway | no |
| `RATE_LIMIT_PER_MIN` | 5 | Failed logins allowed per minute before a pause. | gateway | no |
| `PIN_HASH` | (empty) | Hash of the operator PIN. The PIN itself is never stored. Made by `python3 -m vlm_nav.auth`; write `$` as `$$`. | gateway | **yes** |
| `REVIEWER_PIN_HASH` | (empty) | Hash of a second, read-only PIN. Empty means no reviewer login. | gateway | no |
| `WAYPOINT_CLEARANCE_M` | 0.45 | How far a waypoint must be from an obstacle to be accepted. | application | no |
| `MISSION_STORE` | /data | Folder inside the container for missions, photos, journals and traces (a Docker volume). | application, gateway | no |
| `REPORT_DIR` | /data/reports | Where PDF reports are written. | gateway | no |
| `RETENTION_DAYS` | 30 | Photos, reports and records older than this are deleted. `0` keeps everything. | application, gateway | no |
| `BLUR_FACES` | 1 | Blurs faces in photos and reports. `0` shows them (not recommended). | gateway | no |
| `LOG_LEVEL` | info | How much the services write to their logs. | all | no |
| `GMAIL_ADDRESS` | (empty) | Gmail address that sends reports. Sending stays off until it and the password are set. | gateway | only for email |
| `GMAIL_APP_PASSWORD` | (empty) | Gmail app password, not your login password. | gateway | only for email |
| `AGENT_TOKEN` | (empty) | Shared secret between the gateway and the robot's agent bridge. Made by `openssl rand -hex 32`. | gateway, application | **yes** |
| `AGENT_TWO_SIGHTINGS` | 0 | Experimental: needs two sightings before a target is stored. Slower; keep 0. | application | no |
| `FOXGLOVE` | false | Starts the Foxglove bridge on 127.0.0.1:8765 (read-only). See `docs/foxglove.md`. | application | no |
| `FOXGLOVE_TELEOP` | false | Lets Foxglove publish to `/cmd_vel_teleop` only; drives nothing today. Needs `FOXGLOVE=true`. | application | no |

**Not in `.env`:** the image signing key lives in `~/.config/vlm-release/` (see the README, "Image signing key"). Its passphrase is typed when you sign, never saved in a file.

**Values that are secrets:** `PIN_HASH`, `REVIEWER_PIN_HASH`, `AGENT_TOKEN`, `GMAIL_APP_PASSWORD`. The config log records them only as `[secret]`.
