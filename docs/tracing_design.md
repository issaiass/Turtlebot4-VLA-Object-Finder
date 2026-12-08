# Design: tracing (plan tasks 27-T.1 to 27-T.4)

Status: built and tested 2026-12-08 on the mock world and the real gateway. No robot mission was traced yet.

## What a span is

One JSON line in `<store>/traces/<mission id>.jsonl`, written when the span ends: `trace_id` (the mission id, or `-` before
a request has one), `span_id`, `parent_id`, `name`, `start`, `duration_ms`, `status` (`ok` or `error`), `attrs`, `dropped_attrs`.
Read them with `GET /api/missions/<id>/trace` (operator and reviewer) or the file.

| Span | Made by | Attributes |
|---|---|---|
| `agent.step` | the agent loop, one per step | `step`, and `end` when the loop ended in that step |
| `vlm.decide` | one model answer for the next action (a retry is another span) | `step`, `attempt` |
| `tool.<action>` | each action the loop performs; `tool.look` is the one that runs the vision model | `error` when it failed |
| `gateway.request` | each changing request (POST, PUT, PATCH, DELETE) through the session check, except the drive heartbeat | `route` (the template, not the URL), `method`, `status` |

`vlm.decide` and `tool.*` are children of the step they ran in. A request that has no mission id yet (creating a mission) goes
to `traces/-.jsonl`. Read requests are not traced, because the page polls them every second.

## What can never be in a span

Only numbers, booleans and strings of 64 characters or less are kept. An attribute whose name looks like a prompt, text,
transcript, answer, message, input, content, detail or a secret (pass, pin, secret, token, key, cookie) is dropped and counted in
`dropped_attrs`. An exception becomes its class name, never its message. The test feeds a prompt and a PIN through and finds
neither in the file.

## Export

`Tracer(folder, exporter=callable)` hands each span dict to the exporter after the journal line is written. A failing exporter is
ignored. No OpenTelemetry exporter is built (it would add a dependency and a collector); the span fields follow its model so one
can be added without changing the callers.

## Limits

- Spans are written when they end, so the file is in end order (a step comes after its children).
- A robot restart in the middle of a step leaves no span for that step.
- The trace folder is kept for `RETENTION_DAYS` days, like the journal.
- Attributes of the vision model call (image size, model time) are not separate spans; `tool.look` times the whole look.
- Not measured: the cost of tracing on a robot mission (a span is one small file append).
