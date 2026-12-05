# Design: command watchdog (plan tasks 32-W.1 and 32-W.2)

Status: **approved 2026-12-05, built and tested in simulation the same day; all four steps are done** (results in
[validation.md](validation.md)). The tests found that after the application restarts, the robot believes it is at
home wherever it stands; see "After a restart" below. It concerns the simulation project and is not a certified safety
function.

## Problem

The robot must stop when whatever commands it goes silent. Today:

| What fails during a drive | What happens now |
|---|---|
| The gateway, or its link to the robot | Nav2 carries on to the goal, up to the 120 s drive limit. Nobody can send Stop through the gateway |
| The agent bridge process | Nothing cancels the running Nav2 goal. The back-out stops publishing |
| The application container, or the collision monitor (the last publisher before the base) | No more commands reach the base. The simulated base is expected to keep its last velocity |

Read from the code and the running configuration on 2026-12-05:

- `/cmd_vel` has two publishers (`collision_monitor`, and `vlm_agent_bridge` for the back-out) and one subscriber,
  `ros_gz_bridge`, which passes it to the Gazebo `DiffDrive` plugin.
- The plugin has no command timeout configured. That it holds the last velocity is **not yet measured**.
- The TurtleBot 4's own `control.yaml` has `cmd_vel_timeout: 0.5` for the hardware-style controller, which this
  simulation does not use.
- The velocity smoother and collision monitor have their own input timeouts. They help only while they are alive.

## Baseline, measured before the change (2026-12-05)

The application container was paused during a drive in open floor. No velocity command arrived for 3.28 s; the
simulated base kept going at 0.200 m/s and moved 0.65 m (odometry, 3.26 s of simulation time). **It holds the last
command.** In the same recording the gaps between moving commands before the pause were 0.100 s median, 0.152 s at the
99th percentile, and 0.197 s at most (129 gaps, one drive).

## The three layers

| Layer | Guards against | What it does | Where |
|---|---|---|---|
| 1. Base watchdog (32-W.1) | the command stream stopping, for any reason | Relays `/cmd_vel` to the base. With a non-zero last command and nothing new for **0.5 s**, publishes zero and records the reason | a node in the **simulation** container, standing in for base firmware, so it survives the application container |
| 2. Gateway lease | the gateway or its link dying | While a run is active the gateway renews a lease on the agent bridge every 1 s. After **3 s** without it, the bridge does what Stop does | `agent_bridge`, `agent_client` |
| 3. Fail the application | the agent bridge dying | The launch file shuts the application down if the bridge exits; the container restarts, and layer 1 stops the base meanwhile | `navigation.launch.py` |

Details:

- **Layer 1:** the base listens on a new topic (`/cmd_vel_base`) that only the watchdog publishes. It uses a steady
  clock, not simulation time. A new command resumes normal relaying; zero commands never trigger it.
- **Layer 2:** the lease is started by the agent run and ended with it, so the navigator page, the benchmark runner
  inside the application container, and an idle robot are unaffected. Expiry sets the stop flag, which also releases
  a drive waiting for approval. The next run clears it, as after any Stop. The reason is logged on the robot, and the
  gateway reports it when the connection returns.
- **Stop distance, estimated** at 0.20 m/s with the plugin's 0.4 m/s² limit: layer 1 about 0.15 m, layer 2 about
  0.7 m.

## What this does not cover

- If the watchdog node itself dies, the base gets no new commands and may keep the last one. The simulation launch
  would shut down with it.
- A controller that keeps publishing a wrong but non-zero command passes both watchdogs.
- A frozen gateway thread that still renews the lease.
- Hardware: the real base's own timeout, and an emergency stop, are not addressed.

## Risks

- A slow simulation could space commands more than 0.5 s apart and cause false stops. Step 1 measures the gaps first.
- A busy gateway could miss renewals. The 3 s limit allows two lost ones.
- Layer 3 also restarts the navigator page, and the robot needs its usual start-up time.

## Tests and acceptance

1. Unit tests: the watchdog's timing rule and the lease, with a fake clock; the lease over real HTTP.
2. In simulation, with approval: pause the **application** container during a drive; the robot stops, measured from
   Gazebo, within 1 s and 0.3 m, and the reason is recorded.
3. Pause the **gateway** container during a drive: the robot stops within 4 s.
4. Kill the agent bridge during a drive: the robot stops and the application comes back ready.
5. A full mission with the watchdog on: no false stop.

## Steps

| Step | Work | Moves the robot |
|---|---|---|
| 1 | Baseline: pause the application container mid-drive and record what the base does; record command gaps | yes |
| 2 | Layer 1, with unit tests | no |
| 3 | Layers 2 and 3, with unit tests | no |
| 4 | Tests 2 to 5 | yes |

## Decisions (answered 2026-12-05: all as recommended)

| # | Question | Recommendation |
|---|---|---|
| 1 | Build all three layers, or only layer 1 (all the plan asks for)? | All three: layer 1 alone does not help when the gateway dies, because commands keep flowing |
| 2 | Time limits 0.5 s (base) and 3 s (lease)? | Yes, adjusted if step 1 shows longer gaps |
| 3 | Run the baseline (step 1) first? It lets the simulated robot run uncommanded for a few seconds | Yes, in open floor, resuming the container after at most 3 s |

## After a restart (task 32-W.3, chosen 2026-12-05)

Localization always starts at the home pose, which is where the simulation spawns the robot and where odometry reads
zero. The navigator looks at the first odometry after its start. Farther than 0.3 m or 0.3 rad from zero, the position
is **unconfirmed**: the navigator reports not ready (so its goals are refused), the gateway refuses to run missions,
and the agent bridge refuses motion calls. A reply that cannot be read counts as unconfirmed.

It ends in two ways: the operator confirms on the mission page, after looking, that the robot is where the map shows
it, or the whole stack is restarted, which puts the robot back at the start pose. Confirming does not move the map
position: if the position is wrong, restart the stack.

Not covered: goals sent to Nav2 directly (RViz), and a robot that was moved without its wheels turning. The check is
on only in the simulation application (`check_start_position`), where the start pose is known.

Rejected: restoring the last saved position, which is wrong whenever the robot or the simulation moved meanwhile.

Tested in simulation 2026-12-05 with the robot 4.7 m from home ([validation.md](validation.md)): every motion was
refused. That restart also left Nav2 down (task 32-W.4), so a confirmed robot could still not drive until the whole
stack was restarted.
