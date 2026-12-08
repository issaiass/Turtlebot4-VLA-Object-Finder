// Manual takeover with a deadman (plan task 32-D). A button held down sends a heartbeat five times a second; the
// robot stops by itself when heartbeats stop, so a closed page or a lost network cannot leave it driving.
(() => {
  const card = document.getElementById('manual-card');
  if (!card) return;
  const $ = (id) => document.getElementById(id);
  const HEARTBEAT_MS = 200;
  const state = { taken: false, held: null, timer: null, keys: new Set() };

  async function call(path, body) {
    const reply = await fetch(path, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    });
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) throw new Error((data.error && data.error.message) || ('HTTP ' + reply.status));
    return data;
  }

  const say = (text) => { $('manual-status').textContent = text; };

  function send() {
    const want = state.held || { linear: 0, angular: 0 };
    call('/api/manual/drive', want).catch((error) => say('The robot stops: ' + error.message));
  }

  function hold(linear, angular) {
    state.held = { linear, angular };
    if (!state.timer) { send(); state.timer = setInterval(send, HEARTBEAT_MS); }
    say('Driving. Let go to stop.');
  }

  function release() {
    state.held = null;
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
    if (state.taken) { send(); say('Stopped. Hold a button to drive.'); }  // one zero, then silence: the robot stops anyway
  }

  function show(taken) {
    state.taken = taken;
    $('manual-pad').hidden = !taken;
    $('manual-start').hidden = taken;
    if (!taken) release();
  }

  $('manual-start').addEventListener('click', async () => {
    try { await call('/api/manual/start'); show(true); say('You are driving. Hold a button to move.'); }
    catch (error) { say('Could not take over: ' + error.message); }
  });
  $('manual-end').addEventListener('click', async () => {
    release();
    try { await call('/api/manual/end'); } catch (error) { /* the robot stops by itself anyway */ }
    show(false);
  });

  card.querySelectorAll('.pad').forEach((button) => {
    const down = (event) => {
      event.preventDefault();
      button.setPointerCapture(event.pointerId);
      hold(Number(button.dataset.linear), Number(button.dataset.angular));
    };
    button.addEventListener('pointerdown', down);
    ['pointerup', 'pointercancel', 'lostpointercapture', 'pointerleave'].forEach((name) => {
      button.addEventListener(name, release);
    });
  });

  // Arrow keys hold too; any key up, a lost focus or a hidden page lets go.
  const KEYS = { ArrowUp: [1, 0], ArrowDown: [-1, 0], ArrowLeft: [0, 1], ArrowRight: [0, -1] };
  window.addEventListener('keydown', (event) => {
    if (!state.taken || !KEYS[event.key] || event.repeat) return;
    event.preventDefault();
    state.keys.add(event.key);
    hold(...KEYS[event.key]);
  });
  window.addEventListener('keyup', (event) => {
    if (!KEYS[event.key]) return;
    state.keys.delete(event.key);
    release();
  });
  window.addEventListener('blur', release);
  document.addEventListener('visibilitychange', () => { if (document.hidden) release(); });
  window.addEventListener('pagehide', release);

  // Only the operator role sees the card, and only where a robot is connected.
  async function offer() {
    try {
      const status = await (await fetch('/api/status', { credentials: 'same-origin' })).json();
      card.hidden = !(status.role === 'operator' && status.agent);
      if (card.hidden) return;
      // A reloaded page learns that a takeover is still on, so that control can be given back from it.
      const manual = await (await fetch('/api/manual', { credentials: 'same-origin' })).json();
      if (manual.active !== state.taken && !state.timer) show(!!manual.active);
    } catch (error) { card.hidden = true; }
  }
  setInterval(offer, 5000);
  offer();
})();
