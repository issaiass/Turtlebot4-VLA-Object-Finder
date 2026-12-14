# Foxglove reviewer layout (plan epic 26)

A reviewer can open the robot in Foxglove Studio (camera, map, costmap, path, pose) without the mission page. **Off by default, read-only, this PC only.**

## Turn it on and open it

1. In `.env` set `FOXGLOVE=true`, then recreate the application: `docker compose ... up -d --force-recreate --no-deps application` (the robot's start position
   must be confirmed again on the Mission page afterwards).
2. The bridge listens on `127.0.0.1:8765` of the robot PC (WebSocket, protocol `foxglove.sdk.v1`). Open Foxglove Studio on that PC (desktop app; the web app cannot
   reach a plain `ws://` address from an https page), *Open connection*, *Foxglove WebSocket*, `ws://127.0.0.1:8765`.
3. *Layout* menu, *Import from file*, choose `foxglove/reviewer_layout.json`.
4. Turn it off again: `FOXGLOVE=false` and recreate.

For a reviewer on another machine use an SSH tunnel to the robot PC (`ssh -L 8765:127.0.0.1:8765 <user>@192.168.1.185`, needs SSH on that PC, which is not
installed here today); the bridge itself is never opened to the LAN.

## What it shows

Camera image, 3D view following the robot (map, global and local costmap, plan, lidar scan, footprint, pose), the pose message and the collision monitor state.
Only these topics are offered: `/camera/color/image_raw /scan /tf /tf_static /map /amcl_pose /plan /odom` and the two costmaps, footprint, battery and collision state
(the list is `FOXGLOVE_TOPICS` in `navigation.launch.py`). No depth image, no parameters, no services.

## Safety

| Rule | How |
|---|---|
| Off by default | `FOXGLOVE=false` in `compose.yaml` and `.env.example` |
| Not reachable from the LAN | bound to `127.0.0.1`; measured: `127.0.0.1:8765` accepts, `192.168.1.185:8765` is refused |
| Read-only | capabilities offered are only `connectionGraph` and `time`: no client publish, services or parameters (read from the live server) |
| Teleop panel disabled | the layout has a Teleop panel on `/cmd_vel_teleop`; with the default flags the bridge accepts no client publishing. `FOXGLOVE_TELEOP=true` allows publishing to that one topic only (capability `clientPublish`, seen live) |
| Teleop cannot drive the base | nothing but the Nav2 behaviour server reads `/cmd_vel_teleop`; the base is driven by `/cmd_vel`, which the bridge never offers or accepts, and manual drive keeps its deadman (`manual_drive_design.md`). So the flag is a placeholder for a later mux, not a way to drive today |
| Never during a mission | the approval rule and the safety monitor are unchanged and do not look at this bridge |

**Differs from the plan text:** section 26 said the bridge would be reached "through the gateway with the PIN". It is not: the gateway has no WebSocket proxy, so access is
by being on the robot PC (or an SSH tunnel), not by the PIN. A reviewer's PIN role does not apply to Foxglove. Anyone who can reach port 8765 on the robot PC while the flag is on sees the camera.

## Open a recorded run (MCAP) in Foxglove Studio

A run recorded through the gateway (docs/run_recording.md) or a bag from docs/rosbag.md is one `.mcap` file. Foxglove
opens it from disk; no robot, simulator or bridge is needed. **I could not open it myself (no desktop app here): the
steps are what the app documents, to be confirmed by you the first time (plan 29-B.3).**

1. **Get the file.** The sample: `artifacts/mcap-sample/blue_barrel_run.mcap` (18 MB, 33 s). Any other run:
   `docker compose cp gateway:/data/mcap/<name>/<name>_0.mcap ./run.mcap` (the names are in the `recordings` rows and
   in the `recording.saved` event; `ls` the folder to see them).
2. **Open it.** Foxglove Studio (desktop), *Open local file(s)* (or drag the file into the window), choose the `.mcap`.
   The timeline at the bottom is the recording: play, pause and drag it.
3. **Add panels** (*+* in the layout):
   - **Image**, topic `/camera/color/image_raw`. For depth, a second Image panel on `/camera/aligned_depth/image_raw`:
     set *Color mode* to *Colormap* and a range of 0 to 8 m, or it looks black.
   - **3D**: turn on `/map`, `/plan` and the TF tree; set the *Frame* to `map` and follow `base_link`. `/odom` and
     `/amcl_pose` show as arrows or axes.
   - **Raw Messages** on `/amcl_pose` or `/odom` to read the numbers; **Plot** on `/odom.twist.twist.linear.x` for speed.
4. **Layout.** `foxglove/reviewer_layout.json` (*Layout* menu, *Import from file*) is made for the live bridge, so panels
   that name topics a recording does not have (lidar, costmaps, collision state) stay empty. A recording holds only
   `/camera/color/image_raw`, `/camera/aligned_depth/image_raw`, `/camera/color/camera_info`, `/odom`, `/tf`,
   `/tf_static`, `/map`, `/plan`, `/amcl_pose`.
5. **What to look for.** The image moves with the robot, the 3D view shows the map, the robot driving and the plan line,
   and the timeline length equals the mission time. If the 3D view is empty, check that `/tf` and `/tf_static` are in
   the topic list of the opened file.
6. **If the file will not open**, `ros2 bag info <folder>` in the ROS container lists its topics and counts, and
   `sha256sum` against the `recordings` row says whether it is intact.

The file holds camera frames with faces in them, not blurred: keep it on your PC.

![Foxglove Studio playing back a recorded mission (GIF, 90 s)](media/foxglove_mission_demo.gif)

The GIF (1.2 MB) is the owner's screen recording of this playback, cropped to the window and sped up from 133 s to 90 s
(`scripts/dev/video_to_gif.py`; the raw MP4 is `artifacts/demo/real_mission_4775d27ec355.mp4`, git-ignored). It shows Foxglove
only: the owner left the tabbed page out of the demo for now.

**Checked by the owner, 2026-12-14:** `artifacts/mcap-sample/real_mission_4775d27ec355.mcap` (213 MB, 385 s, 28,128 messages,
nine topics, SHA-256 matching its sidecar; read by me with `ros2 bag info -s mcap`) was opened in Foxglove Studio and, after
panels were added and playback started, **it plays**. The owner later reported that everything worked in Foxglove (no list of
panels was given, and no screenshot).

Two things that looked like a broken file but were not: an opened file starts with an **empty layout** (nothing shows until you add
panels), and nothing moves until you press **play** in the bar at the bottom. The camera ran at about 2 frames a second, so
the picture changes slowly.

## Checked

![Foxglove Studio with the reviewer layout connected to the simulation](images/foxglove_reviewer_layout.png)

Foxglove Studio (desktop app) on the robot PC, 2026-12-12 (picture retaken after the simulation restart): connected to `ws://localhost:8765`, layout `reviewer_layout` imported from `foxglove/reviewer_layout.json`. The camera image, the 3D view (map, costmaps, footprint, scan) and the `/amcl_pose` message are live; the Teleop panel says "Connect to a data source that supports publishing" because the bridge is read-only; the collision-state panel shows "Waiting for next message" because the monitor publishes only when it acts.

- `foxglove_bridge` 3.6.3 is in the application image (it adds to the image; rebuild and re-sign).
- Live: with the flag on the bridge advertised exactly the whitelisted topics (plus its own `/foxglove_bridge/sysinfo`); with `FOXGLOVE_TELEOP=true` the capabilities became `clientPublish, time`; with the flag off port 8765 is closed.
- Tests: the layout reads only whitelisted topics, the teleop panel uses `/cmd_vel_teleop` and `/cmd_vel` is not whitelisted, and the flags default to off and the address to `127.0.0.1`.

## Not checked

- The layout file was imported in Foxglove Studio by the owner on 2026-12-12 and connected to the live bridge (plan 26-F.2 and 26-F.4; screenshot `docs/images/foxglove_reviewer_layout.png`). I did not open Studio myself; what the owner saw beyond that screenshot was not recorded.
- Receiving image or costmap data through the bridge was not read; only the advertised topics and capabilities.
- The 90-second demo (26-F.5) is the GIF above; a clip of the tabbed page is left out for now.
