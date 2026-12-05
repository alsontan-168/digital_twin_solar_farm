import './main.js';
import { bus } from '../shared/bus.js';
import { store } from '../shared/store.js';

// Dashboard card → full-screen Command Centre (dashboard.html in an iframe).
// The platform clock keeps running; only the 3D farm stops drawing while the dashboard is up.
const card = document.getElementById('dashCard'), view = document.getElementById('dashView');
let frame = null;
function open() {
  if (!frame) {
    frame = document.createElement('iframe'); frame.src = 'dashboard.html'; frame.title = 'Command centre dashboard';
    frame.addEventListener('load', () => { const l = document.getElementById('dashLoad'); if (l) l.remove(); });
    view.appendChild(frame);
  } else if (frame.contentWindow) frame.contentWindow.postMessage({ type: 'vsf:dashboard-open' }, location.origin);
  view.classList.add('open'); view.setAttribute('aria-hidden', 'false');
  window.__vsfPaused = true;
  setTimeout(() => { try { frame.focus(); } catch (e) { /* ignore */ } }, 60);
}
function close() {
  view.classList.remove('open'); view.setAttribute('aria-hidden', 'true');
  window.__vsfPaused = false; card.focus();
}
card.addEventListener('click', open);
addEventListener('message', (e) => { if (e.origin === location.origin && e.data && e.data.type === 'vsf:dashboard-close') close(); });
if (location.hash === '#dashboard') open();

function sub() {
  const inc = (store.incidents || []).filter((i) => !['resolved', 'closed'].includes(i.status)).length;
  const al = (store.alarms || []).length;
  const parts = [];
  if (inc) parts.push(`${inc} open incident${inc > 1 ? 's' : ''}`);
  if (al) parts.push(`${al} alarm${al > 1 ? 's' : ''}`);
  document.getElementById('dashSub').textContent = parts.length ? parts.join(' · ') : 'Command centre · all normal';
  if (parts.length) card.dataset.issues = '1'; else delete card.dataset.issues;
}
bus.on('store:incidents', sub); bus.on('store:alarms', sub);
