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

## Limits

- **Not connected to missions.** The gateway and the robot agent build `AgentLoop` without a landmark store, so no
  mission reads or writes this file today. Only unit tests exercise it, and nothing was run in the simulator. Wiring it
  (plan 29-M.4) changes behaviour: a stored landmark is used without a search, so the benchmark must start from an
  empty store, and a landmark that has moved must be looked at again before it is trusted.
- The run index mirrors the file's name, label, position and time. It does not carry `moved`, `moves` or `sightings`.
- A moved object is detected only when it is stored again: nothing checks a stored landmark that nobody looks at.
