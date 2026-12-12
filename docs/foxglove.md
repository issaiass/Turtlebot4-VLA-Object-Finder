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

## Checked

![Foxglove Studio with the reviewer layout connected to the simulation](images/foxglove_reviewer_layout.png)

Foxglove Studio (desktop app) on the robot PC, 2026-12-12 (picture retaken after the simulation restart): connected to `ws://localhost:8765`, layout `reviewer_layout` imported from `foxglove/reviewer_layout.json`. The camera image, the 3D view (map, costmaps, footprint, scan) and the `/amcl_pose` message are live; the Teleop panel says "Connect to a data source that supports publishing" because the bridge is read-only; the collision-state panel shows "Waiting for next message" because the monitor publishes only when it acts.

- `foxglove_bridge` 3.6.3 is in the application image (it adds to the image; rebuild and re-sign).
- Live: with the flag on the bridge advertised exactly the whitelisted topics (plus its own `/foxglove_bridge/sysinfo`); with `FOXGLOVE_TELEOP=true` the capabilities became `clientPublish, time`; with the flag off port 8765 is closed.
- Tests: the layout reads only whitelisted topics, the teleop panel uses `/cmd_vel_teleop` and `/cmd_vel` is not whitelisted, and the flags default to off and the address to `127.0.0.1`.

## Not checked

- The layout file was **not opened in Foxglove Studio** (no Studio on the robot PC for me to use): the JSON is valid and its topics match, but panel settings may need small fixes when first imported. Please import it once and tell me what looks wrong.
- Receiving image or costmap data through the bridge was not read; only the advertised topics and capabilities.
- The 90-second demo (26-F.5) needs you to record the screen.
