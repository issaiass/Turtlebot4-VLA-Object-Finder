// Explanations of the buttons, from their data-tip attribute. Shown on rollover, on keyboard focus, and on a long press
// where there is no rollover (a phone). A long press only explains: it does not press the button. Controls that must
// act at once, or that are held on purpose (STOP, Cancel, the drive pad, the microphone), are never delayed or eaten.
(() => {
  'use strict';
  const HOVER_MS = 350;
  const PRESS_MS = 500;
  const ACT_AT_ONCE = '#stop, #action-stop, #nav-cancel, #mic, .pad';
  const tip = document.createElement('div');
  tip.id = 'tooltip';
  tip.className = 'tooltip';
  tip.setAttribute('role', 'tooltip');
  tip.hidden = true;
  document.body.append(tip);
  let owner = null;
  let timer = null;
  let explained = null;  // the button a long press just explained; its click is swallowed

  function hide() {
    clearTimeout(timer);
    if (owner) owner.removeAttribute('aria-describedby');
    owner = null;
    tip.hidden = true;
  }

  function show(target) {
    hide();
    if (!target.isConnected || !target.getClientRects().length) return;
    owner = target;
    owner.setAttribute('aria-describedby', 'tooltip');
    (document.fullscreenElement || document.body).append(tip);  // a full-screen map hides everything outside it
    tip.textContent = target.dataset.tip;
    tip.hidden = false;
    place();
  }

  function place() {
    if (!owner || tip.hidden) return;
    const at = owner.getBoundingClientRect();
    const box = tip.getBoundingClientRect();
    const left = Math.min(Math.max(at.left + (at.width - box.width) / 2, 8), window.innerWidth - box.width - 8);
    const above = at.top - box.height - 6;
    tip.style.left = left + 'px';
    tip.style.top = (above >= 8 ? above : at.bottom + 6) + 'px';
  }

  const find = (event) => event.target.closest && event.target.closest('[data-tip]');

  document.addEventListener('pointerover', (event) => {
    const target = find(event);
    if (!target || event.pointerType === 'touch' || target === owner) return;
    clearTimeout(timer);
    timer = setTimeout(() => show(target), HOVER_MS);
  });
  document.addEventListener('pointerout', (event) => {
    const target = find(event);
    if (!target || event.pointerType === 'touch' || target.contains(event.relatedTarget)) return;
    hide();
  });
  document.addEventListener('pointerdown', (event) => {
    hide();
    explained = null;
    const target = find(event);
    if (!target || event.pointerType !== 'touch' || target.matches(ACT_AT_ONCE)) return;
    timer = setTimeout(() => { show(target); explained = target; }, PRESS_MS);
  }, true);
  ['pointerup', 'pointercancel'].forEach((name) => document.addEventListener(name, (event) => {
    if (event.pointerType === 'touch' && !explained) clearTimeout(timer);
  }, true));
  document.addEventListener('click', (event) => {
    const target = find(event);
    if (target && target === explained) {
      explained = null;
      event.preventDefault();
      event.stopImmediatePropagation();
    } else if (target && target.classList.contains('info')) {
      show(target);
    }
  }, true);
  document.addEventListener('focusin', (event) => {
    const target = find(event);
    if (target && target.matches(':focus-visible')) show(target);
  });
  document.addEventListener('focusout', hide);
  document.addEventListener('keydown', hide, true);  // never stops the event: Escape is STOP on this page
  document.addEventListener('scroll', place, true);  // it stays with its button
})();
