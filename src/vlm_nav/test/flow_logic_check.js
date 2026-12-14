// Run by test_flow_logic.py with node: prints "ok" or throws.
const assert = require('assert');
const flow = require(process.argv[2]);
const ev = (seq, type, payload) => ({ seq, type, payload: payload || {}, ts: seq });
const events = [
  ev(1, 'mission.created'),
  ev(2, 'mission.state', { from: 'pending', to: 'planning' }),
  ev(3, 'mission.state', { from: 'planning', to: 'approving' }),
  ev(4, 'handoff.request', { kind: 'approve_goal' }),
  ev(5, 'mission.state', { from: 'approving', to: 'running' }),
  ev(6, 'tool.call', { tool: 'detect' }),
  ev(7, 'mission.state', { from: 'running', to: 'reporting' }),
  ev(8, 'mission.state', { from: 'reporting', to: 'done' }),
  ev(9, 'tool.result', { tool: 'send', ok: true }),
];
assert.deepStrictEqual(flow.statusesAt(events, 0), ['', '', '', '', '', '']);
assert.deepStrictEqual(flow.statusesAt(events, 1), ['done', 'current', '', '', '', '']);
assert.deepStrictEqual(flow.statusesAt(events, 3), ['done', 'done', 'wait', '', '', '']);
assert.deepStrictEqual(flow.handoffAt(events, 4), { kind: 'approve_goal', seq: 4 });
assert.strictEqual(flow.handoffAt(events, 5), null);  // answered by the next state change
assert.deepStrictEqual(flow.statusesAt(events, 6), ['done', 'done', 'done', 'current', '', '']);
assert.deepStrictEqual(flow.statusesAt(events, 8), ['done', 'done', 'done', 'done', 'done', 'current']);
assert.deepStrictEqual(flow.statusesAt(events, 9), ['done', 'done', 'done', 'done', 'done', 'done']);
assert.deepStrictEqual(flow.statuses('failed'), ['done', 'bad', '', '', '', '']);
assert.deepStrictEqual(flow.statuses('reporting', { checksDone: false })[3], 'current');
assert.strictEqual(flow.stateAt(events, 99), 'done');  // past the end is the end
assert.strictEqual(flow.stateAt([], 5), 'none');
assert.ok(flow.textFor(flow.statuses('approving')).includes('Approve: waiting for you'));
assert.ok(flow.textFor(flow.statuses('failed')).includes('Plan: failed'));
// a status is never colour alone: waiting and failed are named in the text list
assert.strictEqual(new Set(flow.textFor(flow.statuses('paused'))).size, 6);
console.log('ok');
