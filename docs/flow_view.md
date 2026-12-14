# Agent flow, handoff and replay (plan section 12, epic 6)

The Mission tab shows the agent's workflow as a diagram, asks for the operator's answer next to it, and can step through
a stored mission with the same diagram. Read-only except the answers that were already possible (Approve, Deny).

## What is on the page

- **Flow graph.** Six nodes: Intake, Plan, Approve, Checks, Report, Email. The logic is `static/flow.js` (no page code in
  it), used by the live view and the replay, and tested with node (`test_flow_logic.py`).
  A status is never colour alone:

  | Status | Shape | Glyph | Words (screen readers) |
  |---|---|---|---|
  | not reached | circle, outline | the step's letter | "not reached" |
  | working | circle, pulses (not with reduced motion) | the letter | "current" |
  | done | circle, filled | a tick | "done" |
  | waiting for you | diamond, dashed | ... | "waiting for you" (also written under the node) |
  | failed | square | a cross | "failed" |

- **Handoff.** When the mission waits for an answer (approve the route or goal, approve an action, store a sighting) a
  strip under the graph says what is asked, with **Approve** and **Deny** buttons 44 px high. They press the buttons
  of the cards below, so there is one code path for an answer; the cards are still there with the details.
- **Replay.** "Replay a stored mission" lists the finished missions that have a saved event list (newest first, 30).
  Open one, then step with the arrows, press Play (one event every 0.7 s), or drag the slider. The graph and the list
  show the state after the chosen event; the line under the controls says "Event 7 of 23" and what it was.

![Flow graph with the handoff strip, on a phone](images/flow_handoff.png)
![Replay of a finished mission, on a phone](images/flow_replay.png)

## Where the replay data comes from

`RunRecorder.save` writes `events/<id>.ndjson` beside `records/<id>.json` every time a mission is saved, so the file is
the event list as it stood at the last save. The gateway serves it read-only: `GET /api/replay` (list) and
`GET /api/replay/<id>/events` (NDJSON, the same lines the live feed gave, with the same sequence numbers). The id must be
letters, digits, `-` or `_`. The 30-day retention (`RETENTION_DAYS`) covers the `events` folder.

## Checked

- Test: a finished mission's replay is the same list as its live feed, line for line (`test_gateway.py`).
- Test: the replay needs a session; an unknown or odd id gives 404; retention removes old event lists.
- Test (node): statuses after each event, the handoff opens at `handoff.request` and closes at the next state change.
- In the real page on a mock robot (`scripts/dev/flow_view_check.py`, phone width): the Approve node becomes a dashed
  diamond with "waiting for you" under it and in the screen reader list; the handoff strip reads "Waiting for you: approve
  the route" and goes away after Approve; after the mission, the replay lists 20 of the 20 live events, the slider's
  maximum is 20, Previous and Next stop at the ends, and the graph at the last event equals the live graph.
- `scripts/dev/a11y_audit.py` (contrast, names, targets, duplicates, sideways scroll; light and dark, phone and desktop):
  no finding on the Mission, Navigator and Photos tabs.

## Checked on a real simulator mission (2026-12-14)

`blue-barrel-near` through the gateway (`done`, 393 s, 0.25 m; `artifacts/benchmark/replay-real-2026-12-14/`). The gateway
saved `events/4775d27ec355.ndjson` (23 events); `GET /api/replay/<id>/events` returned the same 23 lines as the live
`/events` of the finished mission, byte for byte; the page listed it among the 21 stored missions and replayed it: 23 of 23
events, graph at the end Intake to Report done and Email current. The last event is `agent.idle`, which the live timeline
hides and the replay shows (now as "The agent is idle."). Checked with a fresh Chromium logged in over HTTPS (no phone).

## Not done

- Missions saved before 2026-12-14 have no event list and are not in the replay list.
- The replay is for finished missions; a running one is shown by the live view.
- The 200 ms event latency and a reconnect without gaps (section 12's acceptance) were not measured here; the feed itself
  is unchanged.
- **Phone:** the owner reported on 2026-12-14 that the page, the replay and the handoff worked on a phone. No phone model, browser, screenshot or timing was recorded.
