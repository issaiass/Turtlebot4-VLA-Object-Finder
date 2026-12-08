# Identification of the simulated base (plan tasks 32-I.1 and 32-I.2)

Run on 2026-12-08 in the simulator, with the owner's OK to move the robot. Raw numbers: [identification_2026-12-08.json](identification_2026-12-08.json).
Script: `scripts/dev/identify_base.py` (runs inside the application container; moves the robot; lidar guard).

## Method

The script publishes constant-velocity steps to `/cmd_vel` at 20 Hz for about 3 s (wall clock) and then zero for 2.5 s, and reads `/odom`.
Times come from the odometry stamps (simulation seconds). It skipped any step whose lidar free space was smaller than the distance the step would
need (travel, plus braking at 0.3 m/s^2, plus 0.6 m), and stops the run if anything comes within 0.45 m in the direction of travel. Linear steps:
0.1 to 0.5 m/s, forward and reverse; angular steps: 0.3 to 2.0 rad/s, left and right. One run each, no repeats.

## Result

| What | Measured | Note |
|---|---|---|
| Top speed | **No cap seen** up to 0.5 m/s and 2.0 rad/s: the odometry speed reached the commanded value at every step where the ramp had time | Not tested above these values: 0.8 and 1.0 m/s were skipped for lack of room |
| Acceleration in the positive direction (speeding up forward or left) | **0.35 to 0.42 m/s^2** (mean about 0.38) and **0.53 to 0.59 rad/s^2** | |
| Acceleration in the negative direction (speeding up in reverse or to the right) | **Not limited**: the commanded speed was reached within one odometry sample (about 0.05 s) | |
| Braking from forward or left motion | **Not limited**: to rest within 0.05 to 0.10 s from every speed tested (0.5 m/s to rest in 0.1 s) | A stop after a forward drive is almost instant |
| Braking from reverse or right motion | **0.29 to 0.35 m/s^2** and **0.48 to 0.55 rad/s^2**: 0.5 m/s reverse took 1.3 s | The same limit as the positive acceleration, because the base only limits a rise of the speed value |
| Response delay | 0 to 0.15 s from command to first motion | Odometry arrives every 0.05 to 0.1 s |

Why the asymmetry: the robot model (`turtlebot4.urdf`, DiffDrive plugin) sets `max_linear_acceleration` 0.4 and `max_angular_acceleration` 0.6 and no
minimum acceleration, so the plugin limits only a rise in speed. The measured 0.38 m/s^2 and 0.58 rad/s^2 match those two values within about 5 percent.
So the "measured limits" are the settings of the model, confirmed by the response. A real TurtleBot 4 will differ: this is the simulated base only.

Consequences for what was measured earlier: the stop distance of 0.05 to 0.07 m after Stop (forward drives at 0.2 m/s, 2026-12-04) is the near-instant forward braking, not a
property a real base has. A reverse manoeuvre takes longer to stop: from 0.3 m/s about 0.8 s and about 0.12 m.

## Applied to the operating envelope (32-I.2)

| Where | Before | After |
|---|---|---|
| `envelope.yaml` | no acceleration limit | `acceleration: max_linear_mps2: 0.4, max_angular_rps2: 0.6`; the loader refuses a value above those (they can only be tightened) |
| Check at start (`Envelope.check_nav2`) | speeds only | also the smoother's `max_accel` (linear, angular) and angular `max_decel`; the agent does not run if Nav2 asks for more |
| `nav2.yaml` velocity smoother | `max_accel` 0.5 m/s^2 and 1.0 rad/s^2, angular decel -1.0 | `max_accel` 0.4 and 0.6, angular `max_decel` -0.6 (the linear decel stays -0.5: forward braking is not limited) |

The speed ceilings were **not** changed. The base has no cap in the range tested, so the 0.25 m/s and 1.0 rad/s of the envelope are choices (and the hardcoded
ceilings of 0.31 m/s and 1.9 rad/s are the real TurtleBot 4's safe-mode values), not limits measured on this base.

Checked after the change (application and simulation recreated, the gateway recreated too): the agent bridge started with the new envelope and Nav2 settings;
a mission from the page ("find the orange cone") ran to done: the robot drove about 9 m across the warehouse and found it, with no refusal and no script error.
The speed and stop numbers of other documents were not re-measured with the lower smoother acceleration.

## Limits of this run

- One run per step, no repeats, so no spread is given. Values near the odometry sample time (0.05 to 0.1 s) mean "within one sample", not an exact time.
- Reaching 0.8 and 1.0 m/s was skipped for lack of room, so a speed cap above 0.5 m/s is not excluded. Left turns at 1.0 rad/s and above only had 1.9 s of simulation time, so
  they show the ramp, not a plateau; a right turn showed 2.0 rad/s was reached.
- Odometry in the simulator is the plugin's own estimate, not an independent measurement such as a motion capture; wheel slip is not modelled here.
- Hardware: not done (task 32-I.3 waits for a real robot).
- During setup the robot was driven into narrow gaps twice, and one early run of the script aborted at the lidar guard (0.36 m). The reverse stop distance at 0.8 m/s was
  underestimated by the first room check; the check now includes the braking distance. The robot was not damaged (simulation) and the world was reset afterwards.
