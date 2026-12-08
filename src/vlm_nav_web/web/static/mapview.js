// Read-only map in the Mission tab (plan section 25): map, costmap, path, trail, robot, stops, landmarks.
// Everything comes from the navigator through the gateway; nothing here sends a command.
(() => {
  const canvas = document.getElementById('mv-canvas');
  if (!canvas) return;
  const $ = (id) => document.getElementById(id);
  const mapImage = new Image();
  const costImage = new Image();
  const view = { data: null, zoom: 1, pan: { x: 0, y: 0 }, mapKey: '', costVersion: null, drag: null };
  const checked = (name) => $('mv-' + name).checked;
  const STOP_COLOURS = { done: '#2ea043', pending: '#8a94a3', unreachable: '#d1242f', skipped: '#bf8700' };

  async function poll() {
    if ($('tab-mission').hidden || document.hidden) return;
    try {
      const reply = await fetch('/api/navigator/telemetry', { credentials: 'same-origin' });
      if (reply.status === 401) return;  // not signed in yet
      if (!reply.ok) throw new Error('HTTP ' + reply.status);
      view.data = await reply.json();
      loadImages(view.data);
      $('mv-empty').hidden = !!view.data.map;
    } catch (error) {
      $('mv-empty').hidden = false;
      $('mv-empty').textContent = 'The map is not available (' + error.message + ').';
    }
    draw();
  }

  function loadImages(data) {
    if (data.map) {
      const key = JSON.stringify(data.map);
      if (key !== view.mapKey) { view.mapKey = key; mapImage.src = '/api/navigator/map.png?' + Date.now(); }
    }
    const cost = data.costmaps && data.costmaps.global;
    if (cost && checked('costmap') && view.costVersion !== cost.version && (costImage.complete || !costImage.src)) {
      view.costVersion = cost.version;
      costImage.src = '/api/navigator/costmap/global.png?v=' + cost.version;
    }
  }

  function polyline(context, points, project, colour, width) {
    if (!points || points.length < 2) return;
    context.beginPath();
    points.forEach(([x, y], index) => {
      const [px, py] = project(x, y);
      if (index) context.lineTo(px, py); else context.moveTo(px, py);
    });
    context.strokeStyle = colour;
    context.lineWidth = width;
    context.stroke();
  }

  function marker(context, px, py, colour, label, square) {
    context.beginPath();
    if (square) context.rect(px - 6, py - 6, 12, 12); else context.arc(px, py, 6, 0, 2 * Math.PI);
    context.fillStyle = colour;
    context.fill();
    context.strokeStyle = '#fff';
    context.lineWidth = 2;
    context.stroke();
    if (label) {
      context.fillStyle = '#111';
      context.font = '12px sans-serif';
      context.fillText(label, px + 9, py - 7);
    }
  }

  function draw() {
    const data = view.data;
    const info = data && data.map;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!info || !width || !height || !mapImage.complete || !mapImage.naturalWidth) return;
    const ratio = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * ratio)) canvas.width = Math.round(width * ratio);
    if (canvas.height !== Math.round(height * ratio)) canvas.height = Math.round(height * ratio);
    const context = canvas.getContext('2d');
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.imageSmoothingEnabled = false;
    context.clearRect(0, 0, width, height);
    const scale = Math.min(width / info.width, height / info.height) * view.zoom;
    const left = (info.width - width / scale) / 2 + view.pan.x;
    const top = (info.height - height / scale) / 2 + view.pan.y;
    const cell = (x, y) => [(x - info.origin_x) / info.resolution, info.height - (y - info.origin_y) / info.resolution];
    const project = (x, y) => { const [c, r] = cell(x, y); return [(c - left) * scale, (r - top) * scale]; };
    const metre = scale / info.resolution;
    context.drawImage(mapImage, -left * scale, -top * scale, info.width * scale, info.height * scale);
    const cost = data.costmaps && data.costmaps.global;
    if (cost && checked('costmap') && costImage.complete && costImage.naturalWidth) {
      const [px, py] = project(cost.x, cost.y);
      const h = cost.height * cost.resolution * metre;
      context.save();
      context.globalAlpha = 0.5;
      context.translate(px, py);
      context.rotate(-cost.yaw);
      context.drawImage(costImage, 0, -h, cost.width * cost.resolution * metre, h);
      context.restore();
    }
    if (checked('path')) {
      polyline(context, data.trail, project, '#8b7cf6', 2);
      if (data.target) polyline(context, data.plan, project, '#ff9f1c', 3);  // only while a goal is active
    }
    const mission = window.missionView && window.missionView.mission();
    const stops = mission && mission.stops ? mission.stops : [];
    const landmarks = mission && mission.landmarks ? mission.landmarks : {};
    if (checked('stops')) {
      stops.forEach((stop) => {
        const [px, py] = project(stop.x, stop.y);
        marker(context, px, py, STOP_COLOURS[stop.status] || '#8a94a3', String(stop.id), true);
      });
    }
    if (checked('landmarks')) {
      Object.entries(landmarks).forEach(([name, item]) => {
        const [px, py] = project(item.x, item.y);
        marker(context, px, py, '#a371f7', name, false);
      });
    }
    if (data.pose) {
      const [px, py] = project(data.pose.x, data.pose.y);
      context.save();
      context.translate(px, py);
      context.rotate(-data.pose.yaw);
      context.beginPath();
      context.moveTo(12, 0); context.lineTo(-8, 8); context.lineTo(-4, 0); context.lineTo(-8, -8);
      context.closePath();
      context.fillStyle = '#1f6feb';
      context.fill();
      context.strokeStyle = '#fff';
      context.lineWidth = 1.5;
      context.stroke();
      context.restore();
    }
    const bar = [0.5, 1, 2, 5, 10, 20].find((m) => m * metre >= 50) || 20;
    context.fillStyle = '#1f6feb';
    context.fillRect(10, height - 14, bar * metre, 4);
    context.fillStyle = '#111';
    context.font = '12px sans-serif';
    context.fillText(bar + ' m', 10, height - 20);
    $('mv-info').textContent = (data.pose ? 'Robot at ' + data.pose.x.toFixed(1) + ', ' + data.pose.y.toFixed(1) + '. ' : '')
      + stops.length + ' stop(s), ' + Object.keys(landmarks).length + ' landmark(s), '
      + (data.target && (data.plan || []).length ? 'path to the current goal shown.' : 'no active goal.');
    view.scale = scale;
  }

  const zoomBy = (factor) => { view.zoom = Math.min(8, Math.max(1, view.zoom * factor)); draw(); };
  $('mv-in').addEventListener('click', () => zoomBy(1.5));
  $('mv-out').addEventListener('click', () => zoomBy(1 / 1.5));
  $('mv-reset').addEventListener('click', () => { view.zoom = 1; view.pan = { x: 0, y: 0 }; draw(); });
  // Keyboard: arrows pan, + and - zoom, 0 resets (so the map is usable without a pointer).
  canvas.addEventListener('keydown', (event) => {
    const step = 40 / (view.scale || 1);
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[event.key]) { view.pan.x += moves[event.key][0]; view.pan.y += moves[event.key][1]; }
    else if (event.key === '+' || event.key === '=') zoomBy(1.5);
    else if (event.key === '-') zoomBy(1 / 1.5);
    else if (event.key === '0') { view.zoom = 1; view.pan = { x: 0, y: 0 }; }
    else return;
    event.preventDefault(); draw();
  });
  ['path', 'stops', 'landmarks', 'costmap'].forEach((name) => $('mv-' + name).addEventListener('change', poll));
  canvas.addEventListener('wheel', (event) => { event.preventDefault(); zoomBy(event.deltaY < 0 ? 1.2 : 1 / 1.2); },
    { passive: false });
  canvas.addEventListener('pointerdown', (event) => {
    view.drag = { x: event.clientX, y: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!view.drag || !view.scale) return;
    view.pan.x -= (event.clientX - view.drag.x) / view.scale;
    view.pan.y -= (event.clientY - view.drag.y) / view.scale;
    view.drag = { x: event.clientX, y: event.clientY };
    draw();
  });
  const release = () => { view.drag = null; };
  canvas.addEventListener('pointerup', release);
  canvas.addEventListener('pointercancel', release);
  mapImage.addEventListener('load', draw);
  costImage.addEventListener('load', draw);
  window.addEventListener('resize', draw);
  setInterval(poll, 1000);
  poll();
})();
