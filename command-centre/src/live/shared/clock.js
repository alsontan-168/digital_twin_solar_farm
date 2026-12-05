// Simulation clock. The platform's "now" is always the replay clock (GET /health → playback),
// never the browser clock. Between syncs the page extrapolates with `speed`.
import { api, CFG } from './api.js';
import { bus } from './bus.js';

const TZ_MS = 8 * 3600 * 1000; // Asia/Kuala_Lumpur, no DST

const st = { baseSim: null, baseReal: 0, speed: 1, paused: true, branch: null, ok: false, lastError: null };

function parseState(d) {
  if (!d) return null;
  let ms = null;
  if (typeof d.time_ms === 'number') ms = d.time_ms;
  else if (d.sim_now) ms = Date.parse(d.sim_now);
  else if (d.now) ms = Date.parse(d.now);
  else if (d.time) ms = Date.parse(d.time); // platform /health playback and /admin/clock
  if (ms == null || Number.isNaN(ms)) return null;
  const paused = d.paused != null ? !!d.paused : (d.running != null ? !d.running : false);
  return { ms, speed: Number(d.speed) || 1, paused, branch: d.branch || null };
}

export const clock = {
  get ready() { return st.ok; },
  get speed() { return st.speed; },
  get paused() { return st.paused; },
  get branch() { return st.branch; },
  get error() { return st.lastError; },
  nowMs() {
    if (st.baseSim == null) return null;
    if (st.paused) return st.baseSim;
    return st.baseSim + (performance.now() - st.baseReal) * st.speed;
  },
  apply(d) {
    const p = parseState(d); if (!p) return;
    const changed = p.paused !== st.paused || p.speed !== st.speed || p.branch !== st.branch;
    st.baseSim = p.ms; st.baseReal = performance.now(); st.speed = p.speed; st.paused = p.paused; st.branch = p.branch; st.ok = true; st.lastError = null;
    if (changed) bus.emit('clock:mode', { speed: st.speed, paused: st.paused, branch: st.branch });
  },
  // a tick event carries the time of the newest data point; never let the clock run behind it
  nudge(iso) {
    const ms = Date.parse(iso); if (Number.isNaN(ms) || st.baseSim == null) return;
    const now = clock.nowMs(); if (ms > now) { st.baseSim = ms; st.baseReal = performance.now(); }
  },
  async sync() {
    try { clock.apply(await api.simState()); } catch (e) { st.lastError = e; bus.emit('clock:error', e); }
  },
  async control(body) { // operator / HUD controls
    // show the new state at once: while the clock runs fast the platform answers only after it has caught up (seconds)
    if (body.action || body.speed) {
      const now = clock.nowMs();
      if (now != null) { st.baseSim = now; st.baseReal = performance.now(); }
      if (body.action) st.paused = body.action === 'pause';
      if (body.speed) st.speed = Number(body.speed);
      bus.emit('clock:mode', { speed: st.speed, paused: st.paused, branch: st.branch });
    }
    try { clock.apply(await api.simClock(body)); } catch (e) { bus.emit('toast', { text: `Clock: ${e.message}`, tone: 'warn' }); }
    await clock.sync();
  },
  start() {
    clock.sync();
    setInterval(clock.sync, CFG.clockSyncMs);
  },
};

// ---------- time formatting (always plant local time, +08:00) ----------
const p2 = (n) => String(n).padStart(2, '0');
export function localParts(ms) {
  const d = new Date(ms + TZ_MS);
  return { y: d.getUTCFullYear(), mo: d.getUTCMonth() + 1, d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds(), dow: d.getUTCDay() };
}
export function isoLocal(ms) {
  const t = localParts(ms);
  return `${t.y}-${p2(t.mo)}-${p2(t.d)}T${p2(t.h)}:${p2(t.mi)}:${p2(t.s)}+08:00`;
}
export const dayStartMs = (ms) => { const t = localParts(ms); return Date.UTC(t.y, t.mo - 1, t.d) - TZ_MS; };
export const hhmm = (ms) => { const t = localParts(ms); return `${p2(t.h)}:${p2(t.mi)}`; };
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const dayLabel = (ms) => { const t = localParts(ms); return `${DOW[t.dow]} ${t.d} ${MON[t.mo - 1]}`; };
export const dateKey = (ms) => { const t = localParts(ms); return `${t.y}-${p2(t.mo)}-${p2(t.d)}`; };
export const tsHHMM = (iso) => (iso ? hhmm(Date.parse(iso)) : '');
export const floor5 = (ms) => Math.floor(ms / 300000) * 300000;
