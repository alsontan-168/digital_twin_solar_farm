// SSE client for GET /events?plant_id=&since=<seq>.
// Accepts either named SSE events (`event: incident.step`) or unnamed ones whose JSON carries `type`.
// Every event is re-emitted on the bus as `ev:<type>` and `ev` with the normalised payload
// {seq, type, time, incident_id, data}. telemetry.tick and data.tick are also emitted as `tick`.
import { CFG } from './api.js';
import { bus } from './bus.js';

import { EVENT_TYPES } from './eventTypes.js';
export { EVENT_TYPES };
// platform event → extra frontend event(s) emitted with the same payload
const ALIASES = {
  'vendor_ticket.created': ['ticket.updated'], 'vendor_ticket.reply': ['ticket.updated'], 'vendor_ticket.closed': ['ticket.updated'],
  'vendor_ticket.visit': ['ticket.updated', 'field.visit'],
  'isolation.requested': ['isolation.updated'], 'isolation.decided': ['isolation.updated'], 'isolation.expired': ['isolation.updated'],
  'optimizer.daily_review': ['schedule.daily_review'],
};

let es = null, lastSeq = null, retry = 1000, seen = new Set();
export const sseState = { connected: false };

function handle(raw, namedType) {
  let msg;
  try { msg = JSON.parse(raw.data); } catch (e) { return; }
  if (!msg || typeof msg !== 'object') return;
  const type = msg.type || namedType || raw.type;
  if (!type || type === 'message') return;
  const seq = msg.seq != null ? Number(msg.seq) : (raw.lastEventId ? Number(raw.lastEventId) : null);
  if (seq != null && !Number.isNaN(seq)) {
    if (seen.has(seq)) return;
    seen.add(seq); if (seen.size > 2000) seen = new Set([...seen].slice(-1000));
    lastSeq = lastSeq == null ? seq : Math.max(lastSeq, seq);
  }
  const ev = { seq, type, time: msg.time || null, incident_id: msg.incident_id || null, data: msg.data || {} };
  // the platform also logs the operator's own reads (this page's GET /incidents/{id}) as human
  // incident.step action/observation; they are not agent work, so they are not shown
  if (type === 'incident.step' && ev.data.agent === 'human' && (ev.data.kind === 'observation' || ev.data.kind === 'action')) return;
  if (type === 'sim.reset') { seen.clear(); lastSeq = null; }
  bus.emit('ev', ev);
  bus.emit('ev:' + type, ev);
  for (const alias of ALIASES[type] || []) bus.emit('ev:' + alias, { ...ev, type: alias, source_type: type });
  if (type === 'telemetry.tick' || type === 'data.tick') bus.emit('tick', ev);
}

// One stream per browser origin: Chrome allows 6 connections per host, and Helio alone shows three live pages
// (the farm, the dashboard and the farm inside it). A shared worker holds the one EventSource and fans it out;
// without shared workers each page opens its own.
export function connectEvents() {
  if (window.SharedWorker) {
    try { viaWorker(); return; } catch (e) { /* fall back below */ }
  }
  connectDirect();
}
function viaWorker() {
  const w = new SharedWorker(CFG.eventsWorker, { name: 'vsf-events' });
  let up = false;
  w.port.onmessage = (m) => {
    const d = m.data || {};
    if (d.kind === 'state') { up = true; sseState.connected = !!d.connected; bus.emit('sse:state', { connected: !!d.connected }); }
    else if (d.kind === 'ev') handle({ data: d.data, lastEventId: d.id, type: d.name || 'message' }, d.name || null);
  };
  w.onerror = () => { if (!up) connectDirect(); };
  w.port.start();
  w.port.postMessage({ kind: 'hello', url: `${CFG.apiBase}${CFG.eventsPath}?${new URLSearchParams({ plant_id: CFG.plantId })}` });
}
function connectDirect() {
  if (!window.EventSource) { bus.emit('sse:state', { connected: false, unsupported: true }); return; }
  const params = new URLSearchParams({ plant_id: CFG.plantId });
  if (lastSeq != null) params.set('since', String(lastSeq));
  const url = `${CFG.apiBase}${CFG.eventsPath}?${params}`;
  try { es = new EventSource(url); } catch (e) { scheduleReconnect(); return; }
  es.onopen = () => { retry = 1000; sseState.connected = true; bus.emit('sse:state', { connected: true }); };
  es.onmessage = (e) => handle(e, null);
  for (const t of EVENT_TYPES) es.addEventListener(t, (e) => handle(e, t));
  es.onerror = () => {
    sseState.connected = false; bus.emit('sse:state', { connected: false });
    if (es && es.readyState === EventSource.CLOSED) scheduleReconnect();
    // when the browser retries on its own it re-sends Last-Event-ID; we still reconnect with `since`
    else { es.close(); scheduleReconnect(); }
  };
}
function scheduleReconnect() {
  setTimeout(connectDirect, retry);
  retry = Math.min(retry * 2, 15000);
}
