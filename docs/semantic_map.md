# Landmarks that remember and can move (plan 29-M)

`LandmarkStore` (`src/vlm_nav/vlm_nav/memory.py`) keeps the objects the agent found, as exact poses in a JSON file.
It now also remembers how often and when an object was seen, and whether it moved.

## What a landmark holds

| Field | Meaning |
|---|---|
| `found_at` | when it was first stored (never changes) |
| `last_seen` | when it was last sighted |
| `sightings` | how many times it was stored under this name and label |
| `moved` | true once a sighting landed far from the stored position |
| `moves` | the earlier positions, oldest first: `{x, y, last_seen}` (when it was last seen there) |

## Rule when a landmark is stored again

Same name, same label:

- **Within `MOVED_M` (1.0 m)** of the stored position: the same object seen again. The position and photo become the
  newest, `last_seen` is updated, `sightings` goes up.
- **Farther than 1.0 m:** the object moved. The old position goes into `moves`, the new one is current, `moved` is set.
  Nothing is overwritten without a record.

Same name, another label: the new landmark replaces the old one, as before.

`MOVED_M` is chosen, not measured: twice the 0.5 m a sighting may be off and still pass the benchmark, so ordinary
measurement scatter (0.2 to 0.47 m in the benchmark) is not read as a move. An object that moves less than a metre is not
seen as moved. A file written before these fields existed still loads (`last_seen` is its `found_at`).

## Tests

Seven tests in `src/vlm_nav/test/test_memory.py` (plan 29-M.3): both positions kept and marked moved, written and read
back after a restart, a second move adds a second record, the 1.0 m limit is strict, another label replaces, and an old
file loads.

## In gateway missions (plan 29-M.4)

`LANDMARK_STORE=1` (compose, gateway) gives `MissionService` a `LandmarkStore` on `landmarks.json` in the mission store
folder (the file the run index already mirrors). It is **off by default**, so the 18-trial benchmark and every other
mission run as before; a benchmark must never run with it on, because stored finds would change what it measures.

- **Store each sighting:** every landmark an agent mission stores is written to the file (a later sighting more than 1.0 m
  away marks it moved, as above).
- **Look again before trusting:** a stored landmark is *not* counted as found in a new mission. The loop keeps it as
  "remembered": the hint tells the agent where it was stored (and that it was seen to move before), and that it is not
  found until seen again, so it should `goto_landmark` there and `look`, once. If the object is there it is stored again
  (sightings go up); if not, the agent searches as usual and a sighting elsewhere marks it moved.
- The prompt's "Known landmarks" line still lists only what this mission found.
- `AgentLoop(trust_stored=True)`, the default, keeps the earlier behavior (stored landmarks count as found); only the
  gateway sets it to False.

Tests: `test_agent_loop.py` (remembered, still there, moved, looked at once) and `test_agent_service.py` (a mission
writes the store and the next one, with the chair gone, does not finish; no store, nothing kept).

## Limits

- **Connected to gateway missions, off by default** (plan 29-M.4, see the next section). Only unit tests exercise it;
  nothing was run in the simulator or on the robot.
- The run index mirrors the file's name, label, position and time. It does not carry `moved`, `moves` or `sightings`.
- A moved object is detected only when it is stored again: nothing checks a stored landmark that nobody looks at.
