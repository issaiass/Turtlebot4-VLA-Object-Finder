// Navigator tab: readiness, camera, instruction and what the model sees, through the gateway (plan 24-S.5, 24-N.2).
// Text from the robot or the model is always set with textContent. The camera stream and the status poll run only
// while this tab is open, so a hidden tab holds no connection.
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const CHECKS = [
    ['model', 'Model'], ['camera', 'Camera'], ['calibration', 'Depth calibration'], ['tf', 'Transforms'],
    ['clock', 'Clock'], ['nav2', 'Navigation (Nav2)'], ['odometry', 'Odometry'], ['start_position', 'Start position'],
  ];
  const LABELS = { seeing: 'Inspecting frame', thinking: 'Thinking', confirming: 'Confirming object',
    searching: 'Searching', searching_navigation: 'Moving to search view', navigating: 'Navigating',
    validating: 'Validating detection' };
  const state = { timer: null, open: false, busy: false };

  function renderStatus(status) {
    const items = CHECKS.map(([key, label]) => [label, !!(status.checks || {})[key]]);
    items.push(['Stationary', status.stationary === true]);
    $('nav-checks').replaceChildren(...items.map(([label, ok]) => {
      const item = document.createElement('li');
      item.className = ok ? 'ok' : 'bad';
      const name = document.createElement('span'); name.textContent = label;
      const mark = document.createElement('b'); mark.textContent = ok ? 'ready' : 'not ready';
      item.append(name, mark);
      return item;
    }));
    $('nav-ready-text').textContent = status.ready ? 'Ready: the robot can take an instruction.'
      : (status.reasons || ['Not ready.']).join(' · ');
    const target = status.target;
    $('nav-target').textContent = target ? 'Last target (' + target.frame + '): ' + Number(target.x).toFixed(2)
      + ', ' + Number(target.y).toFixed(2) + ' m' : '';
  }

  // Detection history: the last frames the model marked, newest first, with the verdict of each. The pictures
  // already carry the box. Colours follow the band decided in Python (detection_marks.py); the label is always text.
  const BANDS = { red: '#f85149', yellow: '#e3b341', green: '#3fb950', grey: '#9aa7b4' };
  const HISTORY_SHOWN = 8;
  const history = { key: '', pinned: null, marks: [] };
  const num = (name, value) => name + ': ' + (typeof value === 'number' ? value.toFixed(2) : '–');
  const verdict = (m) => m.label + ': ' + m.status + ', ' + num('score', m.score) + ', ' + num('similarity', m.similarity);

  function showBig(mark) {
    const big = $('nav-history-big');
    big.hidden = !mark;
    if (!mark) return;
    const image = $('nav-history-image');
    if (image.dataset.id !== String(mark.id)) {
      image.dataset.id = String(mark.id);
      image.src = '/api/navigator/detection/' + mark.id + '.jpg';
    }
    big.style.setProperty('--mark', BANDS[mark.band] || BANDS.grey);
    $('nav-history-text').textContent = verdict(mark) + ', ' + mark.age + ' s ago.' + (mark.reason ? ' ' + mark.reason : '');
  }

  function renderHistory(marks) {
    history.marks = marks.slice(-HISTORY_SHOWN).reverse();
    if (history.pinned !== null && !history.marks.some((m) => m.id === history.pinned)) history.pinned = null;
    $('nav-history-empty').hidden = history.marks.length > 0;
    const key = history.marks.map((m) => m.id).join(',') + ':' + history.pinned;
    const shown = history.marks.find((m) => m.id === history.pinned) || history.marks[0];
    showBig(shown);
    if (key === history.key) return;
    history.key = key;
    $('nav-history').replaceChildren(...history.marks.map((m) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.style.setProperty('--mark', BANDS[m.band] || BANDS.grey);
      button.setAttribute('aria-pressed', String(m.id === history.pinned));
      button.setAttribute('aria-label', '#' + m.id + ' ' + verdict(m));
      const thumb = document.createElement('img');
      thumb.loading = 'lazy';
      thumb.alt = '';
      thumb.src = '/api/navigator/detection/' + m.id + '.jpg';
      const caption = document.createElement('span');
      caption.textContent = m.label + ' · ' + m.status;
      button.append(thumb, caption);
      button.addEventListener('click', () => {
        history.pinned = history.pinned === m.id ? null : m.id;
        renderHistory(history.marks.slice().reverse());
      });
      item.append(button);
      return item;
    }));
  }

  async function pollHistory() {
    try {
      const response = await fetch('/api/navigator/telemetry', { credentials: 'same-origin' });
      const data = await response.json().catch(() => ({}));
      if (response.ok && Array.isArray(data.detections)) renderHistory(data.detections);
    } catch (error) {
      // The strip keeps what it shows; the readiness line already reports an unreachable navigator.
    }
  }

  async function poll() {
    pollHistory();
    try {
      const response = await fetch('/api/navigator/status', { credentials: 'same-origin' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error((data.error && data.error.message) || 'The navigator does not answer.');
      renderStatus(data);
    } catch (error) {
      $('nav-ready-text').textContent = error.message;
      $('nav-checks').replaceChildren();
    }
  }

  // Depth overlay: a colour picture of the latest depth frame, refreshed once a second while the box is ticked
  // and the tab is open. Unusable depth is magenta (drawn by the navigator side, nav_view.depth_view).
  const depth = { timer: null };
  function syncDepth() {
    clearInterval(depth.timer);
    const on = state.open && $('nav-depth-toggle').checked;
    $('nav-depth-key').hidden = !on;
    const layer = $('nav-depth');
    layer.hidden = !on;
    if (!on) { layer.removeAttribute('src'); return; }
    // Each frame is loaded off screen and swapped in when ready, so the layer never goes blank between frames.
    let loading = false;
    const refresh = () => {
      if (loading) return;
      loading = true;
      const next = new Image();
      next.onload = () => { loading = false; if (!layer.hidden) layer.src = next.src; };
      next.onerror = () => { loading = false; };
      next.src = '/api/navigator/depth.jpg?t=' + Date.now();
    };
    refresh();
    depth.timer = setInterval(refresh, 1000);
  }
  $('nav-depth-toggle').addEventListener('change', syncDepth);

  function setOpen(open) {
    if (open === state.open) return;
    state.open = open;
    clearInterval(state.timer);
    const camera = $('nav-camera');
    if (open) {
      camera.src = '/api/navigator/video_feed?t=' + Date.now();
      camera.hidden = false;
      poll();
      state.timer = setInterval(poll, 3000);
    } else {
      camera.hidden = true;
      camera.removeAttribute('src');  // closes the stream
    }
  }

  function observation(text) {
    const list = $('nav-observations');
    const item = document.createElement('li');
    item.textContent = text;
    list.append(item);
    while (list.children.length > 24) list.removeChild(list.firstElementChild);
  }

  function handle(event) {
    if (event.type === 'feedback') {
      const distance = ['navigating', 'searching_navigation'].includes(event.status) && typeof event.distance === 'number'
        ? ' · ' + event.distance.toFixed(2) + ' m remaining' : '';
      $('nav-progress').textContent = (LABELS[event.status] || event.status) + distance;
      if (event.status === 'seeing' && event.text) observation(event.text);
      else if (event.text) $('nav-response').textContent = event.text;
    } else if (event.type === 'done') {
      $('nav-progress').textContent = event.success ? 'Navigation complete.' : 'Request ended.';
      $('nav-response').textContent = (event.response || '') + '\n' + (event.message || '');
    } else if (event.type === 'error') {
      throw new Error(event.message);
    }
  }

  async function send(prompt) {
    const response = await fetch('/api/navigator/infer', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const error = data.error;
      throw new Error(error && error.message ? error.message : typeof error === 'string' ? error : 'Request failed.');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let end;
      while ((end = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, end);
        buffer = buffer.slice(end + 1);
        if (line) handle(JSON.parse(line));
      }
    }
  }

  $('nav-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (state.busy) return;
    state.busy = true;
    $('nav-send').disabled = true;
    $('nav-response').textContent = '';
    $('nav-observations').replaceChildren();
    $('nav-progress').textContent = 'Submitting…';
    try {
      await send($('nav-prompt').value);
    } catch (error) {
      $('nav-progress').textContent = error.message;
    } finally {
      state.busy = false;
      $('nav-send').disabled = false;
      poll();
    }
  });

  $('nav-cancel').addEventListener('click', async () => {
    try {
      const response = await fetch('/api/navigator/cancel', { method: 'POST', credentials: 'same-origin' });
      const data = await response.json().catch(() => ({}));
      $('nav-progress').textContent = data.cancellation_requested
        ? 'Cancellation requested; waiting for confirmation.' : 'No active request.';
    } catch (error) {
      $('nav-progress').textContent = 'Unable to request cancellation.';
    }
  });

  document.addEventListener('tabchange', () => setTimeout(syncDepth, 0));
  document.addEventListener('tabchange', (event) => setOpen(event.detail === 'navigator'));
})();
