# Nav2 local controllers compared (plan tasks 32-C.1 to 32-C.4)

Which Nav2 controller should drive the robot: Regulated Pure Pursuit (RPP, the one the project has always used),
DWB or MPPI? This puts the three on the same drives in the simulator with the same speed and acceleration limits.
Done 2026-12-20. Recordings, the report and the stack logs: `benchmark/controller-compare-2026-12-20/`.

## The switch (32-C.1)

One launch argument chooses the controller; the default is RPP and gives the same file as before.

- Launch: `navigation.launch.py controller:=dwb` (or `mppi`). With compose: `CONTROLLER=mppi docker compose ... up -d application`.
- `vlm_nav/controllers.py` (`with_controller`) replaces only the `FollowPath` block of `nav2.yaml`; the planner, costmaps,
  goal checker, behavior tree and velocity smoother are the same for all three.
- The limits come from the RPP block and the velocity smoother, so no controller can go faster than the others:
  cruise 0.2 m/s, turning 0.5 rad/s, acceleration 0.4 m/s^2 and 0.6 rad/s^2, deceleration -0.5 and -0.6.
  `envelope.py` and `areas.py` read the cruise speed through `controllers.cruise_speed`, so the speed checks work for
  each controller (`test_controllers.py`).
- Found in the simulator: MPPI refuses to start when its time step is shorter than the control period ("Controller period
  more then model dt"). Its step is now the period (0.1 s) with 28 steps, the same 2.8 s look-ahead as its default.
  DWB and MPPI use the project's costmaps and footprint; their other parameters are the Nav2 Jazzy defaults, **not
  tuned**. RPP is the tuned one, so the comparison favors it to some degree.

## The drives (32-C.2)

`scripts/dev/controller_probe.py` runs in the isolated simulator container of `scripts/dev/kidnapped_robot.sh`
(`NAV_OVERLAY=src NAV_ARGS="controller:=dwb"`), sends goals straight to Nav2 (nothing the agent adds is measured) and
puts the robot at the dock before each drive. Success is what Nav2 reports **and**, counted separately, the robot's true
position within 0.25 m of the goal, because the two differ.

| Scenario | Drives for each controller |
|---|---|
| Six goals from the dock, no obstacle | 18 (6 goals, 3 repeats) |
| Dock to the central crossing (1, 0), no obstacle | 3 |
| The same with a 0.5 m wide box that walks across the route at 0.4 m/s ([moving_obstacle.md](moving_obstacle.md)) | 3 |

The box starts when the robot is 1.4 m from the crossing, so it reaches the route about when the robot does (the
controllers differ in speed).

## What is measured (32-C.3)

`vlm_nav/controller_metrics.py`, with unit tests in `test_controller_metrics.py`:

- Distance from the planned path: the true position at 10 Hz against the latest `/plan`, mean and worst.
- Smoothness from the odometry speeds: RMS linear and turning acceleration, RMS linear jerk, and turn reversals (how often
  the turning direction changes sign, ignoring turning slower than 0.05 rad/s).
- Closest lidar return of the drive. The lidar sits on the robot, so this is not a distance from the robot's edge.
- Time, mean of the drives Nav2 reported as successful (a drive that gave up early is not a fast one).

## Results (32-C.4)

## Six goals from the dock, no obstacle

| | rpp | dwb | mppi |
|---|---|---|---|
| Drives (not run) | 18 (0) | 18 (0) | 18 (0) |
| Nav2 reported success | 18 of 18 | 18 of 18 | 17 of 18 |
| Robot within 0.25 m of the goal | 15 of 18 | 17 of 18 | 17 of 18 |
| Time, mean of the successes (s) | 26.7 | 32.5 | 26.6 |
| Distance from the planned path, mean / worst (m) | 0.028 / 0.126 | 0.034 / 0.185 | 0.028 / 0.134 |
| Linear acceleration, RMS (m/s^2) | 0.085 | 0.149 | 0.059 |
| Turning acceleration, RMS (rad/s^2) | 0.248 | 0.441 | 0.143 |
| Linear jerk, RMS (m/s^3) | 1.80 | 3.84 | 1.36 |
| Turn reversals per drive | 1.3 | 10.3 | 1.5 |
| Closest lidar return, smallest / mean (m) | 0.56 / 0.93 | 0.54 / 0.90 | 0.55 / 0.95 |

## Dock to the central crossing, no obstacle

| | rpp | dwb | mppi |
|---|---|---|---|
| Drives (not run) | 3 (0) | 3 (0) | 3 (0) |
| Nav2 reported success | 3 of 3 | 2 of 3 | 2 of 3 |
| Robot within 0.25 m of the goal | 2 of 3 | 0 of 3 | 1 of 3 |
| Time, mean of the successes (s) | 40.4 | 55.0 | 42.5 |
| Distance from the planned path, mean / worst (m) | 0.037 / 0.158 | 0.038 / 0.127 | 0.085 / 0.257 |
| Linear acceleration, RMS (m/s^2) | 0.121 | 0.136 | 0.051 |
| Turning acceleration, RMS (rad/s^2) | 0.283 | 0.477 | 0.135 |
| Linear jerk, RMS (m/s^3) | 2.67 | 3.50 | 1.19 |
| Turn reversals per drive | 1.7 | 26.7 | 3.3 |
| Closest lidar return, smallest / mean (m) | 0.39 / 0.42 | 0.39 / 0.45 | 0.40 / 0.46 |

## Dock to the central crossing, a person-sized box walks across the route

| | rpp | dwb | mppi |
|---|---|---|---|
| Drives (not run) | 3 (0) | 3 (0) | 3 (0) |
| Nav2 reported success | 0 of 3 | 1 of 3 | 0 of 3 |
| Robot within 0.25 m of the goal | 0 of 3 | 0 of 3 | 0 of 3 |
| Time, mean of the successes (s) | - | 85.3 | - |
| Distance from the planned path, mean / worst (m) | 0.046 / 0.087 | 0.037 / 0.114 | 0.042 / 0.136 |
| Linear acceleration, RMS (m/s^2) | 0.153 | 0.170 | 0.068 |
| Turning acceleration, RMS (rad/s^2) | 0.238 | 0.508 | 0.169 |
| Linear jerk, RMS (m/s^3) | 3.91 | 4.54 | 1.66 |
| Turn reversals per drive | 1.3 | 14.7 | 1.3 |
| Closest lidar return, smallest / mean (m) | 0.27 / 0.29 | 0.32 / 0.33 | 0.29 / 0.63 |


## Reading it

- **Plain drives.** All three reach the goals. RPP and MPPI take the same time (26.7 and 26.6 s); DWB is 22 % slower
  (32.5 s). The tracking error is the same for RPP and MPPI (0.028 m mean) and a little more for DWB (0.034 m).
  Within 0.25 m of the goal: RPP 15 of 18, DWB 17, MPPI 17; the misses of RPP are between 0.26 and 0.28 m, just outside
  the tolerance.
- **Smoothness.** MPPI is the smoothest (acceleration 0.059 against RPP 0.085 and DWB 0.149 m/s^2; jerk 1.36, 1.80, 3.84).
  DWB zigzags: 10 turn reversals a drive on the routes and 27 on the crossing, against 1 to 2 for the other two.
- **The crossing with no obstacle.** Nine drives are too few to rank: Nav2 reported 3, 2 and 2 successes of 3. On this
  drive one DWB drive and one MPPI drive did not finish in 150 s (stopped near the goal: DWB 1.1 m away, MPPI 0.25 m
  away; MPPI's log says "Failed to make progress"). MPPI tracks the path less closely there (0.085 m mean).
- **The box.** Only 1 of 9 drives reached the goal (a DWB drive, after 85 s). In 6 of the 9 the stack aborted the goal
  about 1.7 m into the drive, when the box was in front: the controller reports a collision for 0.5 s ("Controller
  patience exceeded"), the recoveries run, and the goal fails. This is the stack's behavior with the box this close, not
  a difference between controllers. The earlier test ([moving_obstacle.md](moving_obstacle.md)) timed the box to arrive
  earlier, so the robot stopped 1 m before it and went on once it had passed; here the box arrives about when the robot
  does. The scenario therefore says little about which controller is better.
- **Not a controller result.** One MPPI box drive aborted 2.3 s after the start ("Timed out while waiting for action
  server to acknowledge goal request"): the first goal of a freshly started MPPI took longer than Nav2 allows. One MPPI
  route drive was aborted after 10 s with "Resulting plan has 0 poses". Both are start-up or planning events; they count
  as failures in the table.

## Decision

The project keeps **RPP** as the default. It is the controller the stack was tuned on, it reached every goal that Nav2
counts, with few turn reversals and the shortest time (tied with MPPI), and nothing here shows a gain large enough to
change a default the rest of the system was measured with. DWB is slower and zigzags. MPPI is the smoothest and as fast
as RPP, with one failed route and one first-goal timeout in 27 drives; it is the one worth a longer trial.

What would support changing it: 30 or more drives each over the six routes, MPPI tuned for this robot (its defaults were
used), a box scenario with the box arriving earlier so the controller, not the behavior tree, decides, and the CPU load of
MPPI (not measured; it samples 2000 trajectories ten times a second).

## Limits

- 3 repeats of each plain drive, 3 of each crossing: differences of one or two drives are not results.
- The simulator's robot and costmaps, one machine; the lidar-based clearance is from the sensor, not the robot's edge.
- Each box drive ran in its own container. In the first run, drives that came after a failed box drive in the same
  container failed from the first tick ("collision ahead" with nothing within 1 m on the lidar and no box in the
  world); a costmap clear and a new initial pose did not help. Why was not found. That run is kept as
  `first_run_rpp_crossings_two_blocked.jsonl` and is not used in the tables.
- The 18-trial mission benchmark was run afterwards on the merged code (2026-12-21): 11 of 18, with the cause most likely
  elsewhere (README, "Run of 2026-12-21"). The default launch path changed in structure (the file
  is passed through `with_chosen_controller`), though the generated file for RPP is the same as before
  (`test_controllers.py`).
