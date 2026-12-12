# Keep-out and slow areas (plan 30-Z, 2026-12-11)

Parts of the warehouse can be marked no-go or slow in one file, `src/vlm_nav_bringup/config/zones.yaml`, under `areas`. Every rectangle is in the map frame, in metres.

```yaml
areas:
  keepout:
    aisle B mouth: {x_min: -0.9, x_max: 5.0, y_min: -6.0, y_max: -4.5}
  slow:
    aisle B: {x_min: -0.9, x_max: 5.0, y_min: -21.0, y_max: -6.0, limit_mps: 0.15}
```

The areas in the file were proposed by the assistant from `warehouse.pgm` and approved by the operator on 2026-12-11. The mouth is the entrance of the aisle between the second and third shelf blocks; the lane is the aisle itself. Unknown keys, a minimum above its maximum, and a limit above the envelope's 0.25 m/s are refused when the file is read.

## Two layers, one file

| Layer | What it does | Code |
|---|---|---|
| Software check | A stop inside a keep-out area is refused with `WAYPOINT_IN_KEEP_OUT`: when the route is planned (before the operator sees it), before `RosExecutor.navigate` sends a goal, and before the agent's `navigate`. | `areas.py`, `plan.py` `check_keepout`, `ros_executor.py`, `robot_agent.py` |
| Nav2 filters | The same rectangles are drawn into two masks on the grid of the map. The keepout filter makes the cells lethal in both costmaps, so a path goes around. The speed filter tells the controller the limit while the robot is inside a slow area. | `areas.py` `write_masks`, `add_filters`, `filter_servers`; `navigation.launch.py` `area_filters` |

The software check is needed as well as the filter: the planner accepts a goal inside a keep-out area and plans to its edge (measured, below), so without the check a mission would drive up to the area and report a goal reached.

The masks are made at launch, so a change to `areas` needs a restart of the application container. With no areas, no filter is added.

## Measured on 2026-12-11 (simulation)

- Keep-out mask in the global costmap: cost 100 at (2, -5) inside the mouth, 0 in the aisle and in open floor.
- A path from (2, -3) to (2, -8), about 5 m straight through the mouth: 42.3 m, no pose inside the area. A path to (2, -5), inside the area, ends at its edge (1.5 m): this is the case the software check refuses.
- Speed filter, drives of about 32 m into the lane at (2, -15) and back to the dock: cruise 0.20 m/s outside the lane, 0.15 m/s inside (the filter publishes 0.15 m/s absolute). On the way in, the limit takes about a second to arrive after the pose crosses the edge, so the first samples inside read up to 0.20 m/s.
- Two first versions were wrong and are fixed. A percentage limit is a share of the controller's cruise speed (60 percent gave 0.12 m/s, not 0.15). An absolute limit sets the controller's top speed, so a 'no limit' value of 0.25 outside the lane made the robot cruise at 0.25 m/s; outside the areas the mask now holds the cruise speed (`desired_linear_vel` of `nav2.yaml`), and no area can raise the speed above it.
- The lane lies behind the mouth, so every drive into it goes the long way round (32.5 m from the dock): the two approved areas together make aisle B reachable only from its far end.
