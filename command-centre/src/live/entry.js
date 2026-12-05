// Helio Command Centre — "live map" layout (option D).
// Every figure comes from the platform REST API and SSE; offline, scripts/offline_shim.js answers the same calls
// from recorded backend data. The case (steps, drone, approval, recovery) is rebuilt from the event stream, which
// replays the whole day on connect, so a reload always lands on the right state.
import { CFG, get, invId, strId, normId, parseStr } from './shared/api.js';
import { bus } from './shared/bus.js';
import { clock, hhmm, dayLabel, isoLocal, dayStartMs, tsHHMM } from './shared/clock.js';
import { connectEvents, sseState } from './shared/sse.js';
import { api } from './shared/api.js';
import { store, startStore, refreshers, invState, stringRatio, fmt, AGENT_META as META0, agentKey, N_INV, N_STR } from './shared/store.js';
// the same names as Helio's Agents tab (solar-agents): role names, the store's colours
const AGENT_META = {
  pe: { ...META0.pe, name: 'Platform Engineer', role: 'Telemetry and incidents', ini: 'PE' },
  ops: { ...META0.ops, name: 'Field Ops Manager', role: 'Field tasks, crews and vendors', ini: 'FO' },
  mgr: { ...META0.mgr, name: 'Farm Manager', role: 'Decisions and approvals', ini: 'FM' },
};
const NAME = (k) => (AGENT_META[agentKey(k)] || {}).name || k;
import { init as init3d } from './dash3d.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pct = (v) => (v == null || Number.isNaN(v) ? '—' : Math.round(v * 100) + '%');
const cur = (v) => (v == null ? '—' : `${CFG.currency}${Math.round(v).toLocaleString('en')}`);
const median = (a) => { const s = a.filter((x) => x != null).sort((x, y) => x - y); if (!s.length) return null; const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const REPLAY = !!window.__VSF_SNAP;   // the offline pack defines it
const OPEN_AT = 0.85, RECOVER_AT = 0.90, RECOVER_N = 6;

/* ---------------- back to the 3D farm ---------------- */
if (window.parent !== window) document.body.classList.add('inframe');   // Helio's menu button sits top-left
function back() {
  if (window.parent && window.parent !== window) window.parent.postMessage({ type: 'vsf:dashboard-close' }, location.origin);
  else location.href = 'index.html';
}
$('closeDash').addEventListener('click', back);
addEventListener('keydown', (e) => { if (e.key === 'Escape') { if (DV.replay) { DV.replay = false; DV.playing = false; paintDrone(); } else if (VIEW === 'agents') setView('farm'); else back(); } });

/* ---------------- cases, rebuilt from events ----------------
   Every incident the platform or the agents open is kept (soiling, micro-crack, shading, partial recovery, power limits…).
   The card shows one; chips switch between them. Nothing here writes to the platform except the operator's own
   Approve / Reject on approvals that need a human, and questions sent to the agents' chat. */
const cases = new Map();               // incident_id → case
let C = { id: null }, pinned = null;   // C = the case on screen
const msgs = [];                       // agent messages, oldest first
const agentStatus = { pe: 'idle', ops: 'idle', mgr: 'idle' };
const NOISE = [/status and observed result\.$/, /and its evidence\.$/, /^T-\d+: [a-z_]+\.$/, /^Handed INC-/, /^Updated INC-/, /^APR-\d+: \w+\.$/];
const approvalsSeen = new Map();       // approval_id → {approval_id, subject, approver_role, decision, incident_id}
function caseOf(id, ev) {
  if (!id) return null;
  let K = cases.get(id);
  if (!K) {
    K = { id, title: id, status: 'open', created: ev && ev.time, targets: [], detect: null, drone: null, clean: null, approval: null, apDetail: null,
      closed: null, recovered: false, partial: null, isolations: new Map(), tickets: new Map(), commands: new Map(), replaced: null, stale: null, last: null };
    cases.set(id, K);
  }
  return K;
}
function pickCase() {
  if (pinned && cases.has(pinned)) { C = cases.get(pinned); return; }
  const all = [...cases.values()], open = all.filter((k) => !k.closed);
  C = (open.length ? open : all).sort((x, y) => Date.parse(y.created || 0) - Date.parse(x.created || 0))[0] || { id: null };
}
function say(agent, text, time, ref) {
  const k = agentKey(agent); if (!k || !text) return;
  const last = msgs[msgs.length - 1];
  if (last && last.k === k && last.text === text) return;
  msgs.push({ k, text, time, ref }); if (msgs.length > 200) msgs.shift();
}
async function loadApproval(K) {
  if (!K || !K.approval) return;
  try { K.apDetail = await get(`/approvals/${encodeURIComponent(K.approval.id)}`); } catch (e) { /* shown as — */ }
  paintSoon();
}
const TASK_NAME = { drone_inspection: 'drone inspection', robot_cleaning: 'robot cleaning', manual_cleaning: 'manual cleaning' };
bus.on('ev', (ev) => {
  const d = ev.data || {}, K = caseOf(ev.incident_id || d.incident_id, ev);
  switch (ev.type) {
    case 'incident.created': if (K) { K.title = d.title || K.title; K.created = ev.time; K.status = d.status || 'open'; } break;
    case 'anomaly.detected': if (K) { K.targets = (d.targets || []).map(normId); K.detect = d; } break;
    case 'incident.updated':
      if (!K) break;
      if (d.title) K.title = d.title;
      if (d.status) K.status = d.status;
      if (['resolved', 'closed'].includes(d.status)) K.closed = ev.time;
      break;
    case 'incident.stale': if (K) K.stale = ev.time; say(d.agent || 'mgr', `${ev.incident_id} has had no progress for a while${d.title ? ': ' + d.title : ''}.`, ev.time, ev.incident_id); break;
    case 'task.started': case 'task.completed': case 'task.failed': case 'task.progress': case 'task.waiting': {
      if (!K) break;
      const t = { ...d, at: ev.time, status: ev.type === 'task.failed' ? 'failed' : d.status };
      if (d.type === 'drone_inspection') K.drone = t; else if (/cleaning/.test(d.type || '')) K.clean = t;
      K.last = { time: ev.time, text: `${cap(TASK_NAME[d.type] || (d.type || 'task').replace(/_/g, ' '))} ${d.task_id}: ${ev.type === 'task.waiting' ? 'waiting' : t.status || ev.type.split('.')[1]}` };
      if (ev.type === 'task.started') say(d.created_by || 'ops', `Started ${TASK_NAME[d.type] || (d.type || 'task').replace(/_/g, ' ')} ${d.task_id} with ${d.asset_id || 'the crew'}${d.eta ? `, done by ${tsHHMM(d.eta)}` : ''}.`, ev.time, d.task_id);
      if (ev.type === 'task.failed') say(d.created_by || 'ops', `${d.task_id} failed${d.result && d.result.reason ? ': ' + d.result.reason : ''}.`, ev.time, d.task_id);
      break;
    }
    case 'approval.requested':
      approvalsSeen.set(d.approval_id, { ...d, incident_id: ev.incident_id, at: ev.time });
      if (K) { if (!K.approval || (d.subject && d.subject.kind === 'task')) K.approval = { id: d.approval_id, subject: d.subject, approver_role: d.approver_role, at: ev.time, decision: null }; loadApproval(K); }
      if (d.approver_role === 'human') { bus.emit('needs-you'); }
      break;
    case 'approval.decided': {
      const A = approvalsSeen.get(d.approval_id); if (A) A.decision = d.decision;
      if (K && K.approval && K.approval.id === d.approval_id) { K.approval.decision = d.decision; loadApproval(K); }
      if (d.decision) say(d.decision.by || 'mgr', `${d.decision.decision === 'approve' ? 'Approved' : 'Rejected'} ${d.subject ? d.subject.id : ''}${d.decision.comment ? ': ' + d.decision.comment : '.'}`.trim(), ev.time, d.approval_id);
      bus.emit('needs-you');
      break;
    }
    case 'anomaly.recovery_progress':
      if (!K) break;
      if (d.remaining_targets && !d.remaining_targets.length) K.recovered = ev.time;
      else K.partial = { recovered: (d.recovered_targets || []).length, remaining: (d.remaining_targets || []).length, at: ev.time };
      break;
    case 'isolation.requested': case 'isolation.decided': case 'isolation.expired': case 'module.replacement_completed':
      if (K) { K.isolations.set(d.isolation_id, { ...d, at: ev.time }); if (ev.type === 'module.replacement_completed') K.replaced = ev.time;
        K.last = { time: ev.time, text: ev.type === 'module.replacement_completed' ? `Module replaced on ${d.target}` : `Isolation ${d.isolation_id} of ${d.target}: ${String(d.status || '').replace(/_/g, ' ')}` }; }
      if (ev.type === 'isolation.requested') say(d.created_by || 'ops', `Asked to isolate ${d.target} for ${d.duration_minutes} min: ${d.reason || ''}`, ev.time, d.isolation_id);
      if (ev.type === 'module.replacement_completed') say('ops', `Module replaced on ${d.target}.`, ev.time, d.isolation_id);
      break;
    case 'vendor_ticket.created': case 'vendor_ticket.reply': case 'vendor_ticket.visit': case 'vendor_ticket.closed':
      if (K) { K.tickets.set(d.ticket_id, { ...d, at: ev.time }); K.last = { time: ev.time, text: `Vendor ticket ${d.ticket_id}: ${ev.type.split('.')[1]}` }; }
      if (ev.type === 'vendor_ticket.created') say(d.created_by || 'ops', `Opened vendor ticket ${d.ticket_id} for ${d.target || 'the fault'}.`, ev.time, d.ticket_id);
      if (ev.type === 'vendor_ticket.reply' && d.reply) say('ops', `Vendor replied on ${d.ticket_id}: ${d.reply.text || ''}`, ev.time, d.ticket_id);
      break;
    case 'command.applied': case 'command.verified': case 'command.failed':
      if (K) { K.commands.set(d.command_id, { ...d, at: ev.time, state: ev.type.split('.')[1] }); K.last = { time: ev.time, text: `Command ${d.command_id}: ${ev.type.split('.')[1]}` }; }
      say(d.created_by || 'pe', `${d.command_id} ${ev.type.split('.')[1]}${d.params && d.params.limit_kw ? `: plant limited to ${fmt(d.params.limit_kw, 0)} kW until ${tsHHMM(d.params.until)}` : ''}.`, ev.time, d.command_id);
      break;
    case 'report.submitted': say(d.created_by || 'mgr', `Submitted report ${d.report_id} for ${d.date}.`, ev.time, d.report_id); break;
    case 'handoff': say(d.from, d.summary, ev.time, `Handoff → ${(AGENT_META[agentKey(d.to)] || {}).name || d.to}`); break;
    case 'incident.step': if (!NOISE.some((r) => r.test(d.text || ''))) say(d.agent, d.text, ev.time, ev.incident_id || ''); break;
    case 'agent.status': { const k = agentKey(d.agent); if (k) agentStatus[k] = d.status; break; }
    case 'alarm.raised': case 'alarm.cleared': break;
    case 'sim.reset': location.reload(); return;
    default: if (!K) return;
  }
  // cases the agents open themselves have no anomaly: take the targets from the handoff, isolation, ticket or task
  if (K && !K.targets.length) {
    const t = (d.payload && d.payload.targets) || d.targets || (d.target ? [d.target] : null);
    if (t && t.length) K.targets = t.map(normId);
  }
  pickCase();
  paintSoon();
});

/* six steps that fit every case: Detected · Inspect · Approve · Fix · Verify · Close (labels follow what happened) */
function flags(K = C) {
  const iso = [...K.isolations.values()], tk = [...K.tickets.values()], cm = [...K.commands.values()];
  const apPending = !!(K.approval && !K.approval.decision);
  return {
    inspected: !!K.drone || tk.length > 0, inspectedDone: !!(K.drone && K.drone.status === 'completed'),
    apPending, apDone: !!(K.approval && K.approval.decision && K.approval.decision.decision === 'approve'),
    fixStarted: !!K.clean || iso.length > 0 || tk.length > 0 || cm.length > 0,
    fixDone: !!(K.clean && K.clean.status === 'completed') || !!K.replaced || cm.some((c) => c.state === 'verified') || tk.some((t) => t.status === 'closed'),
    fixName: K.clean ? 'Cleaning' : iso.length || tk.length ? 'Repair' : cm.length ? 'Limit' : 'Fix',
    inspectName: K.drone ? 'Drone' : 'Inspect',
  };
}
function stepNow(K = C) {
  if (!K.id) return 0;
  if (K.closed) return 7;
  const f = flags(K);
  if (f.fixDone) return 5;
  if (f.apPending) return 3;
  if (f.fixStarted || f.apDone) return 4;
  if (f.inspectedDone) return 3;
  if (f.inspected) return 2;
  return 1;
}
const stepLabel = (s, K = C) => { const f = K.id ? flags(K) : {}; return ['detected', (f.inspectName === 'Drone' ? 'drone inspection' : 'inspection'), 'awaiting approval', (f.fixName || 'fix').toLowerCase(), 'verifying recovery', 'resolved'][Math.min(s, 6) - 1]; };

/* ---------------- header ---------------- */
let lastMs = null, movedAt = 0;
function paintHeader() {
  const ms = clock.nowMs();
  if (ms !== lastMs) { if (lastMs != null) movedAt = performance.now(); lastMs = ms; }
  const running = performance.now() - movedAt < 3000 || (!clock.paused && clock.ready);
  $('hClock').textContent = ms == null ? '—' : `${dayLabel(ms)} · ${hhmm(ms)}`;
  $('hRun').className = 'run' + (running ? '' : ' paused');
  $('hMode').textContent = ms == null ? '' : running ? (REPLAY ? 'following 3D' : `×${Math.round(clock.speed)}`) : 'paused';
  const src = $('hSrc');
  if (REPLAY) { src.className = 'chip replay'; src.innerHTML = '<i></i><b>Replay</b><span class="k">recorded backend data</span>'; }
  else if (sseState.connected && !clock.error) { src.className = 'chip live'; src.innerHTML = '<i></i><b>Live</b><span class="k">platform API</span>'; }
  else { src.className = 'chip warn'; src.innerHTML = '<i></i><b>Offline</b><span class="k">no backend</span>'; }
  const s = stepNow(), hc = $('hCase');
  if (!s) { hc.className = 'chip ok'; hc.innerHTML = '<i></i><b>No open case</b>'; }
  else { hc.className = 'chip ' + (s === 7 ? 'ok' : 'warn'); hc.innerHTML = `<i></i><b class="num">${esc(C.id)}</b><span class="k">· ${stepLabel(s)}</span>${cases.size > 1 ? `<span class="k">+${cases.size - 1}</span>` : ''}`; }
}
setInterval(paintHeader, 500);

/* ---------------- left column ---------------- */
const targetsNow = () => {
  // module ids (INV-12.PV03.M14) are drawn as their string
  if (C.id && C.targets.length) return [...new Set(C.targets.map((t) => t.replace(/\.M\d+$/i, '')))].filter((t) => parseStr(t));
  const low = [];
  for (const [, list] of Object.entries(store.strings)) for (const s of list || []) if (s.status === 'low' || s.status === 'zero') low.push(s.string_id);
  return low.slice(0, 6);
};
const strRow = (id) => { const p = parseStr(id); return p ? (store.strings[invId(p.inv)] || []).find((x) => x.string_id === id) : null; };
function targetLabel(ts) {
  if (!ts.length) return '';
  const ps = ts.map(parseStr).filter(Boolean), inv = ps[0] && ps.every((p) => p.inv === ps[0].inv) ? invId(ps[0].inv) : null;
  if (!inv) return `${ts.length} strings`;
  const pv = ps.map((p) => p.pv).sort((a, b) => a - b), f = (n) => `PV${String(n).padStart(2, '0')}`;
  return `${inv} · ${pv.length > 1 ? `${f(pv[0])}–${f(pv[pv.length - 1])}` : f(pv[0])}`;
}
function invLow(i) { return (store.strings[invId(i)] || []).filter((s) => s.status === 'low' || s.status === 'zero').length; }

function paintLeft() {
  const pl = store.plant || {}, dc = pl.device_counts || {}, ess = store.ess || {};
  const parts = [];
  if (pl.capacity_kwp) parts.push(`${fmt(pl.capacity_kwp / 1000, 2)} MWp`);
  parts.push(`${dc.inverter || N_INV} inverters`, `${dc.string || N_INV * N_STR} strings`);
  if (ess.capacity_kwh) parts.push(`${fmt(ess.capacity_kwh / 1000, ess.capacity_kwh % 1000 ? 1 : 0)} MWh ESS`);
  $('plantLine').textContent = parts.join(' · ');
  // inverter health: normal = connected and no string below baseline
  let ok = 0, low = 0;
  for (let i = 1; i <= N_INV; i++) { const st = invState(store.inverters[invId(i)]); if (st === 'grid_connected' && !invLow(i)) ok++; else low++; }
  if (Object.keys(store.inverters).length) { $('nOk').textContent = ok; $('nLow').textContent = low; }
  // weather, alarms, battery and any active power limit, in one line
  const em = store.emi || {}, w = store.weather || {}, e = store.ess || {}, al = (store.alarms || []).length;
  const soc = e.soc == null ? null : e.soc <= 1 ? e.soc * 100 : e.soc;
  const lim = [...cases.values()].flatMap((k) => [...k.commands.values()]).filter((c) => c.state !== 'failed' && c.params && c.params.until && Date.parse(c.params.until) > (clock.nowMs() || 0)).pop();
  const rain = w.rain_probability != null && w.rain_probability >= 0.4;
  $('ctxLine').innerHTML = [
    em.irradiance_w_m2 != null ? `<span>Sun <b>${fmt(em.irradiance_w_m2, 0)} W/m²</b></span>` : '',
    w.rain_probability != null ? `<span class="${rain ? 'w' : ''}">Rain <b>${pct(w.rain_probability)}</b></span>` : '',
    `<span class="${al ? 'w' : ''}">Alarms <b>${al}</b></span>`,
    soc != null ? `<span>Battery <b>${Math.round(soc)}%</b>${e.power_kw ? ` ${e.power_kw > 0 ? 'out' : 'in'} ${fmt(Math.abs(e.power_kw), 0)} kW` : ''}</span>` : '',
    lim ? `<span class="w">Limit <b>${fmt(lim.params.limit_kw, 0)} kW</b> to ${esc(tsHHMM(lim.params.until))}</span>` : '',
  ].filter(Boolean).join('');
  paintChips(); paintNeeds();
  paintCase(); paintPower(); paintVerify();
}
function paintChips() {
  const all = [...cases.values()].sort((x, y) => Date.parse(x.created || 0) - Date.parse(y.created || 0));
  $('caseChips').innerHTML = all.length > 1 ? all.map((k) => `<button data-case="${esc(k.id)}" aria-pressed="${k === C}" title="${esc(k.title)}"><i style="background:${k.closed ? 'var(--ok)' : 'var(--warn)'}"></i>${esc(k.id.replace(/^INC-0*/, '#'))}</button>`).join('') : '';
}
$('caseChips').addEventListener('click', (e) => { const b = e.target.closest('button[data-case]'); if (!b) return; pinned = b.dataset.case; pickCase(); paintSoon(); chartSoon(); });
/* approvals the platform gives to a human (commands, tasks over the manager's limit): the operator decides here */
const deciding = new Set();
function paintNeeds() {
  const list = (store.approvals || []).filter((a) => a.approver_role === 'human' && (a.status || 'pending') === 'pending');
  const box = $('needs'); box.hidden = !list.length;
  if (!list.length) return;
  box.innerHTML = `<h3>Needs you · ${list.length}</h3>` + list.map((a) => {
    const subj = a.subject || {}, b = a.benefit || {};
    const money = a.cost ? `Cost ${cur(a.cost)}${b.projected_30d_benefit != null ? ` · saves ${cur(b.projected_30d_benefit)} in 30 days` : ''}` : '';
    return `<div class="ap"><p><b>${esc(a.approval_id)}</b> · ${esc(subj.kind || '')} ${esc(subj.id || '')}${a.incident_id ? ` · ${esc(a.incident_id)}` : ''}</p>
      <small>${esc(a.summary || '')}${money ? ' ' + esc(money) : ''}${a.requested_by ? ` · asked by ${esc(NAME(a.requested_by))}` : ''}</small>
      <div class="btns"><button class="ok" data-ap="${esc(a.approval_id)}" data-d="approve" ${REPLAY || deciding.has(a.approval_id) ? 'disabled' : ''}>Approve</button><button class="no" data-ap="${esc(a.approval_id)}" data-d="reject" ${REPLAY || deciding.has(a.approval_id) ? 'disabled' : ''}>Reject</button>${REPLAY ? '<small style="margin:6px 0 0 6px">needs the live backend</small>' : ''}</div></div>`;
  }).join('');
}
$('needs').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-ap]'); if (!b || b.disabled) return;
  const id = b.dataset.ap; deciding.add(id); paintNeeds();
  try { await api.decideApproval(id, b.dataset.d, 'Decided by the operator in the Command Centre'); }
  catch (err) { alert(`Could not record the decision: ${err.message}`); }
  deciding.delete(id); refreshers.approvals();
});
bus.on('needs-you', () => refreshers.approvals());
const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
const FINDING = { soiling: 'Dust', shading: 'Shade', damage: 'Damage', hotspot: 'Hotspot' };

function paintCase() {
  const s = stepNow(), ts = targetsNow();
  $('caseId').textContent = C.id ? C.id : 'Case';
  $('caseStep').textContent = !s ? '' : s === 7 ? 'Resolved · 6 of 6' : `Step ${s} of 6 · ${cap(stepLabel(s))}`;
  const dr = C.drone, re = (dr && dr.status === 'completed' && dr.result) || null;
  // title says what is wrong, once: "INV-09 · PV07–PV12 dusty"
  const what = ts.length ? targetLabel(ts) : '';
  const ADJ = { soiling: 'dusty', shading: 'shaded', hotspot: 'hotspot', damage: 'damaged', crack: 'cracked' };
  $('caseTitle').textContent = C.id && re && ADJ[re.finding] ? `${what} ${ADJ[re.finding]}` : C.id ? (what && /below baseline/i.test(C.title) ? `${what} below baseline` : C.title) : ts.length ? `${what} below baseline` : 'No open case';
  const lo = (() => { const r = ts.map((id) => stringRatio(strRow(id))).filter((x) => x != null); return r.length ? Math.min(...r) : null; })();
  const since = C.detect && C.detect.started_at ? ` since ${tsHHMM(C.detect.started_at)}` : '';
  $('caseSub').textContent = !ts.length ? 'The agents are watching the plant.'
    : s === 7 ? `Back to ${pct(lo)} of their own baseline. Case closed at ${tsHHMM(C.closed)}.`
    : `${ts.length} string${ts.length === 1 ? '' : 's'} at ${pct(lo)} of their own baseline${s >= 5 ? ' now' : since}.${C.id ? '' : ' No case yet: opens below 85% for six readings.'}`;
  // stepper with the time each step happened
  const at = [C.created, dr && (dr.started_at || dr.at), C.approval && C.approval.decision && C.approval.decision.decided_at, C.clean && (C.clean.started_at || C.clean.at), C.clean && C.clean.completed_at, C.closed];
  const fl = C.id ? flags(C) : { inspectName: 'Drone', fixName: 'Cleaning' };
  const labs = ['Detected', fl.inspectName, 'Approved', fl.fixName, 'Verify', 'Close'];
  const firstOf = (m) => { if (!m) return null; const v = [...m.values()].map((x) => x.at).sort()[0]; return v || null; };
  if (C.id && !C.clean) { at[3] = firstOf(C.isolations) || firstOf(C.tickets) || firstOf(C.commands); at[4] = C.replaced || null; }
  [...$('steps').children].forEach((el, i) => {
    el.firstChild.textContent = labs[i];
    el.className = !s ? '' : i + 1 < s ? 'done' : i + 1 === s ? 'now' : '';
    el.querySelector('small').textContent = s && i + 1 <= s && at[i] ? tsHHMM(at[i]) : (i === 3 && s === 4 && C.clean && C.clean.eta ? `→${tsHHMM(C.clean.eta)}` : '');
  });
  // facts: drone, inverter, money
  const tp = ts[0] && parseStr(ts[0]), fi = pickedInv || (tp ? tp.inv : null) || 9, inv = store.inverters[invId(fi)] || {};
  $('fDrone').textContent = re ? `${FINDING[re.finding] || cap(re.finding || '—')} · ${pct(re.coverage)}` : dr ? 'Flying…' : '—';
  $('fHot').textContent = re ? `${re.hotspots ?? '—'} / ${re.cracks ? 'yes' : 'none'}` : '—';
  $('fInvL').textContent = `${invId(fi)} now`; $('fInv').textContent = inv.ac_power_kw == null ? '—' : `${fmt(inv.ac_power_kw, 1)} kW`;
  const ap = C.apDetail, b = ap && ap.benefit;
  $('fCost').textContent = ap ? cur(ap.cost) : '—';
  { const fx = C.id ? flags(C).fixName : 'Cleaning'; $('fCost').previousSibling.textContent = `${fx === 'Fix' || fx === 'Limit' ? 'Fix' : fx} cost`; const noMoney = !!(C.id && !ap && !C.clean); ['fCost', 'fBen', 'fPay'].forEach((k) => { $(k).parentElement.hidden = noMoney; }); }
  $('fBen').textContent = b && b.projected_30d_benefit != null ? cur(b.projected_30d_benefit) : '—';
  $('fPay').textContent = b && b.payback_days != null ? `${Math.round(b.payback_days)} days` : '—';
  $('facts').classList.toggle('off', !C.id);
  let note = '';
  const ap0 = C.approval || {};
  if (s === 3) note = ap0.approver_role === 'human' || (ap && ap.approver_role === 'human') ? 'Waiting for you: see “Needs you” above.' : ap && ap.policy ? `Waiting for the Farm Manager (limit ${cur(ap.policy.manager_limit)}).` : C.drone && C.drone.status === 'completed' ? 'Drone result is in; the team is deciding the fix.' : 'Waiting for approval.';
  else if (s === 2) note = C.drone ? 'Field Ops sent the drone to tell dust, shade and damage apart.' : 'Field Ops is inspecting.';
  else if (s === 1) note = 'The Platform Engineer is checking the evidence.';
  else if (s >= 4 && C.approval && C.approval.decision) {
    const d = C.approval.decision, who = (AGENT_META[agentKey(d.by)] || {}).name || d.by;
    note = d.decision === 'approve' ? `${who === 'human' ? 'You' : who} approved at ${tsHHMM(d.decided_at)}${ap && ap.policy && ap.approver_role === 'mgr' ? ` — within the ${cur(ap.policy.manager_limit)} limit` : ''}.` : `${who === 'human' ? 'You' : who} rejected at ${tsHHMM(d.decided_at)}.`;
  }
  if (s >= 4 && C.last && !(C.approval && C.approval.decision && s === 4 && C.clean)) note = `${note ? note + ' ' : ''}Latest: ${C.last.text} (${tsHHMM(C.last.time)}).`;
  if (s === 7) note = C.recovered ? `Six readings in a row at 90% or more (${C.clean && C.clean.completed_at ? hhmm(Date.parse(C.clean.completed_at) + 300000) + '–' : 'up to '}${tsHHMM(C.closed)}).` : `Closed at ${tsHHMM(C.closed)}${C.partial ? ` with ${C.partial.remaining} strings still below baseline` : ''}.`;
  $('caseNote').textContent = note;
  $('replayBtn').hidden = !(dr && dr.status === 'completed');
}

function paintVerify() {
  const s = stepNow(), ts = targetsNow();
  let n = 0, note = '';
  if (s === 7 || C.recovered) { n = RECOVER_N; note = '6 / 6 · verified'; }
  else if (s >= 5) { const runs = ts.map((id) => (strRow(id) || {}).recovery_run).filter((x) => x != null); n = runs.length ? Math.min(RECOVER_N, Math.min(...runs)) : 0; note = `${n} / ${RECOVER_N} · needs 6 at ≥90`; }
  else note = s ? `0 / 6 · starts after the ${(flags(C).fixName || 'fix').toLowerCase()}` : '—';
  if (C.partial && !C.recovered) note = `${C.partial.recovered} of ${C.partial.recovered + C.partial.remaining} strings recovered · ${C.partial.remaining} still low`;
  [...$('vDots').children].forEach((d, i) => d.classList.toggle('on', i < n));
  $('vNote').textContent = note;
  $('chSub').textContent = ts.length ? ts.length === 1 ? `string ${ts[0]}` : `lowest of the ${ts.length === 6 ? 'six' : ts.length} strings` : 'nothing below baseline';
}

/* tick meter: 46 ticks filled to the share of capacity; the last 8 filled ones fade to orange */
const TICKS = 46;
$('meter').innerHTML = '<i></i>'.repeat(TICKS);
function paintPower() {
  const rt = store.realtime || {}, met = store.meter || {}, pl = store.plant || {}, capk = pl.capacity_kwp || 2756;
  const p = rt.ac_power_kw, share = p == null ? 0 : Math.max(0, Math.min(1, p / capk)), k = Math.round(share * TICKS);
  $('pwKw').textContent = fmt(p, 0); $('pwPct').textContent = p == null ? '' : `${Math.round(share * 100)}% of capacity`;
  [...$('meter').children].forEach((t, i) => {
    if (i >= k) { t.style.background = ''; return; }
    t.style.background = '#c6ef7a';
  });
  $('pwGrid').textContent = met.active_power_kw == null ? '—' : `${fmt(met.active_power_kw, 0)} kW`;
  $('pwE').textContent = rt.energy_today_kwh == null ? '—' : `${fmt(rt.energy_today_kwh, 0)} kWh`;
  $('pwRev').textContent = cur(rt.revenue_today);
}
function mix(a, b, f) { const h = (s, i) => parseInt(s.slice(i, i + 2), 16), c = [1, 3, 5].map((i) => Math.round(h(a, i) + (h(b, i) - h(a, i)) * f)); return `rgb(${c.join(',')})`; }

/* ---------------- baseline-ratio chart (one line: the lowest of the case strings) ---------------- */
let chartSeq = 0, chartData = null;
async function loadChart() {
  const ms = clock.nowMs(), ts = targetsNow();
  if (ms == null) return;
  const my = ++chartSeq, end = Math.floor(ms / 300000) * 300000, start = Math.max(dayStartMs(ms) + 6 * 3600000, end - 2 * 3600000);
  if (!ts.length) { chartData = { start, end, pts: [] }; drawChart(); return; }
  try {
    // one request per string: the platform returns at most 48 points per request
    const res = await Promise.all(ts.map((id) => get('/history', { ids: id, metrics: 'baseline_ratio', start_time: isoLocal(start), end_time: isoLocal(end), interval: '5m' }).catch(() => null)));
    if (my !== chartSeq) return;
    const by = new Map();
    for (const d of res) for (const s of (d && d.series) || []) for (const [t, v] of s.points || []) {
      if (v == null) continue; const k = Date.parse(t); by.set(k, Math.min(by.has(k) ? by.get(k) : Infinity, v));
    }
    chartData = { start, end, pts: [...by.entries()].filter(([t]) => t <= ms).sort((a, b) => a[0] - b[0]) };
  } catch (e) { chartData = { start, end, pts: [], err: e.message }; }
  drawChart();
}
function drawChart() {
  const host = $('chart'), W = host.clientWidth || 400, H = host.clientHeight || 150;
  if (!chartData) { host.innerHTML = '<div class="empty">Loading…</div>'; return; }
  const { start, end, pts } = chartData, x1 = end + 2700000;       // 45 min of "later today" after now
  const L = 30, R = 8, T = 10, B = 18, y0 = 0.7, y1 = 1.06;
  const X = (t) => L + (t - start) / (x1 - start) * (W - L - R), Y = (v) => T + (1 - (Math.max(y0, Math.min(y1, v)) - y0) / (y1 - y0)) * (H - T - B);
  let g = `<rect x="${X(end)}" y="${T}" width="${X(x1) - X(end)}" height="${H - T - B}" fill="rgba(255,255,255,.035)"/>`;
  g += `<text x="${X(x1) - 4}" y="${T + 13}" text-anchor="end" font-size="12" fill="#6d7d74">later today</text>`;
  for (const [v, c, lab] of [[1, 'rgba(255,255,255,.18)', '100%'], [RECOVER_AT, '#3ccf6e', '90% recovered'], [OPEN_AT, '#f4b223', '85% case opens']]) {
    g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="${c}" stroke-dasharray="${v === 1 ? '0' : '4 4'}" stroke-width="1" opacity="${v === 1 ? 1 : .7}"/>`;
    g += `<text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end" font-size="11.5" fill="#9aaba1">${Math.round(v * 100)}</text>`;
  }
  // hour ticks
  for (let t = Math.ceil(start / 3600000) * 3600000; t <= x1; t += 3600000) g += `<text x="${X(t)}" y="${H - 4}" text-anchor="middle" font-size="11.5" fill="#6d7d74">${hhmm(t)}</text>`;
  // moments of the case
  const marks = [[C.drone && C.drone.started_at, 'drone', 'end'], [C.clean && C.clean.completed_at, 'cleaned', 'start']];
  for (const [iso, lab, an] of marks) if (iso) { const t = Date.parse(iso); if (t >= start && t <= end) g += `<line x1="${X(t)}" x2="${X(t)}" y1="${T}" y2="${H - B}" stroke="#7cc4ff" stroke-width="1" opacity=".55"/><text x="${X(t) + (an === 'end' ? -4 : 4)}" y="${H - B - 5}" text-anchor="${an}" font-size="11.5" fill="#7cc4ff">${lab}</text>`; }
  if (pts.length > 1) {
    const d = pts.map(([t, v], i) => `${i ? 'L' : 'M'}${X(t).toFixed(1)},${Y(v).toFixed(1)}`).join('');
    const lastV = pts[pts.length - 1][1], col = lastV >= RECOVER_AT ? '#3ccf6e' : lastV < OPEN_AT ? '#f4b223' : '#eaf1ec';
    g += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2.2" stroke-linejoin="round"/>`;
    const [lt, lv] = pts[pts.length - 1];
    g += `<circle cx="${X(lt)}" cy="${Y(lv)}" r="4" fill="${col}" stroke="#0b120e" stroke-width="2"/>`;
  } else g += `<text x="${(L + X(end)) / 2}" y="${H / 2}" text-anchor="middle" font-size="13" fill="#9aaba1">${chartData.err ? 'History unavailable' : targetsNow().length ? 'Waiting for data…' : 'Nothing below baseline'}</text>`;
  g += `<line x1="${X(end)}" x2="${X(end)}" y1="${T}" y2="${H - B}" stroke="#eaf1ec" stroke-width="1" opacity=".35"/><text x="${X(end)}" y="${T - 1}" text-anchor="middle" font-size="11" fill="#9aaba1">now</text>`;
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${g}</svg>`;
}

/* ---------------- drone card: live while it flies, replay afterwards (simulated view, no real footage) ---------------- */
const DV = { mode: 'rgb', replay: false, p: 0, playing: false, t0: 0, closedLive: null };
const REPLAY_MS = 14000;   // a 6-minute flight replays in 14 s
function rnd(seed) { let x = seed >>> 0; return () => { x = (x * 1664525 + 1013904223) >>> 0; return x / 4294967296; }; }
function drawView(p, scanned, dusty, mode) {
  const cv = $('dCan'), g = cv.getContext('2d'), W = cv.width, H = cv.height, ir = mode === 'ir', r = rnd(7);
  // ground
  g.fillStyle = ir ? '#3a2347' : '#7a6a4a'; g.fillRect(0, 0, W, H);
  for (let i = 0; i < 900; i++) { g.fillStyle = ir ? `rgba(${70 + r() * 30},${40 + r() * 20},${90 + r() * 30},.5)` : `rgba(${90 + r() * 60},${100 + r() * 50},${50 + r() * 30},.45)`; g.fillRect(r() * W, r() * H, 2 + r() * 5, 2 + r() * 4); }
  // 4 rows of 3 strings: left half = the six case strings (PV07–PV12), right half = reference strings
  const rows = [[40, 70], [40, 190], [330, 70], [330, 190]];
  rows.forEach(([x0, y0], ri) => {
    const target = ri < 2;
    for (let k = 0; k < 3; k++) {
      const si = ri * 3 + k, sx = x0 + k * 92;
      for (let c = 0; c < 6; c++) for (let rr = 0; rr < 2; rr++) {
        const x = sx + c * 14.5, y = y0 + rr * 34;
        let col;
        if (ir) col = target && dusty ? `hsl(${22 + r() * 6},90%,${55 + r() * 6}%)` : `hsl(${330 + r() * 8},55%,${42 + r() * 5}%)`;
        else col = target && dusty ? `hsl(${32 + r() * 6},${14 + r() * 6}%,${36 + r() * 6}%)` : `hsl(${220 + r() * 6},${45 + r() * 8}%,${24 + r() * 5}%)`;
        g.fillStyle = col; g.fillRect(x, y, 13, 32);
        g.strokeStyle = ir ? 'rgba(0,0,0,.35)' : 'rgba(200,210,230,.35)'; g.lineWidth = 1; g.strokeRect(x + .5, y + .5, 12, 31);
      }
      if (target) {   // scanned strings get a tick
        const done = scanned > si;
        g.strokeStyle = done ? '#7cc4ff' : 'rgba(255,255,255,.18)'; g.lineWidth = done ? 2 : 1; g.strokeRect(sx - 3, y0 - 3, 92, 74);
        g.fillStyle = 'rgba(0,0,0,.7)'; g.fillRect(sx - 3, y0 + 74, 62, 24); g.fillStyle = done ? '#7cc4ff' : '#eaf1ec'; g.font = '700 18px Inter,sans-serif';
        g.fillText(`PV${String(7 + si).padStart(2, '0')}`, sx + 3, y0 + 92);
      }
    }
  });
  g.setLineDash([6, 4]); g.strokeStyle = '#f4b223'; g.lineWidth = 2; g.strokeRect(30, 58, 286, 216); g.strokeStyle = 'rgba(255,255,255,.6)'; g.lineWidth = 1.2; g.strokeRect(320, 58, 286, 216); g.setLineDash([]);
  g.font = '700 18px Inter,sans-serif'; g.fillStyle = 'rgba(0,0,0,.7)'; g.fillRect(30, 24, 126, 28); g.fillRect(320, 24, 160, 28);
  g.fillStyle = '#f4b223'; g.fillText('Case strings', 38, 45); g.fillStyle = '#eaf1ec'; g.fillText('Reference strings', 328, 45);
  // camera footprint sweeping the case strings
  if (p < 1) { const fx = 30 + (p * 6 % 3) / 3 * 286 * 0.98, fy = p < 0.5 ? 58 : 166; g.strokeStyle = '#c6ef7a'; g.lineWidth = 2; g.strokeRect(fx, fy, 100, 108); g.fillStyle = 'rgba(198,239,122,.08)'; g.fillRect(fx, fy, 100, 108); }
  // HUD
  g.fillStyle = 'rgba(0,0,0,.7)'; g.fillRect(10, H - 40, 400, 30); g.fillStyle = '#c6ef7a'; g.font = '700 17px Inter,sans-serif';
  g.fillText(`${DV.replay ? 'REPLAY' : '● LIVE'} · SIMULATED · ALT 30 m · ${ir ? 'THERMAL' : 'RGB'}`, 20, H - 19);
}
function paintDrone() {
  const dr = C.drone, box = $('drone'), ms = clock.nowMs();
  const flying = dr && dr.status !== 'completed' && dr.status !== 'failed' && DV.closedLive !== dr.task_id;
  const on = !!dr && (DV.replay || flying);
  box.classList.toggle('on', on); box.classList.toggle('live', !DV.replay);
  if (!on) return;
  const a = Date.parse(dr.started_at || dr.at), b = Date.parse(dr.eta || dr.completed_at);
  if (!DV.replay) DV.p = ms == null || !(b > a) ? 0 : Math.max(0, Math.min(0.99, (ms - a) / (b - a)));
  else if (DV.playing) { DV.p = Math.min(1, (performance.now() - DV.t0) / REPLAY_MS); if (DV.p >= 1) DV.playing = false; }
  const p = DV.p, tg = (dr.targets || []).map(normId), q = p * tg.length, done = p >= 1 && dr.status === 'completed';
  $('dMode').textContent = DV.replay ? 'DRONE REPLAY' : 'LIVE INSPECTION';
  $('dTask').textContent = `${dr.task_id} · ${dr.asset_id}`;
  $('dTitle').textContent = targetLabel(tg);
  $('dSub').textContent = `Flight ${tsHHMM(dr.started_at || dr.at)} → ${tsHHMM(dr.eta || dr.completed_at)} · ${NAME(dr.created_by || 'ops')}`;
  $('dT').textContent = hhmm(a + p * (b - a));
  $('dPlay').textContent = DV.playing ? '❚❚' : p >= 1 ? '↻' : '▶';
  if (document.activeElement !== $('dSeek')) $('dSeek').value = String(Math.round(p * 1000));
  $('dRows').innerHTML = tg.map((id, i) => { const f = Math.max(0, Math.min(1, q - i)); return `<div class="row"><b>${esc(id)}</b><i><em style="width:${Math.round(f * 100)}%"></em></i><span>${f >= 1 ? 'scanned' : f > 0 ? 'scanning' : 'queued'}</span></div>`; }).join('');
  const re = dr.result || {};
  $('dRes').innerHTML = done ? `<div>Finding<b style="color:var(--warn)">${esc(FINDING[re.finding] || cap(re.finding || '—'))}</b></div><div>Covered<b>${pct(re.coverage)}</b></div><div>Hotspots<b>${re.hotspots ?? '—'}</b></div><div>Cracks<b>${re.cracks ? 'Yes' : 'None'}</b></div>`
    : `<div style="grid-column:1/-1">Result appears at ${esc(tsHHMM(dr.eta || dr.completed_at))}, when the drone lands.</div>`;
  // the view: dust shows once a string has been scanned (and in the replay it was found at landing)
  drawView(p, Math.floor(q + 1e-6), re.finding === 'soiling' || !done ? q > 0 : false, DV.mode);
}
$('dSeg').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; DV.mode = b.dataset.v; [...$('dSeg').children].forEach((x) => x.setAttribute('aria-pressed', String(x === b))); paintDrone(); });
$('replayBtn').addEventListener('click', () => { DV.replay = true; DV.p = 0; DV.playing = true; DV.t0 = performance.now(); paintDrone(); });
$('dPlay').addEventListener('click', () => { if (DV.playing) DV.playing = false; else { if (DV.p >= 1) DV.p = 0; DV.playing = true; DV.t0 = performance.now() - DV.p * REPLAY_MS; } paintDrone(); });
$('dSeek').addEventListener('input', (e) => { DV.playing = false; DV.p = Number(e.target.value) / 1000; paintDrone(); });
$('dClose').addEventListener('click', () => { if (DV.replay) { DV.replay = false; DV.playing = false; } else if (C.drone) DV.closedLive = C.drone.task_id; paintDrone(); });
(function loop() { if (DV.playing) paintDrone(); requestAnimationFrame(loop); })();

/* ---------------- agents view: its own screen, like Helio's Agents tab ---------------- */
const initials = (k) => (AGENT_META[k] ? AGENT_META[k].ini : '?');
let VIEW = 'farm', sel = 'all', seen = 0;
const mine = [];                        // questions typed here, so they show in the conversation
function setView(v) {
  VIEW = v; $('agentsView').hidden = v !== 'agents'; $('map').hidden = v === 'agents'; document.querySelector('.left').hidden = v === 'agents';
  $('tFarm').setAttribute('aria-selected', String(v === 'farm')); $('tAgents').setAttribute('aria-selected', String(v === 'agents'));
  if (v === 'agents') seen = msgs.length;
  else if (map3d && map3d.resume) map3d.resume();
  paintAgents();
}
$('tFarm').addEventListener('click', () => setView('farm'));
$('tAgents').addEventListener('click', () => setView('agents'));
function pillOf(k) { const st = agentStatus[k] || 'idle'; return [st, 'pill ' + (st === 'idle' ? '' : st === 'waiting' ? 'warn' : 'info')]; }
function paintAgents() {
  const unread = Math.max(0, msgs.length - seen);
  $('tBadge').hidden = VIEW === 'agents' || !unread; $('tBadge').textContent = unread > 99 ? '99+' : unread;
  if (VIEW !== 'agents') return;
  seen = msgs.length;
  const lastOf = (k) => { for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].k === k) return msgs[i]; return null; };
  const card = (k) => {
    const m = AGENT_META[k], l = lastOf(k), [st, cls] = pillOf(k);
    return `<button class="acard${sel === k ? ' on' : ''}" data-k="${k}"><span class="av" style="background:${m.color}">${esc(m.ini)}</span><span class="t"><b>${esc(m.name)}</b><small>${esc(m.role)}</small>${l ? `<p>${esc(tsHHMM(l.time))} · ${esc(l.text)}</p>` : ''}</span><span class="${cls}">${esc(st)}</span></button>`;
  };
  const all = `<button class="acard${sel === 'all' ? ' on' : ''}" data-k="all"><span class="av" style="background:var(--lime)">✦</span><span class="t"><b>Team feed</b><small>All three agents, newest last</small></span></button>`;
  $('aList').innerHTML = all + ['pe', 'ops', 'mgr'].map(card).join('');
  const k = sel === 'all' ? 'mgr' : sel, meta = AGENT_META[k];
  $('cAv').textContent = sel === 'all' ? '✦' : meta.ini; $('cAv').style.background = sel === 'all' ? 'var(--lime)' : meta.color;
  $('cName').textContent = sel === 'all' ? 'Team feed' : meta.name;
  $('cRole').textContent = sel === 'all' ? 'Everything the agents said today · questions go to the Farm Manager' : meta.role;
  $('cSt').hidden = sel === 'all'; if (sel !== 'all') { const [st, cls] = pillOf(sel); $('cSt').textContent = st; $('cSt').className = cls; }
  $('q').placeholder = `Ask the ${meta.name}…`;
  const list = [...msgs.map((x) => ({ ...x, me: false })), ...mine.filter((x) => sel === 'all' || x.k === sel).map((x) => ({ ...x, me: true }))]
    .filter((x) => x.me || sel === 'all' || x.k === sel).sort((a, b) => Date.parse(a.time) - Date.parse(b.time));
  const f = $('feed'), atEnd = f.scrollHeight - f.scrollTop - f.clientHeight < 40;
  f.innerHTML = list.map((x) => x.me
    ? `<div class="fm me"><span class="av" style="background:var(--g3);color:var(--ink)">You</span><div class="bd"><div class="hd">You → ${esc(AGENT_META[x.k].name)} · ${esc(tsHHMM(x.time))}</div><div class="tx">${esc(x.text)}</div></div></div>`
    : `<div class="fm"><span class="av" style="background:${AGENT_META[x.k].color}">${esc(initials(x.k))}</span><div class="bd"><div class="hd"><em style="color:${AGENT_META[x.k].color}">${esc(AGENT_META[x.k].name)}</em> · ${esc(tsHHMM(x.time))}</div><div class="tx">${esc(x.text)}</div>${x.ref ? `<div class="rf">${esc(x.ref)}</div>` : ''}</div></div>`).join('') || '<div class="empty">No messages yet. The agents post here as they work.</div>';
  if (atEnd || f.dataset.k !== sel) f.scrollTop = f.scrollHeight;
  f.dataset.k = sel;
}
$('aList').addEventListener('click', (e) => { const b = e.target.closest('[data-k]'); if (b) { sel = b.dataset.k; paintAgents(); } });
const chatUrl = (k) => `/agent/chat/${k}/messages`;
async function chatJson(url, opt) {
  const res = await fetch(url, { cache: 'no-store', headers: { Accept: 'application/json', ...(opt && opt.body ? { 'Content-Type': 'application/json' } : {}) }, ...opt });
  let body = null; try { body = await res.json(); } catch (e) { /* empty */ }
  if (!res.ok) { const d = body && (body.detail && (body.detail.message || body.detail) || body.error && body.error.message); throw new Error(typeof d === 'string' ? d : `HTTP ${res.status}`); }
  return body;
}
$('ask').addEventListener('submit', async (e) => {
  e.preventDefault(); const q = $('q').value.trim(); if (!q) return;
  const k = sel === 'all' ? 'mgr' : sel, name = AGENT_META[k].name, CHAT = chatUrl(k);
  const r = $('reply'); r.style.display = 'block';
  if (REPLAY) { r.textContent = 'Replay: questions need the live backend and the agents.'; return; }
  mine.push({ k, text: q, time: isoLocal(clock.nowMs() || Date.now()) }); $('q').value = ''; paintAgents();
  r.textContent = `Sending to the ${name}…`;
  try {
    const page = await chatJson(`${CHAT}?limit=1`);
    const sent = await chatJson(CHAT, { method: 'POST', body: JSON.stringify({ client_message_id: `cc-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, context_epoch: page.context_epoch, text: q }) });
    r.textContent = `The ${name} is thinking…`;
    for (const until = Date.now() + 180000; Date.now() < until;) {
      await new Promise((ok) => setTimeout(ok, 1500));
      const t = ((await chatJson(`${CHAT}?message_ids=${encodeURIComponent(sent.message_id)}`)).turns || [])[0];
      if (t && t.reply) { say(k, t.reply.text, t.reply.farm_time || isoLocal(clock.nowMs() || Date.now()), 'Reply to you'); r.style.display = 'none'; paintSoon(); return; }
      if (t && t.task && ['blocked', 'cancelled'].includes(t.task.state)) { r.textContent = `No reply: ${t.task.state}.`; return; }
    }
    r.textContent = 'No reply yet. It will show here when it comes.';
  } catch (err) { r.textContent = /404|502|HTTP 5/.test(err.message) ? 'The agents are not connected (agents backend not reachable).' : `Not sent: ${err.message}`; }
});

/* ---------------- 3D map ---------------- */
let map3d = null, pickedInv = null;
const D = { ratios: Array.from({ length: 12 }, () => Array(18).fill(1)), invp: Array(12).fill(0), invst: Array(12).fill(512), inv: Array.from({ length: 12 }, () => ({ t: 40 })), grid: [0], ess: { p: 0, soc: 50 }, droneTargets: [], droneLabel: '' };
function fillD() {
  for (let i = 1; i <= N_INV; i++) {
    const id = invId(i), list = store.strings[id] || [], d = store.inverters[id] || {}, st = invState(d);
    D.ratios[i - 1] = Array.from({ length: N_STR }, (_, j) => { const s = list.find((x) => x.string_id === strId(i, j + 1)); return !s || s.status === 'no_data' ? null : stringRatio(s); });
    D.invp[i - 1] = d.ac_power_kw || 0;
    D.invst[i - 1] = { grid_connected: 512, limited: 513, derating: 514, comm_lost: 45056, no_irradiance: 40960, fault: 768 }[st] || 512;
    D.inv[i - 1] = { t: d.internal_temp_c || 40 };
  }
  D.grid = [store.meter && store.meter.active_power_kw != null ? store.meter.active_power_kw : 0];
  const e = store.ess || {};
  D.ess = { p: e.power_kw || 0, soc: e.soc != null ? e.soc * (e.soc <= 1 ? 100 : 1) : 0 };
  const dr = C.drone && C.drone.status !== 'completed' && C.drone.status !== 'failed' ? C.drone : null;
  D.droneTargets = dr ? (dr.targets || []).map(normId).map(parseStr).filter((p) => p && !p.m).map((p) => (p.inv - 1) * 18 + p.pv - 1) : [];
  D.droneLabel = dr ? `Drone ${dr.asset_id} · ${dr.task_id}` : '';
  const em = store.emi || {}; D.emi = { irr: em.irradiance_w_m2, ws: em.wind_speed_m_s, wd: em.wind_direction_deg };
}
function paintMap() {
  if (!map3d && Object.keys(store.strings).length) {
    fillD();
    try { map3d = init3d($('map'), D, { tip: $('mtip'), onSelect }); }
    catch (e) { $('map').insertAdjacentHTML('beforeend', `<p class="empty" style="position:absolute;top:120px;left:22px">3D view unavailable: ${esc(e.message)}</p>`); }
  }
  if (!map3d) return;
  fillD(); map3d.refresh(true);
}
function onSelect(info) { pickedInv = info && (info.type === 'string' || info.type === 'inverter') ? info.b + 1 : null; paintLeft(); }
const dolly = (f) => { if (!map3d) return; const { cam, ctl } = map3d; ctl.autoRotate = false; const o = cam.position.clone().sub(ctl.target).multiplyScalar(f); const L = o.length(); if (L < ctl.minDistance || L > ctl.maxDistance) return; cam.position.copy(ctl.target).add(o); };
$('zIn').addEventListener('click', () => dolly(0.8));
$('zOut').addEventListener('click', () => dolly(1.25));
$('zIssue').addEventListener('click', () => map3d && map3d.focus('issue'));
$('zAll').addEventListener('click', () => { if (map3d) { map3d.clear(); map3d.focus('all'); } });

/* ---------------- wiring ---------------- */
let raf = 0;
function paint() { raf = 0; paintHeader(); paintLeft(); paintDrone(); paintAgents(); paintMap(); }
function paintSoon() { if (!raf) raf = requestAnimationFrame(paint); }
for (const k of ['telemetry', 'plant', 'assets', 'strings', 'approvals', 'alarms', 'weather']) bus.on('store:' + k, paintSoon);
bus.on('sse:state', paintSoon);
let chartTimer = null;
const chartSoon = () => { clearTimeout(chartTimer); chartTimer = setTimeout(loadChart, 300); };
bus.on('tick', chartSoon); bus.on('data:rewritten', chartSoon);
for (const t of ['anomaly.detected', 'task.completed']) bus.on('ev:' + t, chartSoon);
setInterval(paintDrone, 1000);
addEventListener('resize', () => drawChart());

clock.start();
connectEvents();
startStore();
const waitClock = setInterval(() => { if (clock.ready) { clearInterval(waitClock); loadChart(); paintSoon(); } }, 300);
// the chart follows the clock even without ticks (e.g. offline replay that only moves with the 3D farm)
let lastChartMin = null;
setInterval(() => { const ms = clock.nowMs(); if (ms == null) return; const m = Math.floor(ms / 300000); if (m !== lastChartMin) { lastChartMin = m; loadChart(); } }, 2000);
window.__dash = { store, C, get map() { return map3d; } };
// the day's backlog arrives at once on connect: count only what comes after
setTimeout(() => { seen = msgs.length; paintAgents(); }, 5000);
