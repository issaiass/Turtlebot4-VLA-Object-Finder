// Telemetry, status chips and the map view. Mission control stays in app.js.
const POLL_MS = 500;
const canvas = document.querySelector('#map');
const mapImage = new Image();
const costmapImages = {global: new Image(), local: new Image()};
const costmapShown = {global: 0, local: 0};
const shown = layer => document.querySelector(`input[data-layer="${layer}"]`).checked;
let mapKey = '';
let view = 'follow';
let zoom = 1; // wheel zoom on top of the selected view
let pan = {x: 0, y: 0}; // drag offset in map cells
let shownScale = 1; // screen pixels per map cell, as last drawn
let latest = null;
const FOLLOW_METRES = 14; // width of the window around the robot
// The start of the progress line written by app.js, for each pipeline step.
const STEPS = [['Inspecting', 'seeing'], ['Validating', 'thinking'], ['Thinking', 'thinking'],
  ['Confirming', 'confirming'], ['Searching', 'searching'], ['Moving to search', 'searching'],
  ['Navigating', 'navigating'], ['Navigation complete', 'done']];

const text = (id, value) => { document.querySelector(id).textContent = value; };

function chip(id, label, level) {
  const element = document.querySelector(id);
  element.textContent = label;
  element.className = 'chip ' + level;
}

function drawPolyline(context, points, project, colour, width) {
  if (points.length < 2) return;
  context.beginPath();
  points.forEach(([x, y], index) => {
    const [px, py] = project(x, y);
    if (index) context.lineTo(px, py); else context.moveTo(px, py);
  });
  context.strokeStyle = colour;
  context.lineWidth = width;
  context.stroke();
}

function drawDots(context, points, project, colour, size) {
  context.fillStyle = colour;
  points.forEach(([x, y]) => {
    const [px, py] = project(x, y);
    context.fillRect(px - size / 2, py - size / 2, size, size);
  });
}

// A costmap image starts at its origin (bottom left corner) and may be turned against the map.
function drawCostmap(context, data, name, project, metre) {
  const costmap = data.costmaps[name];
  const image = costmapImages[name];
  if (!costmap || !shown(name) || !image.complete || !image.naturalWidth) return;
  const [px, py] = project(costmap.x, costmap.y);
  const width = costmap.width * costmap.resolution * metre;
  const height = costmap.height * costmap.resolution * metre;
  context.save();
  context.translate(px, py);
  context.rotate(-costmap.yaw);
  context.drawImage(image, 0, -height, width, height);
  context.restore();
}

// Ask for a costmap picture again only when its content changed, and never while one is still loading.
function loadCostmaps(data) {
  Object.entries(data.costmaps).forEach(([name, costmap]) => {
    const image = costmapImages[name];
    if (shown(name) && costmapShown[name] !== costmap.version && (image.complete || !image.src)) {
      costmapShown[name] = costmap.version;
      image.src = `/costmap/${name}.png?v=${costmap.version}`;
    }
  });
}

// A view offset kept within 0..room. A view larger than the map (negative room) is left as it is.
const inside = (offset, room) => (room < 0 ? offset : Math.min(Math.max(offset, 0), room));

// Colour by class score. The band is decided in Python (vlm_nav/detection_marks.py), where the thresholds are.
const BAND_COLOURS = {red: '#f85149', yellow: '#e3b341', green: '#3fb950', grey: '#9aa7b4'};
const valueText = (name, value) => (value === null || value === undefined ? `${name}: –` : `${name}: ${value.toFixed(2)}`);
const scoreText = score => valueText('score', score);
let pinned = null; // id of the detection chosen from the list; null follows the newest
let listed = '';

// Better first: a confirmed object, then the higher score, then the one seen more often.
const rank = item => [item.confirmed || item.status === 'confirmed' ? 1 : 0,
  item.score === null || item.score === undefined ? -1 : item.score, item.count || 0];
const better = (a, b) => {
  const [x, y] = [rank(a), rank(b)];
  const at = x.findIndex((value, index) => value !== y[index]);
  return at >= 0 && x[at] > y[at];
};

// One predicted object per label: the best of the places where it was marked.
function predicted(objects) {
  const best = new Map();
  objects.forEach(item => {
    if (!best.has(item.label) || better(item, best.get(item.label))) best.set(item.label, item);
  });
  return Array.from(best.values());
}

// A target sign at the predicted position, with name, count, best score and position centred below.
// A white ring marks an object that passed confirmation.
function drawObjects(context, objects, project) {
  context.save();
  context.font = '600 12px system-ui, sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'top';
  predicted(objects).forEach(item => {
    const [px, py] = project(item.x, item.y);
    const colour = BAND_COLOURS[item.band];
    context.beginPath();
    context.arc(px, py, 8, 0, 2 * Math.PI);
    context.fillStyle = colour;
    context.fill();
    context.strokeStyle = item.confirmed ? '#ffffff' : '#0d1117';
    context.lineWidth = item.confirmed ? 3 : 1.5;
    context.stroke();
    context.beginPath();
    [[-1, 0], [1, 0], [0, -1], [0, 1]].forEach(([x, y]) => {
      context.moveTo(px + 11 * x, py + 11 * y);
      context.lineTo(px + 18 * x, py + 18 * y);
    });
    context.strokeStyle = '#0d1117';
    context.lineWidth = 2.5;
    context.stroke();
    const lines = [`${item.label} x ${item.count}`, scoreText(item.score), valueText('similarity', item.similarity),
      `at ${item.x.toFixed(2)}, ${item.y.toFixed(2)}`];
    const colours = ['#e6edf3', colour, BAND_COLOURS[item.similarity_band || 'grey'], '#e6edf3'];
    const width = Math.max(...lines.map(line => context.measureText(line).width)) + 12;
    context.fillStyle = 'rgba(13, 17, 23, 0.9)';
    context.fillRect(px - width / 2, py + 21, width, 60);
    context.fillStyle = colour;
    context.fillRect(px - width / 2, py + 21, width, 2);
    lines.forEach((line, index) => {
      context.fillStyle = colours[index];
      context.fillText(line, px, py + 25 + 14 * index);
    });
  });
  context.restore();
}

// A new mission starts empty.
function clearMarks() {
  const image = document.querySelector('#mark-image');
  if (!image.dataset.id) return;
  delete image.dataset.id;
  image.removeAttribute('src');
  image.hidden = true;
  document.querySelector('#mark-empty').hidden = false;
  document.querySelector('#mark-box').setAttribute('visibility', 'hidden');
  document.querySelector('#mark-list').replaceChildren();
  text('#mark-text', '');
  pinned = null;
  listed = '';
}

// The analysed frame with its box. The boxes belong to this frame, not to the live video.
function showMarks(data) {
  const panel = document.querySelector('#marks');
  panel.hidden = !document.querySelector('#show-marks').checked;
  const marks = data.detections;
  if (panel.hidden) return;
  if (!marks.length) {
    clearMarks();
    return;
  }
  if (!marks.some(mark => mark.id === pinned)) pinned = null;
  // Without a choice from the list, show the best mark of the target searched for now (the newest label).
  const label = marks[marks.length - 1].label;
  const best = marks.filter(item => item.label === label).reduce((top, item) => (better(item, top) ? item : top));
  const mark = marks.find(item => item.id === pinned) || best;
  const image = document.querySelector('#mark-image');
  if (image.dataset.id !== String(mark.id)) {
    image.dataset.id = mark.id;
    image.src = `/detection/${mark.id}.jpg`;
    image.hidden = false;
    document.querySelector('#mark-empty').hidden = true;
    document.querySelector('#mark-overlay').setAttribute('viewBox', `0 0 ${mark.width} ${mark.height}`);
    const [x1, y1, x2, y2] = mark.box;
    const box = document.querySelector('#mark-box');
    Object.entries({x: x1, y: y1, width: x2 - x1, height: y2 - y1, visibility: 'visible'})
      .forEach(([name, value]) => box.setAttribute(name, value));
  }
  panel.style.setProperty('--mark', BAND_COLOURS[mark.band]);
  text('#mark-text', `${mark.label}: ${mark.status}, ${scoreText(mark.score)}, ${valueText('similarity', mark.similarity)}, ${mark.age} s ago. ${mark.reason}`);
  const key = `${marks[marks.length - 1].id}:${pinned}`;
  if (key === listed) return;
  listed = key;
  const list = document.querySelector('#mark-list');
  list.replaceChildren(...marks.slice().reverse().map(item => {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.style.setProperty('--mark', BAND_COLOURS[item.band]);
    button.setAttribute('aria-pressed', String(item.id === pinned));
    button.textContent = `#${item.id} ${item.label}: ${item.status}, ${scoreText(item.score)}, ${valueText('similarity', item.similarity)}`;
    button.addEventListener('click', () => {
      pinned = pinned === item.id ? null : item.id;
      listed = '';
      showMarks(latest);
    });
    row.append(button);
    return row;
  }));
}

function drawMap(data) {
  const info = data.map;
  if (!info || !mapImage.complete || !mapImage.naturalWidth) return;
  const ratio = window.devicePixelRatio || 1;
  const follow = view === 'follow' && data.pose;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width || !height) return;
  // Screen pixels per map cell: the whole map fits, or the follow window spans the shorter side.
  const base = follow ? Math.min(width, height) / (FOLLOW_METRES / info.resolution)
    : Math.min(width / info.width, height / info.height);
  const scale = base * zoom;
  const pixels = [Math.round(width * ratio), Math.round(height * ratio)];
  if (canvas.width !== pixels[0] || canvas.height !== pixels[1]) [canvas.width, canvas.height] = pixels;
  const context = canvas.getContext('2d');
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.imageSmoothingEnabled = false;
  context.clearRect(0, 0, width, height);
  // Map cell (column, row from the top) shown at the top left corner of the canvas.
  const cell = (x, y) => [(x - info.origin_x) / info.resolution, info.height - (y - info.origin_y) / info.resolution];
  let left = (info.width - width / scale) / 2;
  let top = (info.height - height / scale) / 2;
  if (follow) {
    const [column, row] = cell(data.pose.x, data.pose.y);
    left = column - width / scale / 2;
    top = row - height / scale / 2;
    // Near an edge, stop there instead of showing empty space beside the map.
    left = inside(left, info.width - width / scale);
    top = inside(top, info.height - height / scale);
  }
  left += pan.x;
  top += pan.y;
  shownScale = scale;
  if (shown('map')) context.drawImage(mapImage, -left * scale, -top * scale, info.width * scale, info.height * scale);
  const project = (x, y) => {
    const [column, row] = cell(x, y);
    return [(column - left) * scale, (row - top) * scale];
  };
  const metre = scale / info.resolution;
  const bar = [0.5, 1, 2, 5, 10, 20].find(length => length * metre >= 60) || 20; // scale bar length in metres
  context.fillStyle = '#1f6feb';
  context.fillRect(12, height - 16, bar * metre, 4);
  context.fillText(bar + ' m', 12, height - 22);
  ['global', 'local'].forEach(name => drawCostmap(context, data, name, project, metre));
  if (shown('trail')) drawPolyline(context, data.trail, project, '#8b7cf6', 2);
  if (shown('plan')) drawPolyline(context, data.plan, project, '#ff9f1c', 3);
  if (shown('particles')) drawDots(context, data.particles, project, '#2ea043', 3);
  if (shown('scan')) drawDots(context, data.scan, project, '#ff3b30', 3);
  if (shown('footprint') && data.footprint.length) {
    drawPolyline(context, data.footprint.concat([data.footprint[0]]), project, '#00b7c3', 2);
  }
  if (data.target) {
    const [px, py] = project(data.target.x, data.target.y);
    context.beginPath();
    context.arc(px, py, 7, 0, 2 * Math.PI);
    context.fillStyle = '#2ea043';
    context.fill();
    context.strokeStyle = '#fff';
    context.lineWidth = 2;
    context.stroke();
  }
  if (shown('marks')) drawObjects(context, data.objects, project);
  if (data.pose) {
    const [px, py] = project(data.pose.x, data.pose.y);
    context.save();
    context.translate(px, py);
    context.rotate(-data.pose.yaw);
    context.beginPath();
    context.moveTo(12, 0);
    context.lineTo(-8, 8);
    context.lineTo(-4, 0);
    context.lineTo(-8, -8);
    context.closePath();
    context.fillStyle = '#1f6feb';
    context.fill();
    context.strokeStyle = '#fff';
    context.lineWidth = 1.5;
    context.stroke();
    context.restore();
  }
}

// Length of the planned path from the plan point nearest the robot to the goal.
function remaining(points, pose) {
  let nearest = 0;
  points.forEach(([x, y], index) => {
    const best = points[nearest];
    if (Math.hypot(x - pose.x, y - pose.y) < Math.hypot(best[0] - pose.x, best[1] - pose.y)) nearest = index;
  });
  let total = 0;
  for (let i = nearest + 1; i < points.length; i++) {
    total += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
  }
  return total;
}

function render(data) {
  latest = data;
  setCheck('pose', Boolean(data.pose));
  const pose = data.pose;
  text('#k-pos', pose ? `${pose.x.toFixed(2)}, ${pose.y.toFixed(2)}` : '—');
  text('#k-yaw', pose ? `${(pose.yaw * 180 / Math.PI).toFixed(0)}°` : '—');
  const linear = data.speed.linear;
  const angular = data.speed.angular;
  text('#k-speed', `${Math.abs(linear).toFixed(2)} m/s`);
  text('#k-turn', `turn ${angular.toFixed(2)} rad/s`);
  const moving = Math.abs(linear) > 0.02 || Math.abs(angular) > 0.05;
  chip('#chip-motion', moving ? 'Motion: moving' : 'Motion: stopped', moving ? 'warn' : 'ok');
  // The last plan stays on the topic after arrival, so show a distance only while the robot moves.
  text('#k-goal', moving && pose && data.plan.length ? `${remaining(data.plan, pose).toFixed(1)} m` : '—');
  if (data.variance === null) {
    text('#k-var', '—');
    chip('#chip-loc', 'Localization: no pose', 'bad');
  } else {
    text('#k-var', data.variance.toFixed(3));
    const good = data.variance <= 0.25;
    chip('#chip-loc', good ? 'Localization: good' : 'Localization: uncertain', good ? 'ok' : 'warn');
  }
  const battery = data.battery;
  text('#k-batt', battery && battery.percent !== null ? `${battery.percent}%` : '—');
  text('#k-volt', battery ? `${battery.voltage.toFixed(1)} V` : 'not reported');
  if (data.map) {
    const key = JSON.stringify(data.map);
    if (key !== mapKey) {
      mapKey = key;
      mapImage.src = '/map.png?' + Date.now();
    }
    document.querySelector('#map-empty').hidden = true;
    text('#map-info', `Map ${(data.map.width * data.map.resolution).toFixed(0)} × ${(data.map.height * data.map.resolution).toFixed(0)} m at ${data.map.resolution.toFixed(2)} m per cell`);
  }
  loadCostmaps(data);
  showMarks(data);
  drawMap(data);
}

// Indicator lights. `status` is the /status reply, or null when the application does not answer.
function setCheck(name, ok) {
  const item = document.querySelector(`.checks li[data-check="${name}"]`);
  item.className = ok === undefined ? '' : ok ? 'ok' : 'bad';
  item.querySelector('b').textContent = ok === undefined ? 'unknown' : ok ? 'ready' : 'not ready';
}

document.addEventListener('readiness', event => {
  const status = event.detail;
  const checks = (status && status.checks) || {};
  ['camera', 'calibration', 'model', 'nav2', 'tf', 'odometry', 'start_position', 'clock'].forEach(name => setCheck(name, checks[name]));
  setCheck('service', Boolean(status && status.checks));
});

function mirrorStatus() {
  const progress = document.querySelector('#progress').textContent;
  const step = STEPS.find(([start]) => progress.startsWith(start));
  document.querySelectorAll('.steps li').forEach(item => {
    item.classList.toggle('active', Boolean(step) && item.dataset.step === step[1]);
  });
  const readiness = document.querySelector('#readiness').textContent;
  const ready = readiness.endsWith('navigation ready.');
  chip('#chip-system', ready ? 'System: ready' : 'System: not ready', ready ? 'ok' : 'bad');
  const busy = document.querySelector('#send').disabled;
  chip('#chip-mission', busy ? 'Mission: running' : 'Mission: idle', busy ? 'warn' : '');
}

document.querySelectorAll('.views button[data-view]').forEach(button => {
  button.addEventListener('click', () => {
    view = button.dataset.view;
    zoom = 1;
    pan = {x: 0, y: 0};
    document.querySelectorAll('.views button[data-view]').forEach(other => {
      other.setAttribute('aria-pressed', String(other === button));
    });
    if (latest) drawMap(latest);
  });
});
[mapImage, costmapImages.global, costmapImages.local].forEach(image => {
  image.addEventListener('load', () => { if (latest) drawMap(latest); });
});
document.querySelector('#show-marks').addEventListener('change', () => { if (latest) showMarks(latest); });
document.querySelectorAll('input[data-layer]').forEach(box => {
  box.addEventListener('change', () => { if (latest) render(latest); });
});

const redraw = () => { if (latest) drawMap(latest); };
let dragFrom = null;

// The canvas follows the size of its box: window resize, rotation, full screen.
new ResizeObserver(redraw).observe(canvas.parentElement);

canvas.addEventListener('wheel', event => {
  event.preventDefault();
  zoom = Math.min(12, Math.max(0.3, zoom * Math.exp(-event.deltaY * 0.0015)));
  redraw();
}, {passive: false});

canvas.addEventListener('pointerdown', event => {
  dragFrom = {x: event.clientX, y: event.clientY};
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener('pointermove', event => {
  if (!dragFrom) return;
  pan = {x: pan.x - (event.clientX - dragFrom.x) / shownScale, y: pan.y - (event.clientY - dragFrom.y) / shownScale};
  dragFrom = {x: event.clientX, y: event.clientY};
  redraw();
});
['pointerup', 'pointercancel'].forEach(type => canvas.addEventListener(type, () => { dragFrom = null; }));

const fullscreen = document.querySelector('#fullscreen');
fullscreen.addEventListener('click', () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else canvas.closest('.map').requestFullscreen();
});
document.addEventListener('fullscreenchange', () => {
  const on = Boolean(document.fullscreenElement);
  fullscreen.textContent = on ? 'Exit full screen' : 'Full screen';
  fullscreen.setAttribute('aria-pressed', String(on));
});

async function poll() {
  try {
    const reply = await fetch('/telemetry');
    if (!reply.ok) throw new Error(reply.statusText);
    render(await reply.json());
    mirrorStatus();
  } catch {
    chip('#chip-system', 'System: unreachable', 'bad');
  }
  setTimeout(poll, POLL_MS);
}
poll();
status();
