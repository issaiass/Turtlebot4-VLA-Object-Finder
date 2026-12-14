// Mission assistant page. Text from the robot or the model is always set with textContent.
(() => {
  'use strict';
  const NODES = window.flowLogic.NODES;  // static/flow.js: the logic is shared with the replay and the tests
  const $ = (id) => document.getElementById(id);
  const state = { mission: null, seq: 0, timer: null, events: [], sent: false, agent: false,
    positionTimer: null, statusTimer: null };
  window.missionView = { mission: () => state.mission };  // read by the map view
  const TABS = ['mission', 'navigator', 'reports', 'photos'];

  function toast(message, bad = false) {
    const node = document.createElement('div');
    node.className = 'toast' + (bad ? ' bad' : '');
    node.textContent = message;
    $('toasts').appendChild(node);
    setTimeout(() => node.remove(), 5000);
  }

  async function api(method, path, body) {
    const response = await fetch(path, {
      method, credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const err = data.error || { message: 'Request failed (' + response.status + ').' };
      throw Object.assign(new Error(err.message), { code: err.code, status: response.status });
    }
    return data;
  }

  function setPill(text, kind) {
    const pill = $('pill');
    pill.textContent = text;
    pill.className = 'pill ' + (kind || '');
  }

  function showApp(signedIn) {
    const wasInLogin = $('login').contains(document.activeElement);
    $('login').hidden = signedIn;
    $('app').hidden = !signedIn;
    $('logout').hidden = !signedIn;
    setPill(signedIn ? 'connected' : 'locked', signedIn ? 'ok' : '');
    $('tabs').hidden = !signedIn;
    if (!signedIn) document.dispatchEvent(new CustomEvent('tabchange', { detail: 'none' }));  // closes the camera
    $('photo-locked').hidden = true;  // the photos tab locks itself only when a request answers 401
    $('photo-app').hidden = !signedIn;
    $('statusbar').hidden = !signedIn;
    // Keyboard users: land on the PIN field when locked, and keep their place when the form disappears.
    if (!signedIn) $('pin').focus();
    else if (wasInLogin) { const link = document.querySelector('#tabs a[aria-selected="true"]') || document.querySelector('#tabs a'); if (link) link.focus(); }
    clearInterval(state.positionTimer);
    clearInterval(state.statusTimer);
    if (signedIn) {
      loadSettings(); connect(); loadPosition(); showTab();
      refreshStatusBar();
      state.positionTimer = setInterval(loadPosition, 5000);
      state.statusTimer = setInterval(refreshStatusBar, 5000);
    }
  }

  // ---- tabs and status bar (plan section 24, stage 1) -----------------------
  // The tab is kept in the URL hash. Switching tabs only shows or hides panels: polling and the mission go on.
  function currentTab() {
    const name = location.hash.replace('#', '');
    return TABS.includes(name) ? name : 'mission';
  }

  function showTab() {
    const name = currentTab();
    TABS.forEach((tab) => {
      $('tab-' + tab).hidden = tab !== name;
      const link = $('tab-link-' + tab);
      link.setAttribute('aria-selected', String(tab === name));
      link.className = tab === name ? 'current' : '';
    });
    document.dispatchEvent(new CustomEvent('tabchange', { detail: name }));
  }

  function barPill(id, text, kind) {
    const node = $(id);
    node.textContent = text;
    node.className = 'pill ' + (kind || '');
  }

  function lastEventText(entries) {
    const last = entries[entries.length - 1];
    if (!last) return 'No event yet.';
    const what = last.decision === 'rejected' ? 'rejected (' + last.reason + ')' : 'accepted';
    return 'Last event: ' + (last.source || 'input') + ' ' + what + ', ' + (last.ts || '').replace('T', ' ').slice(0, 19);
  }

  async function refreshStatusBar() {
    const status = await api('GET', '/api/status').catch(() => null);
    if (!status) { barPill('sb-mode', 'gateway not reachable', 'bad'); return; }
    barPill('sb-mode', 'mode: ' + (status.mode || '?'), status.mode === 'mock' ? 'warn' : 'ok');
    const robot = status.robot || { ready: true, reason: '' };
    barPill('sb-robot', robot.ready ? 'robot: ready' : 'robot: not ready', robot.ready ? 'ok' : 'bad');
    $('sb-robot').title = robot.reason || '';
    // 30-L: the robot does not move while AMCL and the odometry disagree; the pill says why.
    const loc = status.localization;
    if (!loc) barPill('sb-localization', 'localization: not measured', '');
    else if (!loc.healthy) barPill('sb-localization', 'localization: LOST', 'bad');
    else if (loc.level === 'uncertain') barPill('sb-localization', 'localization: uncertain', 'warn');
    else barPill('sb-localization', 'localization: ok', 'ok');
    const sure = loc && loc.uncertainty_m_rad ? ' (about ' + loc.uncertainty_m_rad[0] + ' m)' : '';
    $('sb-localization').title = loc && !loc.healthy ? loc.fault : (loc ?
      (loc.level === 'uncertain' ? 'The pose may be off' + sure + ': AMCL is slow to update or unsure.'
        : 'AMCL agrees with the odometry' + sure) : '');
    barPill('sb-role', 'role: ' + (status.role || '?'), status.role === 'reviewer' ? 'warn' : '');
    $('sb-role').title = status.role === 'reviewer' ? 'Read only: this session cannot change anything.' : '';
    const id = state.mission ? state.mission.id : status.active_mission;
    if (!id) { $('sb-event').textContent = 'No event yet.'; return; }
    const journal = await api('GET', '/api/journal/' + encodeURIComponent(id)).catch(() => null);
    $('sb-event').textContent = journal ? lastEventText(journal.entries || []) : 'No event yet.';
  }

  window.addEventListener('hashchange', showTab);

  // ---- start position -----------------------------------------------------
  function showPosition(report) {
    const card = $('position-card');
    if (report.trusted) {
      card.hidden = true;
      $('position-checked').checked = false;
      $('position-confirm').disabled = true;
      return;
    }
    const where = typeof report.x === 'number' ? ' It believes it is at (' + report.x + ', ' + report.y + ').' : '';
    $('position-text').textContent = 'The robot will not run missions: ' + report.reason + '.' + where;
    card.hidden = false;
  }

  async function loadPosition() {
    const report = await api('GET', '/api/position').catch(() => null);
    if (report) showPosition(report);
  }

  $('position-checked').addEventListener('change', () => {
    $('position-confirm').disabled = !$('position-checked').checked;
  });
  $('position-confirm').addEventListener('click', async () => {
    try {
      showPosition(await api('POST', '/api/position/confirm', { confirmed: $('position-checked').checked }));
    } catch (err) {
      toast('Confirm position: ' + err.message, true);
    }
  });

  // ---- flow graph -------------------------------------------------------
  function nodeStatus(m) {
    const checksDone = !!(m && m.stops.length && m.stops.every((x) => x.status === 'done' || x.status === 'unreachable'));
    return window.flowLogic.statuses(m ? m.state : 'none', { checksDone, emailed: state.sent });
  }

  // A status is shown by shape and glyph as well as colour: a circle works or is done, a diamond waits for the
  // operator, a square failed.
  function shapeFor(ns, cx, status) {
    if (status === 'wait') {
      const diamond = document.createElementNS(ns, 'rect');
      diamond.setAttribute('x', cx - 17); diamond.setAttribute('y', 33);
      diamond.setAttribute('width', 34); diamond.setAttribute('height', 34);
      diamond.setAttribute('transform', 'rotate(45 ' + cx + ' 50)');
      return diamond;
    }
    if (status === 'bad') {
      const square = document.createElementNS(ns, 'rect');
      square.setAttribute('x', cx - 20); square.setAttribute('y', 30);
      square.setAttribute('width', 40); square.setAttribute('height', 40);
      return square;
    }
    const circle = document.createElementNS(ns, 'circle');
    circle.setAttribute('cx', cx); circle.setAttribute('cy', 50); circle.setAttribute('r', 22);
    return circle;
  }

  function drawFlowInto(svg, list, statuses) {
    svg.querySelectorAll('g, line').forEach((n) => n.remove());
    const step = 720 / NODES.length;
    const ns = 'http://www.w3.org/2000/svg';
    NODES.forEach((node, i) => {
      const cx = step * i + step / 2;
      if (i > 0) {
        const line = document.createElementNS(ns, 'line');
        line.setAttribute('class', 'link');
        line.setAttribute('x1', step * i - 6); line.setAttribute('x2', cx - 26);
        line.setAttribute('y1', 50); line.setAttribute('y2', 50);
        svg.appendChild(line);
      }
      const g = document.createElementNS(ns, 'g');
      const shape = shapeFor(ns, cx, statuses[i]);
      shape.setAttribute('class', 'node ' + statuses[i]);
      const glyph = document.createElementNS(ns, 'text');
      glyph.setAttribute('x', cx); glyph.setAttribute('y', 56);
      glyph.setAttribute('class', statuses[i] === 'wait' || !statuses[i] ? 'glyph dark' : 'glyph');
      glyph.textContent = statuses[i] === 'done' ? '✓' : statuses[i] === 'bad' ? '×' : statuses[i] === 'wait' ? '…' : node.glyph;
      const label = document.createElementNS(ns, 'text');
      label.setAttribute('x', cx); label.setAttribute('y', 98);
      label.textContent = node.label;
      g.append(shape, glyph, label);
      if (statuses[i] === 'wait') {
        const note = document.createElementNS(ns, 'text');
        note.setAttribute('x', cx); note.setAttribute('y', 114); note.setAttribute('class', 'note');
        note.textContent = 'waiting for you';
        g.append(note);
      }
      svg.appendChild(g);
    });
    list.replaceChildren(...window.flowLogic.textFor(statuses).map((text) => {
      const li = document.createElement('li');
      li.textContent = text;
      return li;
    }));
  }

  function drawFlow() {
    drawFlowInto($('flow'), $('flow-text'), nodeStatus(state.mission));
  }

  // Handoff: when the agent waits for the operator, the same Approve and Deny as in the cards below, here beside the
  // graph so a thumb can reach them. They press those buttons, so there is one code path for an answer.
  function renderHandoff(m) {
    const strip = $('handoff');
    let text = '';
    let approve = null;
    let deny = null;
    if (m && m.state === 'approving') {
      text = m.kind === 'agent' ? 'Waiting for you: approve the goal.' : 'Waiting for you: approve the route.';
      approve = () => $('approve').click();
      deny = () => $('deny').click();
    } else if (m && m.state === 'running' && m.pending_action) {
      text = 'Waiting for you: ' + m.pending_action.text;
      approve = () => $('action-approve').click();
      deny = () => $('action-deny').click();
    }
    strip.hidden = !text;
    $('handoff-text').textContent = text;
    $('handoff-approve').onclick = approve;
    $('handoff-deny').onclick = deny;
  }

  // ---- rendering ---------------------------------------------------------
  function renderStops(m) {
    const card = $('route-card');
    const list = $('stops');
    list.replaceChildren();
    card.hidden = !(m && m.state === 'approving');
    const agent = !!(m && m.kind === 'agent');
    $('route-title').textContent = agent ? 'Proposed goal' : 'Proposed route';
    $('approve').textContent = agent ? 'Approve goal' : 'Approve route';
    $('goal-end').hidden = !agent;
    const notes = (m && agent && m.goal_notes) || [];
    $('goal-notes').hidden = !notes.length;
    $('goal-notes-list').replaceChildren(...notes.map((text) => {
      const li = document.createElement('li');
      li.textContent = text;
      return li;
    }));
    if (!m) return;
    renderRoute(m);
    if (agent) {
      m.targets.forEach((name) => {
        const li = document.createElement('li');
        li.textContent = 'Find: ' + name;
        list.appendChild(li);
      });
      const lim = m.goal_limits;
      $('goal-limits').hidden = !lim;
      if (lim) {  // 28-G.3: the envelope the agent runs in, so the operator sees the limits before approving
        $('goal-limits').textContent = 'Limits: at most ' + lim.max_steps + ' steps and ' + lim.max_minutes
          + ' minutes in all; ' + lim.search_minutes + ' minutes per search. It may visit: ' + lim.zones.join(', ') + '.';
      }
      $('goal-end').textContent = (m.end_actions.length ? 'Afterwards: ' + m.end_actions.join(', then ') : 'Nothing afterwards.')
        + (m.approve_actions ? ' Each action will wait for your approval.' : '')
        + (m.sighting_policy === 'ask' ? ' A sighting whose identity was not named will wait for your answer.'
          : ' A sighting whose identity was not named is used and marked in the report.');
      return;
    }
    m.stops.forEach((stop) => {
      const li = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = 'Stop ' + stop.id + ': ' + (stop.reason || 'no reason');
      const meta = document.createElement('div');
      meta.className = 'muted';
      meta.textContent = 'x ' + stop.x.toFixed(2) + ', y ' + stop.y.toFixed(2);
      li.append(title, meta);
      list.appendChild(li);
    });
  }

  // 31-R.2: the order that will run and its straight-line length, and a shorter order if there is one. Nothing is
  // reordered by this; the operator approves the order shown.
  function renderRoute(m) {
    const route = m.route;
    const length = $('route-length');
    const alt = $('route-alt');
    length.hidden = !route || m.kind === 'agent';
    alt.hidden = true;
    if (length.hidden) return;
    const order = route.planned.join(' → ');
    length.textContent = 'Order that will run: ' + order + '. Straight-line length ' + route.length_m.toFixed(1) + ' m'
      + (route.exact ? '' : ' (order estimated for more than 8 stops).');
    if (route.saving_m > 0.05) {
      alt.hidden = false;
      alt.textContent = 'A shorter order exists: ' + route.suggested.join(' → ') + ', '
        + route.suggested_length_m.toFixed(1) + ' m (saves ' + route.saving_m.toFixed(1)
        + ' m). It is not used: the stops run in the order shown.';
    }
  }

  function renderFound(m) {
    const agent = !!(m && m.kind === 'agent');
    $('found-card').hidden = !agent || m.state === 'approving';
    const list = $('found');
    list.replaceChildren();
    if (!agent) return;
    m.targets.forEach((name) => {
      const li = document.createElement('li');
      const hit = (m.landmarks || {})[name];
      li.textContent = hit
        ? name + ': found at x ' + hit.x.toFixed(2) + ', y ' + hit.y.toFixed(2)
        : name + ': not found yet';
      list.appendChild(li);
    });
  }

  // Per-action approval: the action that waits for an answer. The answer names it, so a late tap cannot
  // approve a different one.
  function renderAction(m) {
    const waiting = m && m.state === 'running' ? m.pending_action : null;
    const card = $('action-card');
    const fresh = !!waiting && card.dataset.request !== waiting.id;
    card.hidden = !waiting;
    card.dataset.request = waiting ? waiting.id : '';
    if (!waiting) return;
    const sighting = waiting.kind === 'sighting';
    $('action-title').textContent = sighting ? 'Store this sighting?' : 'Approve the next action';
    $('action-hint').textContent = sighting ? 'Deny drops this sighting; the search goes on.'
      : 'Deny pauses the mission without running the action.';
    $('action-all').hidden = sighting;  // approve-all applies to actions only
    $('action-text').textContent = waiting.text;
    $('action-time').textContent = 'Not answered in ' + Math.ceil(waiting.seconds_left / 60)
      + ' min: nothing is stored or run' + (sighting ? '.' : ' and the mission pauses.');
    if (fresh) {
      answerButtons(true);
      card.scrollIntoView({ block: 'center' });
    }
  }

  // Mid-run corrections (plan section 22): the words become one proposal; nothing moves until Approve, and an
  // approved one runs when the robot's current action has ended.
  function renderCorrection(m) {
    const live = !!m && (m.state === 'running' || m.state === 'paused');
    $('correction-card').hidden = !live;
    const c = live ? m.correction : null;
    $('correction-proposal').hidden = !c;
    if (!c) return;
    $('correction-effect').textContent = c.effect + (c.status === 'approved'
      ? ' Approved: it runs when the robot\'s current action ends.' : '');
    $('correction-time').textContent = c.status === 'approved'
      ? 'Dropped if not reached in ' + Math.max(1, Math.ceil((c.expires_in || 0) / 60)) + ' min.'
      : 'Waiting for your answer.';
    $('correction-approve').hidden = c.status === 'approved';
    $('correction-deny').hidden = c.status === 'approved';
  }

  async function proposeCorrection(event) {
    event.preventDefault();
    const text = $('correction-text').value.trim();
    if (!text || !state.mission) return;
    await act('Change', async () => {
      const reply = await api('POST', '/api/missions/' + state.mission.id + '/correction', { text });
      $('correction-text').value = '';
      return reply.mission;
    });
  }

  async function answerCorrection(answer) {
    const c = state.mission && state.mission.correction;
    if (!c) return;
    await act('Answer', () => api('POST', '/api/missions/' + state.mission.id + '/correction/' + c.id + '/' + answer));
  }

  const ANSWER_BUTTONS = ['action-approve', 'action-deny', 'action-all'];
  const answerButtons = (enabled) => ANSWER_BUTTONS.forEach((id) => { $(id).disabled = !enabled; });

  async function answerAction(decision) {
    const request = $('action-card').dataset.request;
    if (!request || !state.mission) return;
    answerButtons(false);  // one tap, one answer
    await act('Answer', () => api('POST', '/api/missions/' + state.mission.id + '/actions/' + request, { decision }));
    answerButtons(true);  // an answer that did not arrive can be sent again
  }

  function renderState(m) {
    const pill = $('mission-state');
    pill.textContent = m ? m.state : 'no mission';
    barPill('sb-mission', 'mission: ' + (m ? m.state : 'none'), m && m.state === 'done' ? 'ok' : m && m.state === 'paused' ? 'warn' : '');
    pill.className = 'pill ' + (m && m.state === 'done' ? 'ok' : m && m.state === 'paused' ? 'warn' : '');
    $('run').disabled = !(m && m.state === 'running' && !m.executing);
    $('resume').hidden = !(m && m.state === 'paused');
    $('end').hidden = !(m && m.state === 'paused');
    $('stop').disabled = !(m && ['planning', 'approving', 'running', 'paused'].includes(m.state));
    $('report-card').hidden = !(m && (m.state === 'reporting' || m.state === 'done'));
    $('report').disabled = !(m && m.state === 'reporting');
    $('report').hidden = !!(m && m.kind === 'agent');  // an agent mission builds its own report
    if (m && m.kind === 'agent' && m.state === 'done' && !$('recipient').value) {
      $('recipient').value = $('report-recipient').value;
    }
    $('send').hidden = !(m && m.state === 'done');
    if (m && m.state === 'done') loadPreview(m.id);
  }

  // The send button stays off until the preview of this mission's PDF has loaded, so the operator
  // sees the recipient, the sender and the exact file (with its hash) before anything is mailed.
  let previewed = null;
  async function loadPreview(id) {
    if (previewed === id) return;
    previewed = id;
    $('send-button').disabled = true;
    try {
      const pv = await api('GET', '/api/missions/' + id + '/report/preview');
      $('pv-to').textContent = pv.recipient || '(no recipient saved)';
      if (!$('recipient').value) $('recipient').value = pv.recipient || '';
      $('pv-from').textContent = pv.sender || '(no sender saved)';
      $('pv-file').textContent = pv.pdf + ', ' + Math.max(1, Math.round(pv.bytes / 1024)) + ' KB';
      $('pv-stops').textContent = String(pv.stops);
      $('pv-hash').textContent = pv.sha256;
      $('pv-open').href = '/api/missions/' + id + '/report.pdf';
      $('send-button').disabled = false;
    } catch (error) {
      previewed = null;
      $('pv-to').textContent = 'The preview could not be loaded: ' + (error.message || 'error');
    }
  }

  function describe(event) {
    const p = event.payload || {};
    switch (event.type) {
      case 'mission.created': return 'Mission created.';
      case 'mission.state': return 'State: ' + p.from + ' → ' + p.to + (p.cause ? ' (' + p.cause + ')' : '');
      case 'agent.decision': return p.text || 'Decision.';
      case 'correction.proposed': return 'Proposed: ' + p.effect;
      case 'correction.superseded': return 'The earlier proposal was replaced.';
      case 'correction.approved': return 'You approved the change; it runs when the current action ends.';
      case 'correction.denied': return 'You denied the change.';
      case 'correction.executing': return 'Running your change: ' + p.effect;
      case 'correction.result':
        return p.outcome === 'done' ? 'Your change was done.' : 'Your change did not run (' + p.outcome + ').';
      case 'handoff.request':
        return 'Waiting for your approval of the ' + (p.kind === 'approve_goal' ? 'goal.' : 'route.');
      case 'agent.idle': return 'The agent is idle.';  // kept out of the live timeline, but part of a replay
      case 'tool.call': return 'Calling ' + p.tool + '.';
      case 'tool.result':
        if (p.tool === 'classify') return 'Stop ' + p.stop_id + ' classified: ' + (p.findings || []).length + ' finding(s).';
        if (p.tool === 'report') return 'Report written (SHA-256 ' + String(p.sha256 || '').slice(0, 12) + '…).';
        if (p.tool === 'send') return p.ok ? 'Report sent.' : 'Send failed; see the journal.';
        return p.tool + (p.ok === false ? ' failed.' : ' done.');
      default: return event.type;
    }
  }

  function timelineItem(event) {
    const li = document.createElement('li');
    const time = document.createElement('time');
    time.textContent = new Date(event.ts * 1000).toLocaleTimeString();
    li.appendChild(time);
    if (event.type === 'agent.decision') {
      // Agent step card: the decision kind as a label, then the text.
      li.className = 'agent-step';
      const kind = document.createElement('span');
      kind.className = 'step-kind';
      kind.textContent = (event.payload.kind || 'step').replace(/_/g, ' ') + ' ';
      li.appendChild(kind);
    }
    li.appendChild(document.createTextNode(describe(event)));
    return li;
  }

  function addTimeline(event) {
    const li = timelineItem(event);
    $('timeline').appendChild(li);
    if ($('action-card').hidden) li.scrollIntoView({ block: 'nearest' });  // keep a waiting action on screen
  }

  // ---- replay (plan section 12): a stored mission, event by event, with the same graph and the same wording ----
  const replay = { events: [], at: 0, timer: null };

  function showReplayStep() {
    const shown = replay.events.slice(0, replay.at);
    drawFlowInto($('replay-flow'), $('replay-flow-text'), window.flowLogic.statusesAt(replay.events, replay.at));
    $('replay-timeline').replaceChildren(...shown.map(timelineItem));
    $('replay-slider').value = String(replay.at);
    const last = shown[shown.length - 1];
    $('replay-step').textContent = 'Event ' + replay.at + ' of ' + replay.events.length
      + (last ? ': ' + describe(last) : ': nothing has happened yet.');
    $('replay-prev').disabled = replay.at <= 0;
    $('replay-next').disabled = replay.at >= replay.events.length;
  }

  function stopReplayPlay() {
    if (replay.timer) clearInterval(replay.timer);
    replay.timer = null;
    $('replay-play').textContent = 'Play';
  }

  function moveReplay(to) {
    replay.at = Math.max(0, Math.min(to, replay.events.length));
    if (replay.at >= replay.events.length) stopReplayPlay();
    showReplayStep();
  }

  async function loadReplayList() {
    const body = await api('GET', '/api/replay');
    const select = $('replay-select');
    select.replaceChildren(...body.missions.map((m) => {
      const option = document.createElement('option');
      option.value = m.id;
      option.textContent = (m.created_at ? m.created_at.slice(0, 16).replace('T', ' ') + ' ' : '') + (m.status || '?')
        + ' (' + m.events + ' events): ' + (m.text || m.id).slice(0, 50);
      return option;
    }));
    $('replay-pick').hidden = false;
    if (!body.missions.length) toast('No stored mission has events yet.');
    $('replay-open').disabled = !body.missions.length;
  }

  async function openReplay() {
    const id = $('replay-select').value;
    if (!id) return;
    const response = await fetch('/api/replay/' + encodeURIComponent(id) + '/events', { credentials: 'same-origin' });
    if (!response.ok) { toast('That mission has no stored events.', true); return; }
    replay.events = (await response.text()).split('\n').filter(Boolean).map((line) => JSON.parse(line));
    $('replay-slider').max = String(replay.events.length);
    $('replay-view').hidden = false;
    stopReplayPlay();
    moveReplay(0);
  }

  function playReplay() {
    if (replay.timer) { stopReplayPlay(); return; }
    if (replay.at >= replay.events.length) moveReplay(0);
    $('replay-play').textContent = 'Pause';
    replay.timer = setInterval(() => moveReplay(replay.at + 1), 700);
  }

  $('replay-load').addEventListener('click', () => loadReplayList().catch((e) => toast(e.message || 'error', true)));
  $('replay-open').addEventListener('click', () => openReplay().catch((e) => toast(e.message || 'error', true)));
  $('replay-prev').addEventListener('click', () => { stopReplayPlay(); moveReplay(replay.at - 1); });
  $('replay-next').addEventListener('click', () => { stopReplayPlay(); moveReplay(replay.at + 1); });
  $('replay-play').addEventListener('click', playReplay);
  $('replay-slider').addEventListener('input', (e) => { stopReplayPlay(); moveReplay(Number(e.target.value)); });
  window.missionView.replay = () => ({ at: replay.at, events: replay.events.length });  // read by tests

  function refresh() {
    renderState(state.mission);
    renderStops(state.mission);
    renderAction(state.mission);
    renderCorrection(state.mission);
    renderFound(state.mission);
    renderHandoff(state.mission);
    drawFlow();
  }

  // ---- mission lifecycle ---------------------------------------------------
  let polling = false;
  async function pollEvents() {
    if (!state.mission || polling) return;  // two polls at once would add the same events twice
    polling = true;
    try {
      const response = await fetch('/api/missions/' + state.mission.id + '/events?since=' + state.seq,
        { credentials: 'same-origin' });
      if (!response.ok) return;
      const lines = (await response.text()).split('\n').filter(Boolean);
      for (const line of lines) {
        const event = JSON.parse(line);
        state.seq = Math.max(state.seq, event.seq);
        state.events.push(event);
        if (event.type !== 'agent.idle') addTimeline(event);
        if (event.type === 'tool.result' && event.payload.tool === 'send' && event.payload.ok) state.sent = true;
      }
      if (lines.length) await refreshMission();
    } catch (err) {
      setPill('reconnecting…', 'warn');
    } finally {
      polling = false;
    }
  }

  async function refreshMission() {
    const m = await api('GET', '/api/missions/' + state.mission.id).catch(() => null);
    if (m) state.mission = Object.assign(state.mission, m);
    refresh();
    await refreshRejections();
  }

  async function refreshRejections() {
    const list = $('rejections');
    const data = await api('GET', '/api/missions/' + state.mission.id + '/rejections').catch(() => null);
    list.replaceChildren();
    const entries = data ? Object.entries(data.counts) : [];
    if (!entries.length) {
      const item = document.createElement('li');
      item.textContent = 'No rejected inputs.';
      list.appendChild(item);
      return;
    }
    for (const [reason, count] of entries) {
      const item = document.createElement('li');
      item.textContent = reason + ' × ' + count;
      list.appendChild(item);
    }
  }

  function startPolling() {
    clearInterval(state.timer);
    state.timer = setInterval(pollEvents, 1000);
  }

  // After login: is the agent connected, and is a mission already active (for example after a page reload)?
  async function connect() {
    const status = await api('GET', '/api/status').catch(() => null);
    if (!status) return;
    state.agent = !!status.agent;
    $('approve-actions-row').hidden = !state.agent;
    $('sighting-ask-row').hidden = !state.agent;
    if (status.active_mission && !state.mission) {
      state.mission = { id: status.active_mission };
      state.seq = 0;
      $('timeline').replaceChildren();
      await pollEvents();
      await refreshMission();
      startPolling();
    }
  }

  async function act(label, fn) {
    try {
      const result = await fn();
      if (result) state.mission = Object.assign(state.mission || {}, result);
      refresh();
      await pollEvents();
    } catch (err) {
      toast(label + ': ' + err.message, true);
      if (err.code === 'POSITION_UNCONFIRMED') { loadPosition(); refresh(); await pollEvents(); }
    }
  }

  // ---- wiring ---------------------------------------------------------------
  $('login-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await api('POST', '/api/login', { pin: $('pin').value });
      $('pin').value = '';
      showApp(true);
      refresh();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('logout').addEventListener('click', async () => {
    await api('POST', '/api/logout').catch(() => {});
    clearInterval(state.timer);
    showApp(false);
  });

  // Push to talk: hold the button to record, release to send the recording to the gateway for transcription.
  // The transcript goes into the mission box; the operator still presses Create (nothing runs from speech alone).
  async function transcribe(blob) {
    try {
      const response = await fetch('/api/voice/transcribe?languages=' + encodeURIComponent($('language').value), {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': blob.type || 'audio/webm' }, body: blob,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        toast((data.error && data.error.message) || 'Voice input failed.', true);
      } else {
        $('text').value = data.text || '';
        toast(data.text ? 'Heard: ' + data.text : 'Nothing was heard.');
      }
    } finally {
      $('mic').textContent = 'Hold to talk';
    }
  }

  let pushToTalk = null;  // { start, stop } once the microphone is available
  (function setupPushToTalk() {
    const mic = $('mic');
    const canRecord = !!(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    if (!canRecord) {
      mic.disabled = true;
      mic.textContent = 'Voice unavailable';
      mic.title = 'This browser cannot record audio here (needs HTTPS and a microphone).';
      return;
    }
    let recorder = null;
    let chunks = [];
    let stream = null;
    const start = async () => {
      if (recorder) return;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (error) {
        toast('Microphone access was refused.', true);
        return;
      }
      chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = (event) => { if (event.data && event.data.size) chunks.push(event.data); };
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        recorder = null;
        await transcribe(blob);
      };
      recorder.start();
      mic.textContent = 'Listening… release to stop';
    };
    const stop = () => {
      if (recorder && recorder.state === 'recording') {
        mic.textContent = 'Transcribing…';
        recorder.stop();
      }
    };
    pushToTalk = { start, stop };
    mic.addEventListener('pointerdown', start);
    mic.addEventListener('pointerup', stop);
    mic.addEventListener('pointerleave', stop);
    mic.addEventListener('keydown', (event) => {
      if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); start(); }
    });
    mic.addEventListener('keyup', (event) => {
      if (event.key === ' ' || event.key === 'Enter') stop();
    });
  })();

  // ---- keyboard ------------------------------------------------------------
  // Space (held) is push to talk on the Mission tab; it is ignored while typing or on a focused control, so it
  // never types a command by itself and never presses a button. Escape is STOP from anywhere once logged in.
  const typing = (el) => !!el && (['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'A'].includes(el.tagName) || el.isContentEditable);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      if (currentTab() === 'navigator' && !$('nav-cancel').hidden && !$('nav-cancel').disabled) $('nav-cancel').click();
      if (!$('stop').disabled) $('stop').click();
      return;
    }
    if (event.code !== 'Space' || event.repeat || !pushToTalk || typing(event.target)) return;
    if (currentTab() !== 'mission' || $('app').hidden) return;
    event.preventDefault();
    pushToTalk.start();
  });
  document.addEventListener('keyup', (event) => {
    if (event.code === 'Space' && pushToTalk && !typing(event.target)) pushToTalk.stop();
  });
  window.addEventListener('blur', () => { if (pushToTalk) pushToTalk.stop(); });

  $('compose').addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = $('text').value.trim();
    if (!text) { toast('Type a mission first.', true); return; }
    await act('Create mission', async () => {
      clearInterval(state.timer);
      state.events = []; state.seq = 0; state.sent = false; state.mission = null;
      $('timeline').replaceChildren();
      $('recipient').value = '';
      const body = { text, language: $('language').value };
      if (state.agent) {
        body.approve_actions = $('approve-actions').checked;
        body.sighting_policy = $('sighting-ask').checked ? 'ask' : 'flag';
        // The agent reads the sentence into a goal in one call; nothing moves until it is approved and run.
        let planned;
        try {
          planned = await api('POST', '/api/agent/missions', body);
        } catch (error) {
          refresh();
          if (error.code === 'TASK_SCHEMA_INVALID' || error.code === 'TASK_LANDMARK_UNKNOWN') {
            throw new Error('The goal could not be read from that sentence. ' + error.message);
          }
          throw error;
        }
        state.mission = planned;
        startPolling();
        return planned;
      }
      const created = await api('POST', '/api/missions', body);
      state.mission = created;
      startPolling();
      const planned = await api('POST', '/api/missions/' + created.id + '/plan');
      return planned;
    });
  });

  $('approve').addEventListener('click', () => act('Approve', () =>
    api('POST', '/api/missions/' + state.mission.id + '/approve')));
  $('deny').addEventListener('click', () => act('Deny', async () => {
    await api('POST', '/api/missions/' + state.mission.id + '/stop');
    return null;
  }));
  $('run').addEventListener('click', () => {
    $('run').disabled = true;  // one click, one run
    const path = state.mission.kind === 'agent' ? '/agent/run' : '/run';
    act('Run', () => api('POST', '/api/missions/' + state.mission.id + path));
  });
  $('correction-form').addEventListener('submit', proposeCorrection);
  $('correction-approve').addEventListener('click', () => answerCorrection('approve'));
  $('correction-deny').addEventListener('click', () => answerCorrection('deny'));
  $('action-approve').addEventListener('click', () => answerAction('approve'));
  $('action-deny').addEventListener('click', () => answerAction('deny'));
  $('action-all').addEventListener('click', () => answerAction('approve_all'));
  $('end').addEventListener('click', () => act('End mission', () =>
    api('POST', '/api/missions/' + state.mission.id + '/cancel')));
  $('stop').addEventListener('click', () => act('Stop', () =>
    api('POST', '/api/missions/' + state.mission.id + '/stop')));
  $('action-stop').addEventListener('click', () => $('stop').click());
  $('resume').addEventListener('click', () => act('Resume', () =>
    api('POST', '/api/missions/' + state.mission.id + '/resume', { confirmed: true })));
  $('report').addEventListener('click', () => act('Report', async () => {
    const out = await api('POST', '/api/missions/' + state.mission.id + '/report');
    const settings = await api('GET', '/api/settings').catch(() => ({}));
    if (settings.report_recipient) $('recipient').value = settings.report_recipient;
    return out.mission;
  }));
  // ---- speech output ------------------------------------------------------
  // Reads the latest timeline entry aloud in the selected language. Only the text is sent to the gateway.
  $('speak').addEventListener('click', async () => {
    const items = $('timeline').querySelectorAll('li');
    const last = items.length ? items[items.length - 1].textContent.trim() : '';
    if (!last) { toast('Nothing to read yet.', true); return; }
    const button = $('speak');
    button.disabled = true;
    try {
      const response = await fetch('/api/voice/speak', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: last.replace(/^\d{1,2}:\d{2}(:\d{2})?\s*(AM|PM)?/i, '').trim(), language: $('language').value }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        toast((data.error && data.error.message) || 'Speech output failed.', true);
        return;
      }
      const audio = $('speech-audio');
      audio.src = URL.createObjectURL(await response.blob());
      await audio.play();
    } catch (error) {
      toast('Speech output failed.', true);
    } finally {
      button.disabled = false;
    }
  });

  // ---- settings -----------------------------------------------------------
  async function loadSettings() {
    const data = await api('GET', '/api/settings').catch(() => null);
    if (!data) return;
    $('report-recipient').value = data.report_recipient || '';
    $('sender-address').value = data.sender_address || '';
  }

  $('settings').addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = $('settings-status');
    status.textContent = 'Saving…';
    try {
      const saved = await api('PUT', '/api/settings', {
        report_recipient: $('report-recipient').value.trim(),
        sender_address: $('sender-address').value.trim(),
      });
      status.textContent = 'Saved: reports go to ' + saved.report_recipient + '.';
    } catch (error) {
      status.textContent = error.message || 'Settings were not saved.';
    }
  });

  $('send').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!$('confirm').checked) { toast('Tick the confirmation first.', true); return; }
    if (!window.confirm('Send ' + $('pv-file').textContent + ' to ' + $('recipient').value + '?')) return;
    await act('Send', () => api('POST', '/api/missions/' + state.mission.id + '/send',
      { recipient: $('recipient').value, confirmed: true }));
  });

  // Start: check whether a session cookie is already valid.
  api('GET', '/api/status').then(() => showApp(true)).catch(() => showApp(false));
  refresh();
})();
