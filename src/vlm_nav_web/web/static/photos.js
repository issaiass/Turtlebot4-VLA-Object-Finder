// Photos and past missions: read only. Text from the server is always set with textContent.
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const MARKS = { confirmed: 'CONFIRMED', unverified: 'unverified', rejected: 'REJECTED' };

  async function get(path, params) {
    const query = new URLSearchParams();
    Object.entries(params || {}).forEach(([key, value]) => { if (value) query.set(key, value); });
    const response = await fetch(path + (query.toString() ? '?' + query : ''), { credentials: 'same-origin' });
    if (response.status === 401 || response.status === 403) {
      $('photo-locked').hidden = false; $('photo-app').hidden = true;
      throw new Error('log in first');
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error((data.error && data.error.message) || 'request failed');
    return data;
  }

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function line(parent, text) { if (text) parent.appendChild(el('p', text, 'line')); }
  function when(stamp) { return stamp ? stamp.replace('T', ' ').slice(0, 16) + ' UTC' : ''; }

  function photoCard(card) {
    const item = el('li');
    if (card.photo_url) {
      const image = el('img');
      image.src = card.photo_url; image.loading = 'lazy';
      image.alt = (card.labels || []).join(', ') || 'robot photo';
      const full = el('a', null, 'photolink');  // the photo opens full size in a new tab
      full.href = card.photo_url; full.target = '_blank'; full.rel = 'noopener';
      full.setAttribute('aria-label', 'Open the photo full size');
      full.appendChild(image);
      item.appendChild(full);
    }
    const body = el('div');
    const mark = el('span', MARKS[card.verdict] || card.verdict, 'badge ' + card.verdict);
    body.appendChild(mark);
    if (card.reason_code) line(body, 'Reason: ' + card.reason_code);
    if (card.identity_named === false) {
      body.appendChild(el('span', 'identity not named', 'badge unverified'));
      line(body, 'The check described the object by colour and shape only; it did not say what it is.');
    }
    line(body, 'Labels: ' + ((card.labels || []).join(', ') || '-'));
    line(body, card.caption && 'Caption: ' + card.caption);
    line(body, card.taken_at && 'Taken: ' + when(card.taken_at));
    if (card.pose) line(body, 'Place: x ' + card.pose[0].toFixed(2) + ', y ' + card.pose[1].toFixed(2));
    line(body, card.mission_id ? 'Mission ' + card.mission_id + ': ' + (card.mission_text || '')
      : 'No mission record: not verified');
    // Evidence: the hash recorded by a mission when the photo was taken, and whether the file still has it. A photo
    // with no mission record has no recorded hash; the one shown is computed now and proves nothing.
    if (card.sha256 && card.mission_id) {
      body.appendChild(el('p', 'SHA-256: ' + card.sha256, 'line hash'));
      line(body, card.file_changed ? '' : 'The file matches this hash.');
    } else if (card.sha256) {
      body.appendChild(el('p', 'SHA-256 now: ' + card.sha256, 'line hash'));
      line(body, 'No record holds a hash for this photo, so it cannot be checked.');
    } else {
      line(body, 'No SHA-256 was stored: the file is not verified.');
    }
    if (card.file_changed && card.sha256 && card.mission_id) {
      line(body, 'Warning: the photo file differs from the stored SHA-256.');
    }
    if (card.mission_id) {
      const open = el('button', 'Open mission'); open.type = 'button';
      open.dataset.tip = 'Open the mission that took this photo.';
      open.addEventListener('click', () => openMission(card.mission_id));
      body.appendChild(open);
    }
    if (card.report_url) {
      const report = el('a', 'Report (PDF)', 'linkbutton'); report.href = card.report_url; report.target = '_blank';
      report.rel = 'noopener';
      body.appendChild(report);
    }
    item.appendChild(body);
    return item;
  }

  function fill(list, note, cards, message, found) {
    list.replaceChildren(...cards);
    note.textContent = message || (found > cards.length ? 'Showing ' + cards.length + ' of ' + found + '.' : '');
    if (!cards.length && !message) note.textContent = 'Nothing found.';
  }

  async function searchPhotos(event) {
    event.preventDefault();
    const label = $('photo-label').value.trim(), q = $('photo-q').value.trim();
    if (!label && !q) { $('photo-note').textContent = 'Type words or a label.'; return; }
    try {
      const data = await get('/api/photos/search', { q, label, k: 20 });
      const searched = typeof data.searched === 'number' ? ' of ' + data.searched + ' photos searched' : '';
      fill($('photo-results'), $('photo-note'), data.results.map(photoCard),
        data.message || (data.found ? data.found + ' found' + searched + '.' : ''), data.found);
    } catch (error) { $('photo-note').textContent = error.message; }
  }

  function missionCard(summary) {
    const item = el('li');
    const body = el('div');
    body.appendChild(el('strong', summary.text || '(no text)'));
    line(body, summary.id + ' · ' + summary.status + ' · ' + when(summary.created_at));
    line(body, summary.stops + ' stops, ' + summary.photos + ' photos: ' + summary.confirmed + ' confirmed, '
      + summary.unverified + ' unverified, ' + summary.rejected + ' rejected');
    line(body, summary.labels.length ? 'Labels: ' + summary.labels.join(', ') : '');
    const open = el('button', 'Open'); open.type = 'button';
    open.dataset.tip = 'Open this mission with its stops and photos.';
    open.addEventListener('click', () => openMission(summary.id));
    body.appendChild(open);
    item.appendChild(body);
    return item;
  }

  async function listMissions(event) {
    event.preventDefault();
    try {
      const data = await get('/api/photos/missions', {
        mission: $('m-text').value.trim(), since: $('m-since').value, until: $('m-until').value,
        label: $('m-label').value.trim(), verdict: $('m-verdict').value, k: 20 });
      const notes = [];
      if (data.without_record) notes.push(data.without_record + ' older missions have no record and are not searched.');
      fill($('mission-results'), $('mission-note'), data.missions.map(missionCard),
        data.message || notes.join(' '), data.found);
      if (data.message && notes.length) $('mission-note').textContent = data.message + ' ' + notes.join(' ');
    } catch (error) { $('mission-note').textContent = error.message; }
  }

  async function openMission(id) {
    const body = $('detail-body');
    try {
      const data = await get('/api/photos/missions/' + encodeURIComponent(id));
      const summary = data.mission;
      const nodes = [el('p', summary.text, 'line'),
        el('p', summary.id + ' · ' + summary.status + ' · ' + when(summary.created_at), 'muted')];
      if (summary.report_url) {
        const report = el('a', 'Report (PDF)', 'linkbutton'); report.href = summary.report_url;
        report.target = '_blank'; report.rel = 'noopener'; nodes.push(report);
      }
      data.stops.forEach((stop) => {
        nodes.push(el('h3', 'Stop ' + stop.number + ': ' + (stop.reason || '') + ' (' + (stop.outcome || '-') + ')'));
        const list = el('ul', null, 'cards'); list.replaceChildren(...stop.photos.map(photoCard)); nodes.push(list);
      });
      if (data.other_photos.length) {
        nodes.push(el('h3', 'Photos not tied to a stop'));
        const list = el('ul', null, 'cards'); list.replaceChildren(...data.other_photos.map(photoCard));
        nodes.push(list);
      }
      if (data.rejected_without_photo.length) {
        nodes.push(el('p', 'Rejected without a photo: ' + data.rejected_without_photo.join(', '), 'line'));
      }
      body.replaceChildren(...nodes);
      $('detail').hidden = false;
      $('detail').scrollIntoView({ behavior: 'smooth' });
    } catch (error) { body.textContent = error.message; $('detail').hidden = false; }
  }

  $('photo-form').addEventListener('submit', searchPhotos);
  $('mission-form').addEventListener('submit', listMissions);
})();
