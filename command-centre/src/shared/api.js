// REST client for the VSF platform API (REST API v1 draft + spec §11).
// Every response uses the envelope {ok, summary, as_of, data, ...}; this client returns `data`
// (or the whole body when a server answers without the envelope).
import { bus } from './bus.js';

export const CFG = Object.assign({
  apiBase: '/api/v1', eventsPath: '/events', plantId: 'plant-a', currency: 'RM',
  clockSyncMs: 10000, fallbackRefreshMs: 60000, operatorParam: 'op',
  // chat goes to the agents' backend through the gateway (/agent/chat/<role>/messages)
  chatBase: '/agent/chat', chatPollMs: 1500, chatTimeoutMs: 180000, agentProfileBase: '/agent/profile', agentRunsBase: '/agent/runs', eventsWorker: 'assets/events-worker.js',
  speedPresets: [{ label: '1×', speed: 1 }, { label: '2×', speed: 2 }, { label: '4×', speed: 4 }],
}, window.VSF_CONFIG || {});

export class ApiError extends Error {
  constructor(status, code, message, hint) { super(message || code || `HTTP ${status}`); this.status = status; this.code = code; this.hint = hint; }
}

const qs = (params) => {
  const p = Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== null && v !== '');
  return p.length ? '?' + p.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&') : '';
};

async function call(method, path, { params, body, role, base = CFG.apiBase } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(base + path + qs(params), { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    throw new ApiError(0, 'network', 'Cannot reach the platform API');
  }
  let json = null;
  try { json = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok || (json && json.ok === false)) {
    const err = (json && json.error) || {};
    // the agents' backend (FastAPI) answers errors as {detail: "..."} or {detail: {message: ...}}
    const detail = json && json.detail;
    const message = err.message || (typeof detail === 'string' ? detail : detail && detail.message);
    throw new ApiError(res.status, err.code, message, err.hint);
  }
  if (json && typeof json === 'object' && 'ok' in json && 'data' in json) return json.data;
  return json;
}

export const get = (path, params, base) => call('GET', path, { params, base });
export const post = (path, body, role = 'human', base) => call('POST', path, { body, role, base });

// HUD sends {action:'play'|'pause', speed}; the platform wants {paused, speed}
function clockBody(b = {}) {
  const out = {};
  if (b.action) out.paused = b.action === 'pause';
  for (const k of ['paused', 'speed', 'advance_minutes', 'set_time']) if (b[k] !== undefined) out[k] = b[k];
  return out;
}

// list helper: accepts {items:[...]} or a bare array
export const items = (d) => (Array.isArray(d) ? d : (d && Array.isArray(d.items) ? d.items : []));

const P = () => encodeURIComponent(CFG.plantId);
const E = encodeURIComponent;

export const api = {
  // simulation clock. The platform has no /sim/* routes: the state is in GET /health (playback)
  // and the operator sets it with POST /admin/clock {paused, speed, advance_minutes, set_time}.
  simState: async () => { const h = await get('/health', undefined, ''); return h && h.playback ? h.playback : h; },
  simClock: (body) => post('/admin/clock', clockBody(body), 'human', ''),
  // the scenario (main / partial) is fixed when the backend starts (VSF_SCENARIO); reset = new database
  simBranch: async () => { throw new ApiError(501, 'not_supported', 'Branch is set when the backend starts (VSF_SCENARIO).'); },
  simReset: async () => { throw new ApiError(501, 'not_supported', 'Reset: restart the backend with a fresh database.'); },

  plant: () => get(`/plants/${P()}`),
  plantRealtime: () => get(`/plants/${P()}/realtime`),
  invertersRealtime: () => get(`/plants/${P()}/devices/realtime`, { type: 'inverter' }),
  device: (id) => get(`/devices/${E(id)}`),
  deviceRealtime: (id) => get(`/devices/${E(id)}/realtime`),
  deviceBaseline: (id) => get(`/devices/${E(id)}/baseline`),
  strings: (invId) => get(`/devices/${E(invId)}/strings`),
  stringRanking: (limit = 10) => get(`/plants/${P()}/strings/ranking`, { metric: 'baseline_ratio', order: 'asc', limit }),
  optimizers: (stringId) => get(`/strings/${E(stringId)}/optimizers`),
  optimizerRanking: (metric = 'temp_delta_c', limit = 10) => get(`/plants/${P()}/optimizers/ranking`, { metric: metric === 'temp_delta' ? 'temp_delta_c' : metric, limit }),

  // The platform rejects a query when any id lacks any metric, and has no plant-level series.
  // So: one query per id (only that id's metrics), and the plant's ac_power_kw is the sum of the 12 inverters.
  history: async (ids, metrics, start_time, end_time, interval = '5m', extra = {}) => {
    ids = [].concat(ids); metrics = [].concat(metrics);
    const q = (id, ms) => get('/history', { ids: id, metrics: ms.join(','), start_time, end_time, interval, ...extra });
    const one = async (id) => {
      if (id === CFG.plantId) return plantSeries(metrics, q);
      const kind = deviceKind(id), known = HISTORY_METRICS[kind];
      const ms = known ? metrics.filter((m) => known.includes(m)) : metrics;
      if (!ms.length) return [];
      return (await q(id, ms)).series || [];
    };
    const series = (await Promise.all(ids.map(one))).flat();
    return { interval, series };
  },
  energy: (start_time, end_time, interval = '1d') => get(`/plants/${P()}/energy`, { start_time, end_time, interval }),

  // no /weather/current: combine the weather station (EMI-01) with the first forecast hour
  weatherCurrent: async () => {
    const [emi, fc] = await Promise.all([get(`/devices/EMI-01/realtime`).catch(() => ({})), get(`/plants/${P()}/weather/forecast`, { hours: 1 }).catch(() => null)]);
    const f = items(fc)[0] || {};
    const cloud = f.cloud_cover != null ? Math.round(f.cloud_cover * 100) : null, rainP = f.rain_probability;
    const condition = rainP >= 0.7 ? 'heavy_rain' : rainP >= 0.4 ? 'light_rain' : cloud >= 70 ? 'overcast' : cloud >= 30 ? 'partly_cloudy' : 'clear';
    return { ...emi, cloud_pct: cloud, rain_probability: rainP, rain_mm: f.rain_mm ?? null, gust_m_s: f.wind_speed_m_s ?? emi.wind_speed_m_s ?? null, condition, source: 'EMI-01 + forecast' };
  },
  // weather history = the weather station's history
  weatherHistory: (start_time, end_time, interval = '1h') => get('/history', { ids: 'EMI-01', metrics: 'irradiance_w_m2,ambient_temp_c,wind_speed_m_s', start_time, end_time, interval }),
  weatherForecast: (hours = 6) => get(`/plants/${P()}/weather/forecast`, { hours }),

  alarms: (params = {}) => get('/alarms', { plant_id: CFG.plantId, ...params }),
  anomalies: (status = 'open') => get('/analytics/anomalies', { plant_id: CFG.plantId, status }),
  incidents: (params = {}) => get('/incidents', params),
  incident: (id) => get(`/incidents/${E(id)}`),

  // no GET /agents: agent state comes from SSE agent.status (see store.js)
  assets: (type) => get('/assets', { type }),
  task: (id) => get(`/tasks/${E(id)}`),
  approvals: (status = 'pending') => get('/approvals', { status }),
  decideApproval: (id, decision, comment) => post(`/approvals/${E(id)}/decision`, { decision, comment }, 'human'),

  // no ticket list route: tickets come from SSE vendor_ticket.* (see store.js); detail by id
  vendorTicket: (id) => get(`/vendor-tickets/${E(id)}`),
  asset: (id) => get(`/assets/${E(id)}`),

  // the platform has no chat route: chat is a direct message to the agent in the agents' backend.
  // The reply is emitted on the bus as a chat.message event, as the views expect.
  chat: (agent, text) => chat(agent, text),
  // the agent's own definition in the agents' backend: soul, skills (playbooks), tools, memory, current task
  agentProfile: (agent) => get('', undefined, `${CFG.agentProfileBase}/${E(agent)}`),
  // the agent's recent runs in the agents' backend (time, status, tool calls, cost, steps)
  agentRuns: (agent, limit = 20) => get('', { limit }, `${CFG.agentRunsBase}/${E(agent)}`),
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const messageId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
async function chat(agent, text) {
  const base = `${CFG.chatBase}/${E(agent)}`;
  const { context_epoch } = await get('/messages', { limit: 1 }, base);
  const sent = await post('/messages', { client_message_id: messageId(), context_epoch, text }, 'human', base);
  const until = Date.now() + CFG.chatTimeoutMs;
  while (Date.now() < until) {
    await sleep(CFG.chatPollMs);
    const turn = ((await get('/messages', { message_ids: sent.message_id }, base)).turns || [])[0] || {};
    if (turn.reply) {
      const ev = { seq: null, type: 'chat.message', time: turn.reply.farm_time || null, incident_id: null, data: { agent, text: turn.reply.text } };
      bus.emit('ev:chat.message', ev);
      return turn.reply;
    }
    const state = turn.task && turn.task.state;
    if (state === 'blocked' || state === 'cancelled') throw new ApiError(409, state, turn.task.detail || `The reply was ${state}.`);
  }
  throw new ApiError(504, 'timeout', 'No reply from the agent yet. It may still answer in the chat app.');
}

// metrics each device kind keeps in history (from the platform's realtime fields)
const HISTORY_METRICS = {
  emi: ['irradiance_w_m2', 'irradiation_today_kwh_m2', 'ambient_temp_c', 'module_temp_c', 'wind_speed_m_s', 'wind_direction_deg'],
  meter: ['active_power_kw', 'power_factor', 'export_energy_total_kwh', 'import_energy_total_kwh', 'export_energy_today_kwh', 'import_energy_today_kwh'],
  ess: ['power_kw', 'soc', 'soh', 'charge_energy_total_kwh', 'discharge_energy_total_kwh'],
  acd: ['active_power_kw'],
  inverter: ['ac_power_kw', 'reactive_power_kvar', 'dc_power_kw', 'efficiency', 'internal_temp_c', 'power_factor', 'grid_frequency_hz', 'energy_today_kwh', 'state_code', 'load_ratio'],
};
const deviceKind = (id) => (/^EMI-/.test(id) ? 'emi' : /^METER-/.test(id) ? 'meter' : /^ESS-/.test(id) ? 'ess' : /^ACD-/.test(id) ? 'acd' : /^INV-\d+$/.test(id) ? 'inverter' : null);

async function plantSeries(metrics, q) {
  if (!metrics.includes('ac_power_kw')) return [];
  const invs = Array.from({ length: 12 }, (_, i) => `INV-${String(i + 1).padStart(2, '0')}`);
  const d = await q(invs.join(','), ['ac_power_kw']);
  const sum = new Map();
  for (const s of d.series || []) for (const [t, v] of s.points || []) if (v != null) sum.set(t, (sum.get(t) || 0) + v);
  const points = [...sum.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([t, v]) => [t, Math.round(v * 10) / 10]);
  return [{ id: CFG.plantId, metric: 'ac_power_kw', points, derived: 'sum of INV-01..INV-12' }];
}

// ---------- ID helpers (platform IDs: INV-09, INV-09.PV07, INV-12.PV03.M14) ----------
export const pad2 = (n) => String(n).padStart(2, '0');
export const invId = (i) => `INV-${pad2(i)}`;                 // 1-based
export const strId = (i, pv) => `INV-${pad2(i)}.PV${pad2(pv)}`; // 1-based
export function parseStr(id) {
  const m = /^INV-(\d+)\.PV(\d+)(?:\.M(\d+))?$/.exec(id || '');
  return m ? { inv: +m[1], pv: +m[2], m: m[3] ? +m[3] : null } : null;
}
// Older IDs from the data spec (STR-09-07, MOD-12-03-14, OPT-12-03-14) mapped to platform IDs.
export function normId(id) {
  let m = /^STR-(\d+)-(\d+)$/.exec(id || ''); if (m) return strId(+m[1], +m[2]);
  m = /^(?:MOD|OPT)-(\d+)-(\d+)-(\d+)$/.exec(id || ''); if (m) return `${strId(+m[1], +m[2])}.M${pad2(+m[3])}`;
  return id;
}
