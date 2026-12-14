// Flow graph logic (plan section 12): which step is done, current, waiting or failed. No DOM here, so the live view,
// the replay and the tests (node) use the same code. The live view passes the mission's state; the replay derives it
// from the stored events up to the step shown.
(function (root) {
  'use strict';
  const NODES = [
    { id: 'intake', label: 'Intake', glyph: 'I' },
    { id: 'plan', label: 'Plan', glyph: 'P' },
    { id: 'approve', label: 'Approve', glyph: 'A' },
    { id: 'checks', label: 'Checks', glyph: 'C' },
    { id: 'report', label: 'Report', glyph: 'R' },
    { id: 'email', label: 'Email', glyph: '@' },
  ];
  // Status per node: '' not reached, 'current' working, 'done', 'wait' waiting for the operator, 'bad' failed.
  const STATES = {
    none: ['', '', '', '', '', ''],
    pending: ['done', 'current', '', '', '', ''],
    planning: ['done', 'current', '', '', '', ''],
    approving: ['done', 'done', 'wait', '', '', ''],
    running: ['done', 'done', 'done', 'current', '', ''],
    paused: ['done', 'done', 'done', 'wait', '', ''],
    reporting: ['done', 'done', 'done', 'done', 'current', ''],
    done: ['done', 'done', 'done', 'done', 'done', 'current'],
    failed: ['done', 'bad', '', '', '', ''],
    cancelled: ['done', 'bad', '', '', '', ''],
  };

  // `checksDone`: every stop is finished (while reporting, the checks node shows it). `emailed`: the report was sent.
  function statuses(state, options) {
    const opts = options || {};
    const row = (STATES[state] || STATES.none).slice();
    if (state === 'reporting' && !opts.checksDone) row[3] = 'current';
    if (state === 'done' && opts.emailed) row[5] = 'done';
    return row;
  }

  function upTo(events, count) {
    return events.slice(0, Math.max(0, Math.min(count, events.length)));
  }

  // The mission state after the first `count` events.
  function stateAt(events, count) {
    let state = 'none';
    for (const event of upTo(events, count)) {
      if (event.type === 'mission.created') state = 'pending';
      else if (event.type === 'mission.state') state = event.payload.to;
    }
    return state;
  }

  function emailedAt(events, count) {
    return upTo(events, count).some((e) => e.type === 'tool.result' && e.payload.tool === 'send' && e.payload.ok);
  }

  // What the operator is asked for after `count` events, or null. A request is answered by the next state change or
  // by a later event of the kinds below.
  function handoffAt(events, count) {
    let open = null;
    for (const event of upTo(events, count)) {
      if (event.type === 'handoff.request') open = { kind: event.payload.kind || 'route', seq: event.seq };
      else if (open && (event.type === 'mission.state' || event.type === 'action.answered')) open = null;
    }
    return open;
  }

  function statusesAt(events, count) {
    const state = stateAt(events, count);
    return statuses(state, { checksDone: state === 'reporting' || state === 'done', emailed: emailedAt(events, count) });
  }

  function textFor(statusList) {
    return NODES.map((node, i) => node.label + ': ' + (statusList[i] === 'wait' ? 'waiting for you'
      : statusList[i] === 'bad' ? 'failed' : statusList[i] || 'not reached'));
  }

  const api = { NODES, statuses, stateAt, emailedAt, handoffAt, statusesAt, textFor, upTo };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.flowLogic = api;
}(typeof window !== 'undefined' ? window : globalThis));
