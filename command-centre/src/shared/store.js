// Shared state, refreshed from REST when SSE says something changed.
// Views subscribe with bus.on('store:<key>', fn) and read `store.<key>`.
import { api, items, invId, CFG, normId } from './api.js';
import { bus } from './bus.js';
import { clock } from './clock.js';
import { liveOnly } from './replay.js';

export const N_INV = 12, N_STR = 18;
export const AUX = { emi: 'EMI-01', meter: 'METER-01', ess: 'ESS-01', acd: 'ACD-01' };

export const store = {
  plant: null, realtime: null, inverters: {}, strings: {}, emi: null, meter: null, ess: null, acd: null,
  weather: null, forecast: [], alarms: [], incidents: [], agents: [], tickets: [], approvals: [], hotspots: [],
  assets: [], tasks: {}, errors: {}, lastTickAt: 0, asOf: null,
};

async function load(key, fn, map = (x) => x) {
  try {
    const v = map(await fn());
    store[key] = v; delete store.errors[key];
    bus.emit('store:' + key, v);
    return v;
  } catch (e) {
    store.errors[key] = e; bus.emit('store:error', { key, error: e });
    return null;
  }
}

const byId = (list, k = 'device_id') => Object.fromEntries(items(list).map((x) => [x[k] || x.id, x]));

export async function refreshTelemetry() {
  const jobs = [
    load('realtime', api.plantRealtime).then((r) => { if (r && r.as_of) { store.asOf = r.as_of; clock.nudge(r.as_of); } }),
    load('inverters', api.invertersRealtime, (d) => byId(d)),
    load('emi', () => api.deviceRealtime(AUX.emi)),
    load('meter', () => api.deviceRealtime(AUX.meter)),
    load('ess', () => api.deviceRealtime(AUX.ess)),
    load('acd', () => api.deviceRealtime(AUX.acd)),
    load('weather', api.weatherCurrent),
    load('hotspots', () => api.optimizerRanking('temp_delta', 5), (d) => items(d).map((o) => ({ ...o, optimizer_id: normId(o.optimizer_id || o.opt_id || o.id) }))),
  ];
  // strings for all 12 inverters, in parallel
  const strJobs = [];
  for (let i = 1; i <= N_INV; i++) {
    const id = invId(i);
    strJobs.push(api.strings(id).then((d) => { store.strings[id] = items(d); }).catch((e) => { store.errors['strings:' + id] = e; }));
  }
  await Promise.all([...jobs, Promise.all(strJobs).then(() => bus.emit('store:strings', store.strings))]);
  store.lastTickAt = performance.now();
  bus.emit('store:telemetry', store);
}

export const refreshers = {
  forecast: () => load('forecast', () => api.weatherForecast(6), items),
  alarms: () => load('alarms', () => api.alarms({ status: 'active' }), items),
  incidents: () => load('incidents', () => api.incidents({ status: 'open' }), items),
  // the platform has no list routes for agents or tickets: both are kept from SSE events (below)
  agents: () => bus.emit('store:agents', store.agents),
  tickets: () => bus.emit('store:tickets', store.tickets),
  approvals: () => load('approvals', () => api.approvals('pending'), items),
  assets: () => load('assets', () => api.assets(), items),
  plant: () => load('plant', api.plant),
};

// agents: {agent_id, status, current_task}, updated from agent.status / task.started / incident.step
function setAgent(id, patch) {
  const k = agentKey(id); if (!k) return;
  const list = store.agents.length ? store.agents : Object.keys(AGENT_META).map((a) => ({ agent_id: a, status: 'idle', current_task: '' }));
  store.agents = list.map((a) => (a.agent_id === k ? { ...a, ...patch } : a));
  bus.emit('store:agents', store.agents);
}
// vendor ticket from the platform shape (vendor_ticket.* payload) to the one the views draw
function upsertTicket(t) {
  if (!t || !t.ticket_id) return;
  const view = {
    ...t, asset_id: t.target, opened_at: t.created_at, vendor_name: t.simulated ? 'Vendor (simulated)' : 'Vendor',
    replies: t.reply ? [{ ts: t.reply.at, text: t.reply.text, visit_at: t.visit_at }] : [],
    visit: t.visited_at ? { at: t.visited_at, status: 'completed', result: t.resolution || '' } : null,
  };
  store.tickets = [view, ...store.tickets.filter((x) => x.ticket_id !== t.ticket_id)];
  bus.emit('store:tickets', store.tickets);
}

export async function refreshAll() {
  await Promise.all([refreshTelemetry(), ...Object.values(refreshers).map((f) => f())]);
}

let started = false;
export function startStore() {
  if (started) return; started = true;
  refreshAll();
  // SSE drives refreshes; a reset or branch switch reloads everything
  // ticks are coalesced: on connect the stream replays every earlier tick of the day, and one refresh per tick
  // would send hundreds of requests at once
  let tickTimer = null, lastTick = null;
  bus.on('tick', (ev) => {
    lastTick = ev;
    if (tickTimer) return;
    tickTimer = setTimeout(() => {
      tickTimer = null;
      // a tick while we think the clock is paused (or far off) means the operator changed it: re-sync now
      const t = lastTick && (lastTick.time || (lastTick.data && lastTick.data.ts));
      if (clock.paused || (t && Math.abs(Date.parse(t) - (clock.nowMs() || 0)) > 600000)) clock.sync(); else if (t) clock.nudge(t);
      refreshTelemetry(); refreshers.forecast();
    }, 400);
  });
  bus.on('ev', (ev) => { if (ev.time && ev.type !== 'chat.message') clock.nudge(ev.time); });
  // during a story replay the farm's incidents come from the replay (replay.js): live re-reads wait
  const live = (fn) => liveOnly(store, fn);
  bus.on('ev:alarm.raised', live(refreshers.alarms)); bus.on('ev:alarm.cleared', live(refreshers.alarms));
  for (const t of ['incident.created', 'incident.updated', 'anomaly.detected']) bus.on('ev:' + t, live(refreshers.incidents));
  bus.on('ev:agent.status', (ev) => { setAgent(ev.data.agent, { status: ev.data.status, incident_id: ev.incident_id }); });
  bus.on('ev:task.started', (ev) => { const t = ev.data || {}; if (t.created_by || t.assignee) setAgent(t.assignee || t.created_by, { current_task: `${t.type || 'task'} ${t.task_id || ''}`.trim() }); });
  bus.on('ev:incident.step', (ev) => { const d = ev.data || {}; if (d.agent) setAgent(d.agent, { current_task: d.text || '' }); });
  for (const t of ['vendor_ticket.created', 'vendor_ticket.reply', 'vendor_ticket.visit', 'vendor_ticket.closed']) bus.on('ev:' + t, (ev) => upsertTicket(ev.data));
  bus.on('ev:field.visit', () => { refreshers.tickets(); refreshTelemetry(); });
  bus.on('ev:approval.requested', live(refreshers.approvals)); bus.on('ev:approval.decided', live(refreshers.approvals));
  for (const t of ['task.started', 'task.completed', 'task.failed']) bus.on('ev:' + t, (ev) => {
    live(refreshers.assets)();
    if (ev.data && ev.data.task_id) store.tasks[ev.data.task_id] = { ...(store.tasks[ev.data.task_id] || {}), ...ev.data };
  });
  // overlay changes rewrite data after the action: re-read telemetry (views re-pull their curves on this event)
  for (const t of ['isolation.updated', 'task.completed', 'field.visit', 'command.verified']) bus.on('ev:' + t, live(() => { refreshTelemetry(); bus.emit('data:rewritten', t); }));
  bus.on('ev:sim.reset', () => { store.tasks = {}; refreshAll(); bus.emit('data:rewritten', 'reset'); });
  bus.on('ev:sim.branch', () => { refreshAll(); bus.emit('data:rewritten', 'branch'); });
  bus.on('clock:mode', () => refreshTelemetry());
  // safety net: if ticks stop (SSE down) while the clock runs, poll slowly
  if (CFG.fallbackRefreshMs > 0) setInterval(() => {
    if (!clock.paused && performance.now() - store.lastTickAt > CFG.fallbackRefreshMs) refreshTelemetry();
  }, Math.max(5000, CFG.fallbackRefreshMs / 2));
}

// ---------- derived helpers ----------
export const STATE_LABEL = {
  grid_connected: 'Grid-connected', limited: 'Grid curtailment', derating: 'Derating', no_irradiance: 'Night standby',
  starting: 'Starting', fault: 'Fault', dc_switch_off: 'DC switch off', comm_lost: 'No data',
};
const CODE_STATE = { 512: 'grid_connected', 513: 'limited', 514: 'derating', 2: 'no_irradiance', 40960: 'no_irradiance', 0: 'no_irradiance', 256: 'starting', 768: 'fault', 774: 'dc_switch_off', 45056: 'comm_lost' };
export function invState(inv) {
  if (!inv) return 'comm_lost';
  if (inv.online === false || (inv.ac_power_kw == null && inv.state == null && inv.state_code == null)) return 'comm_lost';
  return inv.state || CODE_STATE[inv.state_code] || 'grid_connected';
}
export const stringRatio = (s) => (s && s.baseline_ratio != null ? s.baseline_ratio : (s && s.peer_ratio != null ? s.peer_ratio : null));
export function lowStrings() {
  const out = [];
  for (const [inv, list] of Object.entries(store.strings)) for (const s of list || []) if (s.status === 'low' || s.status === 'zero') out.push({ inv, ...s });
  return out;
}
export const money = (v) => (v == null ? '—' : `${CFG.currency} ${Math.round(v).toLocaleString('en')}`);
export const fmt = (v, d = 0) => (v == null || Number.isNaN(v) ? '—' : Number(v).toLocaleString('en', { minimumFractionDigits: d, maximumFractionDigits: d }));
export const AGENT_META = {
  pe: { name: 'Platform Engineer', role: 'AI agent', color: '#1aa3c4' },
  ops: { name: 'Field Ops Manager', role: 'AI agent', color: '#f08a24' },
  mgr: { name: 'Farm Manager', role: 'AI agent', color: '#7c5ce0' },
};
export const agentKey = (a) => {
  const s = String(a || '').toLowerCase();
  if (s.startsWith('pe') || s.includes('platform') || s.includes('wei') || s.includes('engineer')) return 'pe';
  if (s.startsWith('ops') || s.includes('field') || s.includes('ravi')) return 'ops';
  if (s.startsWith('mgr') || s.includes('manager') || s.includes('aisyah')) return 'mgr';
  return null;
};
