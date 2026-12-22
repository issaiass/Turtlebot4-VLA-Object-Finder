# Five-minute reading guide

Read these parts in order. Each step gives the file, the section to open, and what to look for. If you have only one
minute, do step 1.

| Time | Read | What to look for |
|---|---|---|
| 0:00 to 1:00 | [README.md](../README.md), top of the page | The one-sentence description, the simulation-only warning, and the benchmark lines (18 of 18 on 2026-12-05 and 2026-12-07, and 11 of 18 on the current code, 2026-12-21). |
| 1:00 to 2:00 | README, **"Not a VLA model"** and the table **"What the model does, and what code does"** | Which parts are done by the model and which by code. The model never sends a velocity; Nav2 drives the robot. |
| 2:00 to 3:00 | README, **"Benchmark results"** and its **"Limits of this run"** list | The pass rule (stored position within 0.5 m of the truth), the per-scenario table, and why 18 of 18 is not a success rate. Also read the note that 18 of 18 was the second attempt on 2026-12-07. |
| 3:00 to 4:00 | [ARCHITECTURE.md](../ARCHITECTURE.md), **section 2** (system diagram) and **section 3** (core components) | Which container runs which part, and where the model call sits between the browser and Nav2. |
| 4:00 to 5:00 | Code, three files and one test: `src/vlm_nav/vlm_nav/agent_actions.py`, `perception.py`, `navigator.py`, and `src/vlm_nav/test/test_agent_safety.py` | In `agent_actions.py`, the list of allowed actions and the checks run before any action. In `perception.py`, the model call and the box parsing. In `navigator.py`, the goal placement. In the test, what is checked. |

Then, if you want the limits in writing, open [docs/safety.md](safety.md) and read its **Statement** section. It says the
project is simulation-only and not certified.

To find a measurement, its script, its result file and its document, use the table "Measurements: script, result and document" in the README (section Repository layout).

## After reading, you should be able to answer

1. What does the vision-language model decide, and what does code decide?
2. What counts as a passed trial in the benchmark, and why is 18 of 18 not a success rate?
3. Which parts of the system have been run on a physical robot? (None.)
4. What stops the robot, and is it an emergency stop? (Software Stop, not an emergency stop; see `docs/safety.md`.)
5. Where would you change the allowed actions, and where would you change the navigation settings?
   (`agent_actions.py`; `src/vlm_nav_bringup/config/warehouse.yaml` and `nav2.yaml`.)

## Optional: run it

The Quick start in the README runs the simulation in Docker. The first build and the model download are slow (the
README marks that step as slow); later starts are much quicker.

## Where to go next

- [docs/summary.md](summary.md): the one-page summary of results, stack and limits.
- [docs/validation.md](validation.md): measured timings and the full benchmark history.
- [docs/plan.md](plan.md): the agreed plan, decisions and open items.
