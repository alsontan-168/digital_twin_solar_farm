// SSE client for GET /events?plant_id=&since=<seq>.
// Accepts either named SSE events (`event: incident.step`) or unnamed ones whose JSON carries `type`.
// Every event is re-emitted on the bus as `ev:<type>` and `ev` with the normalised payload
// {seq, type, time, incident_id, data}. telemetry.tick and data.tick are also emitted as `tick`.
import { CFG } from './api.js';
import { bus } from './bus.js';

export const EVENT_TYPES = [
  'telemetry.tick', 'data.tick', 'string.status_changed', 'alarm.raised', 'alarm.cleared', 'anomaly.detected',
  'incident.created', 'incident.updated', 'incident.step', 'agent.status', 'handoff',
  'task.started', 'task.progress', 'task.completed', 'task.failed', 'approval.requested', 'approval.decided',
  'command.applied', 'command.verified', 'schedule.daily_review', 'ticket.updated', 'field.visit',
  'chat.message', 'isolation.updated', 'sim.reset', 'sim.branch',
  // names the platform actually sends (vsf_platform); the aliases below map them onto the ones above
  'anomaly.recovery_progress', 'command.failed', 'incident.stale', 'isolation.requested', 'isolation.decided', 'isolation.expired',
  'module.replacement_completed', 'optimizer.daily_review', 'report.submitted', 'routine.daily', 'routine.hourly',
  'routine.startup', 'routine.weekly', 'task.waiting', 'vendor_ticket.created', 'vendor_ticket.reply', 'vendor_ticket.visit', 'vendor_ticket.closed',
];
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

export function connectEvents() {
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
  setTimeout(connectEvents, retry);
  retry = Math.min(retry * 2, 15000);
}
