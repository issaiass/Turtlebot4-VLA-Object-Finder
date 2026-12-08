# Safety statement and how the stop, approval and pause functions relate to the standards (plan tasks 27-S.1, 27-S.2)

Written 2026-12-08 from the code and the tests in this repository.

## Statement

**This project is a simulation project. It is not certified, it has not been assessed against any safety standard, and it must not
be used to protect people.** Everything here was built and tested in Gazebo with a simulated TurtleBot 4. Nothing has run on a
physical robot. No part of it is a safety-rated function: the stop, approval, pause, deadman and watchdog functions below are
ordinary software running on a general-purpose computer, on a network, started by Docker.

Do not put a robot under this software's control near people, on a site, or in any place where a failure could hurt someone, on
the strength of this document. Doing that would need a risk assessment of the real machine and site, safety-rated hardware, and a review by
a qualified person. This document is not that review. The standard names below are used to say where the gaps are, not to claim
conformity; the summaries of what the standards ask are general and were not checked against the standard texts.

## Which standards are meant

| Standard | What it is about | Fit to this project |
|---|---|---|
| ISO 3691-4 | Safety of driverless industrial trucks and their systems (the closest match to a warehouse robot that drives itself) | The reference for the gap list below |
| ISO 10218-1 and -2 | Industrial robots (mostly arms) and robot systems | Concepts only (protective stop, hold-to-run enabling, modes); the TurtleBot is not a manipulator |
| ISO 13850 | The emergency stop function | Used to say what this project's Stop is not |
| ISO 13849-1 | Performance levels of safety-related control parts | Used to say that nothing here has a performance level |

## What the project does, and how it compares

| Function | What this project has | What a conforming system would be expected to have | Gap |
|---|---|---|---|
| Stop | A Stop button and route: the gateway pauses the mission, the agent bridge sets a stop flag and cancels the Nav2 goal. Measured in simulation at 0.43 to 0.54 s and 0.05 to 0.07 m for a drive at 0.2 m/s (8 trials) | A hardware emergency stop that removes drive power, independent of software and the network | **Not an emergency stop.** It needs the browser, the network, the gateway, the bridge and ROS to be alive. Nothing removes power. Latency is measured in simulation only, not bounded |
| Pause and resume | A paused mission does not move the robot; Resume is a separate operator action; a stop is never undone by itself | A defined restart procedure after a protective stop, with a check that it is safe | Resume does not check the surroundings. Restart safety depends on the operator looking |
| Approval | The operator approves the goal; optionally each action; a denied or unanswered request (5 min) runs nothing | An operator authorisation or enabling device appropriate to the mode | Software approval only, enforced in the gateway. Whoever holds the agent token can command the bridge directly. Turns inside an approved look, and recoveries inside an approved drive, are not asked |
| Manual drive | Explicit takeover that pauses the mission; hold-to-drive with a heartbeat; the robot stops 0.5 s after the heartbeats stop; 0.15 m/s and 0.5 rad/s caps; forward or reverse blocked within 0.35 m on the lidar or depth layer, or when the reading is unknown | A hold-to-run enabling device wired to the safety circuit, safety-rated speed limits and monitored obstacle detection | The deadman is software and network; a stuck browser tab that keeps sending heartbeats keeps the robot moving. The lidar scan plane and depth layer see only part of the scene (legs below the plane, glass). Measured once in simulation: about 1 s from a closed page to zero speed. No real robot |
| Mode selection | Autonomous by default; manual only after an explicit takeover; control returns only on request; the mission stays paused | Clearly separated modes with defined transitions | Modes are software states, not a key switch |
| Speed limits | An operating envelope (`envelope.yaml`) checked against the Nav2 speeds and, since 2026-12-08, the Nav2 accelerations at start; caps in manual drive | Safety-rated speed monitoring, speed reduced by distance to people | Checked at start only; not safety-rated; no speed-by-distance. The simulated base has no speed cap and brakes instantly from forward motion ([identification.md](identification.md)), which a real base does not |
| Obstacle and personnel detection | Lidar and the depth layer feed the Nav2 costmaps and the collision monitor | Safety-rated detection (for example a certified laser scanner) with defined protective fields | A navigation sensor, not a protective device. The back-out manoeuvre bypasses the collision monitor. People are never classified, and a moving person is not tested (task 30-D) |
| Loss of command | A base watchdog (0.5 s), a gateway lease (3 s), a dead-bridge shutdown (measured stops of 0.64 s, 3.49 s and 1.01 s in simulation) | A safe state on loss of the control link, within a defined time | Software; one drive each, at 0.2 m/s, in open floor; not a bound. A controller that keeps publishing a wrong command passes the watchdogs |
| Position loss | After a restart away from the start pose, missions and motion are refused until the operator confirms the position | Safe localisation monitoring | A wrong confirmation by the operator lets the robot act on a wrong position. No localisation health monitor yet (task 30-L) |
| Access control | PIN login, local network only, TLS, operator and reviewer roles, an audit log of changing requests | Access control for the safety functions | A shared PIN, not individual accounts. The audit log is a plain file |
| Risk assessment | None | A documented risk assessment of the machine and site | **Missing** |
| Safety-rated hardware and control | None | Safety controller, safety-rated sensors, performance level per safety function | **Missing** |
| Verification and validation | Unit and integration tests, simulation trials, the validation record | Verification of each safety function against its requirement, with evidence | Test evidence exists for the software behaviour only, not for a safety requirement |

The detailed list of checks and every gap found while building them is in [safety_monitor.md](safety_monitor.md); the manual drive is
in [manual_drive_design.md](manual_drive_design.md); the stop and loss-of-command watchdogs in
[watchdog_design.md](watchdog_design.md); roles and audit in the plan, section 27.1.

## What changing this would take

To use something like this near people, at least: a risk assessment of the robot and site; a hardware emergency stop and a safety-rated
scanner with protective fields; a safety controller that does not depend on the computer or the network; speed and separation limits
tested with people-shaped targets; verification evidence per safety function; individual accounts for the people who can command
it; and a review by someone qualified in the relevant standards. The project plan does not include this work (section 19 lists the real
hardware run as optional).

## Wording to keep

Anywhere the project is described to others, say "simulation only" and "not certified". The README does.
