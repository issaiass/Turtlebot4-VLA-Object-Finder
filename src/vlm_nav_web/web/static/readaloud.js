// Read aloud: an off/on switch for hearing the important moments of a mission as its events arrive. Off on every page
// load. The sentences are made here, in the selected language; free text from the robot or the model is said as it
// comes. Speech is only output: nothing here sends a command.
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const button = $('speak');
  if (!button) return;
  const audio = $('speech-audio');
  const TRIES = 3;  // a sentence whose speech request fails is asked for again before read aloud gives up
  const RETRY_MS = 700;
  const SILENCE = 'data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQIAAAAAAA==';

  const WORDS = {
    en: {
      on: 'Read aloud is on.',
      planGoal: 'The goal is ready. Waiting for your approval.',
      planRoute: 'The route is ready. Waiting for your approval.',
      approved: 'Plan approved.',
      resumed: 'Mission resumed.',
      paused: 'Mission paused.',
      reporting: 'All done. Preparing the report.',
      done: 'Mission finished. The report is ready.',
      cancelled: 'Mission ended.',
      failed: 'The mission failed.',
      arrivedStop: (n) => 'Arrived at stop ' + n + '.',
      missedStop: (n) => 'I could not reach stop ' + n + '.',
      arrived: 'Arrived.',
      found: (what) => 'I found: ' + what + '.',
      nothing: (n) => 'Stop ' + n + ' checked. Nothing found.',
      approval: (what) => 'I need your approval. ' + what,
      ask: (what) => 'I need your help. ' + what,
      error: (what) => 'Something went wrong. ' + what,
      proposed: (what) => 'Change proposed. ' + what,
      changing: (what) => 'Making your change. ' + what,
      sent: 'The report was sent.',
      notSent: 'The report could not be sent.',
    },
    es: {
      on: 'La lectura en voz alta está activada.',
      planGoal: 'El objetivo está listo. Espero tu aprobación.',
      planRoute: 'La ruta está lista. Espero tu aprobación.',
      approved: 'Plan aprobado.',
      resumed: 'Misión reanudada.',
      paused: 'Misión en pausa.',
      reporting: 'Terminado. Preparando el informe.',
      done: 'Misión terminada. El informe está listo.',
      cancelled: 'Misión cerrada.',
      failed: 'La misión falló.',
      arrivedStop: (n) => 'Llegué a la parada ' + n + '.',
      missedStop: (n) => 'No pude llegar a la parada ' + n + '.',
      arrived: 'Llegué.',
      found: (what) => 'Encontré: ' + what + '.',
      nothing: (n) => 'Parada ' + n + ' revisada. No encontré nada.',
      approval: (what) => 'Necesito tu aprobación. ' + what,
      ask: (what) => 'Necesito tu ayuda. ' + what,
      error: (what) => 'Algo salió mal. ' + what,
      proposed: (what) => 'Cambio propuesto. ' + what,
      changing: (what) => 'Haciendo tu cambio. ' + what,
      sent: 'El informe fue enviado.',
      notSent: 'No se pudo enviar el informe.',
    },
  };

  // The sentence for one mission event, or null for the events that are not worth saying.
  function sentence(event, w) {
    const p = event.payload || {};
    const text = p.text || '';
    switch (event.type) {
      case 'handoff.request': return p.kind === 'approve_goal' ? w.planGoal : w.planRoute;
      case 'mission.state':
        if (p.to === 'running') return p.from === 'paused' ? w.resumed : w.approved;
        return { paused: w.paused, reporting: w.reporting, done: w.done, cancelled: w.cancelled, failed: w.failed }[p.to] || null;
      case 'correction.proposed': return w.proposed(p.effect);
      case 'correction.executing': return w.changing(p.effect);
      case 'tool.result': {
        if (p.tool === 'navigate_to') return p.ok ? w.arrivedStop(p.stop_id) : w.missedStop(p.stop_id);
        if (p.tool === 'send') return p.ok ? w.sent : w.notSent;
        if (p.tool !== 'classify') return null;
        const labels = (p.findings || []).map((f) => f.label).filter(Boolean);
        return labels.length ? w.found(labels.join(', ')) : w.nothing(p.stop_id);
      }
      case 'agent.decision': {
        if (p.kind === 'approval') return w.approval(text.replace(/^Waiting for your approval:\s*/, ''));
        if (p.kind === 'ask') return w.ask(text.replace(/^Asking you:\s*/, ''));
        if (p.kind === 'error' || p.kind === 'lease_lost') return w.error(text.replace(/^Agent stopped with an error:\s*/, ''));
        const stored = p.kind === 'act' && /^remember: (.+?) stored/.exec(text);
        if (stored) return w.found(stored[1]);
        if (p.kind === 'act' && /^goto_zone: arrived/.test(text)) return w.arrived;
        return null;
      }
      default: return null;
    }
  }

  let on = false;
  let waiting = [];
  let speaking = false;
  let turn = 0;  // switching off retires whatever is being fetched or played
  let finish = () => {};
  const words = () => WORDS[$('language').value] || WORDS.en;

  function show() {
    button.textContent = on ? '\u{1F50A} Read aloud: On' : '\u{1F507} Read aloud: Off';
    button.setAttribute('aria-pressed', String(on));
  }

  function off() {
    on = false;
    turn += 1;
    waiting = [];
    audio.pause();
    finish();
    show();
  }

  function complain(message) {
    const node = document.createElement('div');
    node.className = 'toast bad';
    node.textContent = message;
    $('toasts').appendChild(node);
    setTimeout(() => node.remove(), 5000);
  }

  async function say(text, mine) {
    const response = await fetch('/api/voice/speak', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: text.slice(0, 1000), language: $('language').value === 'es' ? 'es' : 'en' }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error((data.error && data.error.message) || 'Speech output failed.');
    }
    const url = URL.createObjectURL(await response.blob());
    try {
      if (mine !== turn) return;
      audio.src = url;
      const ended = new Promise((resolve) => {
        finish = resolve;
        audio.onended = resolve;
        audio.onerror = resolve;
      });
      await audio.play();
      // Paused from outside (a call, a headset button): no "ended" will come, and the queue must not wait for it.
      audio.onpause = () => { if (audio.paused) finish(); };
      await ended;
    } finally {
      audio.onpause = null;
      URL.revokeObjectURL(url);
    }
  }

  async function sayWithRetries(text, mine) {
    for (let attempt = 1; mine === turn; attempt += 1) {
      try {
        await say(text, mine);
        return;
      } catch (error) {
        if (attempt >= TRIES) throw error;
        await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
      }
    }
  }

  async function drain() {
    if (speaking) return;
    speaking = true;
    try {
      while (on && waiting.length) {
        const mine = turn;
        try {
          await sayWithRetries(waiting.shift(), mine);
        } catch (error) {
          if (mine !== turn) continue;
          complain('Read aloud is off: ' + (error.message || 'speech output failed.'));
          off();
        }
      }
    } finally {
      speaking = false;
    }
  }

  function add(text) {  // first in, first out, with no limit: every sentence is said, even if the voice falls behind
    waiting.push(text);
    drain();
  }

  button.addEventListener('click', () => {
    if (on) { off(); return; }
    on = true;
    turn += 1;
    show();
    audio.src = SILENCE;  // played inside the tap, so a phone browser lets this element speak later
    audio.play().catch(() => {});
    add(words().on);
  });

  document.addEventListener('missionevent', (event) => {
    if (!on) return;
    const text = sentence(event.detail, words());
    if (text) add(text);
  });
  document.addEventListener('tabchange', (event) => { if (event.detail === 'none' && on) off(); });  // signed out
})();
