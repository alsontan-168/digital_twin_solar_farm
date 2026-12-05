// Helio · Storylines: a story is told over the live 3D farm, and the farm is the stage. The page keeps out of its way:
// a slim bar on top, one short introduction, and while a story plays, one caption at a time (what is happening, in
// plain words) with the agent who is speaking beside it, then a card with what it achieved. The full agent log is one
// click away. A story plays its recorded run (helio/src/replays, exported from the agents' database and rewritten in
// plain language by scripts/humanize_replay.py) into the farm; the rain case uses its own recorded investigation. "Play all stories"
// plays the three back to back in under three minutes. The farm page's own controls are hidden meanwhile.
// The "Live farm" menu drives the platform clock, and "Restart from 09:45" asks the demo supervisor (behind the
// gateway's /demo/*) to rewind the farm and the agents.
import CSS from './stories.css';
import {evidenceFigure} from './story-evidence.js';
import RAIN from './replays/rain-2026-12-05.json';
import DUST from './replays/dust-2026-12-05.json';
import CRACK from './replays/cracked-panel-2026-12-05.json';
import {STORIES, STORY_ORDER, incidentFor, stepsReached, replayPlan, replayChat, replayActivity, chapterAt} from './story.js';
import {clay} from './avatar.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const NAMES = {pe: 'Platform Engineer', ops: 'Field Ops Manager', mgr: 'Farm Manager', vendor: 'Vendor'};
const SHORT = {pe: 'PE', ops: 'OPS', mgr: 'FM', vendor: 'V'};
// the same faces and colours as the Agents tab
const COLORS = {pe: '#1aa3c4', ops: '#f08a24', mgr: '#7c5ce0', vendor: '#8a94a3'};
const FACES = Object.fromEntries(['pe', 'ops', 'mgr'].map((k) => [k, clay(k)]));
const KIND = {decision: 'Decision', observation: 'Finding', note: 'Note', action: 'Action', handoff: 'Hands over', approval: 'Approval', result: 'On site'};
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const START = 'main-0945';
const RECORDINGS = {dust: DUST, crack: CRACK, rain: RAIN};
const TRANSITION_MS = 3000;
const PLANS = {
  dust: replayPlan(DUST.events),
  crack: replayPlan(CRACK.events),
  rain: replayPlan(RAIN.events, STORIES.rain.pace),
};
/** How long "Play all stories" takes, in seconds, with the pauses between stories. */
export const demoSeconds = Math.ceil((STORY_ORDER.reduce((total, id) => total + PLANS[id].at(-1).at, 0)
  + (STORY_ORDER.length - 1) * TRANSITION_MS) / 1000);
// what the farm page hides while a story is on: its clock bar, agent card, operator panel, hints and event toasts
const FARM_CSS = 'body.story #ctrl,body.story #speeds,body.story #card,body.story #opPanel,body.story #hint,body.story #toasts,body.story #tip{display:none!important}';
const S = {mounted: false, id: 'dust', timer: null, ping: null, ready: false, pending: null, playback: null, incidents: [], feed: [], demo: undefined,
  menu: false, confirm: false, busy: false, chat: window.matchMedia('(min-width: 1001px)').matches};
// the story playing now: its plan, how many steps have been shown, when it started, its chapter and what follows it
let R = null;

async function get(path) {
  try { const r = await fetch(path, {cache: 'no-store'}); return r.ok ? await r.json() : null; } catch { return null; }
}
async function post(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message || `HTTP ${r.status}`);
  return r.json().catch(() => null);
}
// the platform's times are local farm time (+08:00): read them as written
function farmTime(t) {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(t || '');
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} · ${m[4]}:${m[5]}` : '—';
}
const clock = (t) => (/T(\d\d:\d\d)/.exec(t || '') || [])[1] || '';
const farmWin = () => $('tfarm')?.contentWindow;
const toFarm = (msg) => { try { farmWin()?.postMessage({type: 'vsf:replay', ...msg}, location.origin); } catch { /* farm not loaded */ } };
const avatar = (agent) => `<span class="st-av" data-agent="${esc(agent)}" style="--ac:${COLORS[agent] || '#8a94a3'}" aria-hidden="true">${FACES[agent] || esc(SHORT[agent] || '·')}</span>`;
const seconds = (plan) => Math.ceil(plan.at(-1).at / 1000);

/* ---------- the farm page: hide its own controls while a story is on, and wait until it can take a replay ---------- */
function farmStage(on) {
  const f = $('tfarm');
  if (!f) return;
  if (!f.dataset.storyHook) { f.dataset.storyHook = '1'; f.addEventListener('load', () => farmStage(document.body.dataset.tab === 'story')); }
  try {
    const doc = f.contentDocument;
    if (!doc?.body) return;
    if (!doc.getElementById('helioStory')) { const st = doc.createElement('style'); st.id = 'helioStory'; st.textContent = FARM_CSS; doc.head.append(st); }
    doc.body.classList.toggle('story', on);
  } catch { /* not loaded yet */ }
}
function pingFarm() {
  clearInterval(S.ping);
  if (S.ready) return;
  toFarm({action: 'hello'});
  S.ping = setInterval(() => { if (S.ready || document.body.dataset.tab !== 'story') clearInterval(S.ping); else toFarm({action: 'hello'}); }, 400);
}

/* ---------- live data ---------- */
async function refresh() {
  if (R) return; // a story owns the page while it plays
  const [health, inc, feed, demo] = await Promise.all([get('/health'), get('/api/v1/incidents'), get('/agent/feed?limit=200'), get('/demo/state')]);
  if (R) return;
  if (health?.playback) S.playback = health.playback;
  if (inc?.data) S.incidents = inc.data.items || [];
  if (feed) S.feed = Array.isArray(feed) ? feed : feed.items || [];
  if (!S.busy) S.demo = demo;
  render();
}

/* ---------- playing a story ---------- */
const shownEvents = () => (R?.rec ? R.plan.slice(0, R.sent).map((p) => p.ev) : []);
function playReplay(onFinish) {
  const rec = RECORDINGS[S.id];
  if (rec && !S.ready) { S.pending = () => playReplay(onFinish); render(); return; } // starts when the farm says it is ready
  S.pending = null;
  stopReplay({quiet: true});
  S.menu = false; S.confirm = false;
  const speed = Number(window.__replaySpeed) || 1;
  R = {rec, plan: PLANS[S.id], sent: 0, t0: performance.now(), speed, done: false, tick: null, chapter: -1, onFinish};
  if (rec) toFarm({action: 'start'});
  step();
}
/** Plays every story in order, one after the other. `selectStory` opens a story in Helio. */
export function playAllStories(selectStory) {
  const play = (index) => {
    selectStory(STORY_ORDER[index]);
    playReplay(index + 1 < STORY_ORDER.length ? () => play(index + 1) : undefined);
  };
  play(0);
}
function step() {
  if (!R) return;
  const elapsed = (performance.now() - R.t0) * R.speed;
  let moved = false;
  while (R.sent < R.plan.length && R.plan[R.sent].at <= elapsed) {
    if (R.rec) toFarm({action: 'event', ev: R.plan[R.sent].ev});
    R.sent += 1; moved = true;
  }
  const story = STORIES[S.id];
  if (moved) {
    const at = R.rec ? chapterAt(story, shownEvents()) : Math.min(R.sent - 1, story.phases.length - 1);
    if (at !== R.chapter) {
      R.chapter = at;
      const cam = story.chapters?.[at]?.camera;
      if (cam) toFarm({action: 'focus', on: cam});
    }
  }
  if (R.sent >= R.plan.length) R.done = true;
  if (moved || R.done) render();
  if (!R.done) R.tick = setTimeout(step, 80);
  else if (R.onFinish) R.tick = setTimeout(R.onFinish, TRANSITION_MS / R.speed);
}
function stopReplay({quiet = false} = {}) {
  if (!R) return;
  if (R.rec) toFarm({action: 'stop'});
  clearTimeout(R.tick); R = null;
  if (!quiet) { render(); refresh(); }
}
/** Helio calls this when another tab is opened: a story only plays while it is on screen. */
export function leaveStory() {
  stopReplay({quiet: true});
  S.pending = null;
  clearInterval(S.timer); clearInterval(S.ping);
  farmStage(false);
}

/* ---------- view: the bar ---------- */
function dots(story) {
  const parts = story.chapters || story.phases;
  if (!R || !parts) return '';
  return `<span class="st-dots" id="stDots" aria-label="${Math.max(R.chapter, 0) + 1} of ${parts.length}">${parts.map((c, i) =>
    `<i data-state="${R.done || i < R.chapter ? 'done' : i === R.chapter ? 'now' : 'todo'}" title="${esc(c.title)}"></i>`).join('')}</span>`;
}
function bar(story) {
  const shown = shownEvents();
  const time = R?.rec ? (shown.length ? shown.at(-1).time : R.rec.events[0].time) : S.playback?.time;
  const running = !R && S.playback && !S.playback.paused;
  const mode = R?.rec ? 'recorded run' : S.playback ? (running ? `live · ${esc(S.playback.speed)}×` : 'live · paused') : 'offline';
  let ctl = '';
  if (R) {
    ctl = `${R.rec ? `<button type="button" class="st-btn" data-k="chat">${S.chat ? 'Hide chat' : 'Show chat'}</button>` : ''}
      <button type="button" class="st-btn" data-k="stop">${story.phases ? 'Back to story' : 'Back to live'}</button>`;
  } else if (story.steps.length) {
    ctl = `<button type="button" class="st-btn" data-k="menu" aria-expanded="${S.menu}">Live farm</button>`;
  }
  const progress = R ? Math.round((R.sent / R.plan.length) * 100) : 0;
  return `<header class="st-bar"><span class="st-tag">${esc(story.tag)}</span><b class="st-name">${esc(story.title)}</b>
    ${story.steps.length ? `<span class="st-farm" id="stFarm"><span class="st-dot" data-on="${Boolean(R && !R.done) || Boolean(running)}"></span><b>${esc(farmTime(time))}</b><small>${mode}</small></span>` : ''}
    ${dots(story)}<span class="st-ctl">${ctl}</span>${R ? `<i class="st-progress" style="--p:${progress}%"></i>` : ''}</header>`;
}

/* ---------- view: the live farm menu ---------- */
const hasStart = (d) => (d?.checkpoints || []).some((c) => c.name === START);
function demoNote() {
  const d = S.demo;
  if (d === null) return '<p class="st-note">Restart needs the demo supervisor behind the gateway (<code>node scripts/demo-control.mjs</code>). Play and Pause still work.</p>';
  if (!d) return '';
  if (d.status === 'rewinding') return '<p class="st-note busy">Rewinding the live farm and the agents to 09:45… The page reloads when they are back.</p>';
  if (d.status === 'failed') return `<p class="st-note bad">The rewind failed: ${esc(d.error)}</p>`;
  if (!hasStart(d)) return `<p class="st-note">There is no 09:45 checkpoint (<code>${START}</code>) in the supervisor's checkpoint folder, so Restart is off.</p>`;
  return '';
}
function menu() {
  if (!S.menu || R) return '';
  const p = S.playback, running = p && !p.paused, d = S.demo;
  const canRestart = d && d.status !== 'rewinding' && hasStart(d) && !S.busy;
  const confirm = S.confirm ? `<div class="st-confirm" id="stConfirm" role="alertdialog" aria-label="Restart the farm">
      <p><b>Restart the whole farm at 5 Dec 09:45?</b> This discards live progress, chats and incidents since 09:45 for everyone watching.</p>
      <div class="st-row"><button type="button" class="st-btn pri" data-k="rewind-yes">Restart the farm</button><button type="button" class="st-btn" data-k="rewind-no">Cancel</button></div></div>` : '';
  return `<section class="st-glass st-menu" id="stMenu" aria-label="Live farm">
    <p class="st-menu-head">The live farm is at <b>${esc(farmTime(p?.time))}</b>, ${p ? (running ? `playing at ${esc(p.speed)}×` : 'paused') : 'offline'}.</p>
    <div class="st-row">${running ? '<button type="button" class="st-btn" data-k="pause">Pause</button>'
      : '<button type="button" class="st-btn" data-k="play4">Play 4×</button><button type="button" class="st-btn" data-k="play30" title="The clock waits while an agent thinks">Play 30×</button>'}
      <button type="button" class="st-btn" data-k="restart" ${canRestart ? '' : 'disabled'}>Restart from 09:45</button></div>
    ${demoNote()}${confirm}</section>`;
}

/* ---------- view: before playing ---------- */
function playButton(story, label) {
  const waiting = RECORDINGS[story.id] && !S.ready;
  return `<button type="button" class="st-btn pri st-play" data-k="play" ${waiting ? 'disabled' : ''}>▶ ${label} · ${seconds(PLANS[story.id])} s</button>`;
}
function intro(story) {
  if (R) return '';
  const duration = Math.floor(demoSeconds/60)+':'+String(demoSeconds%60).padStart(2,'0');
  const playAll = `<button type="button" class="st-btn" id="playAllStories">Play all stories (${duration})</button>`;
  if (story.phases) {
    return `<section class="st-glass st-intro" id="stIntro"><span class="st-tag">${esc(story.where)}</span><h2>${esc(story.title)}</h2>
      <p class="st-pitch">${esc(story.summary)}</p>${playButton(story, 'Play the story')}${playAll}</section>`;
  }
  const rec = RECORDINGS[story.id];
  const inc = incidentFor(story, S.incidents), reached = stepsReached(story, inc, S.feed), next = reached.indexOf(false);
  return `<section class="st-glass st-intro" id="stIntro"><span class="st-tag">${esc(story.tag)} · ${esc(story.where)}</span><h2>${esc(story.title)}</h2>
    <p class="st-pitch">${esc(story.pitch || story.summary)}</p>
    <p class="st-cast">${['pe', 'ops', 'mgr'].map((a) => `<span>${avatar(a)}${esc(NAMES[a])}</span>`).join('')}</p>
    ${rec ? playButton(story, 'Play the story') : ''}${playAll}
    <p class="st-small">${rec ? (S.ready ? `A replay of the recorded ${esc(farmTime(rec.recorded + 'T00:00').split(' · ')[0])} run, sped up.` : 'Waiting for the 3D farm to load…')
      : 'Steps the live farm has reached:'}</p>
    ${rec ? '' : `<ol class="st-steps" id="stSteps">${story.steps.map((s, i) => `<li${i === next ? ' class="next"' : ''}>
      <span class="st-mark" data-reached="${reached[i]}" aria-label="${reached[i] ? 'reached' : 'not yet'}"></span>
      <div><b>${esc(s.title)}</b><small>${esc(s.at)} · ${esc(s.who)}</small></div></li>`).join('')}</ol>`}</section>`;
}

/* ---------- view: while a story plays ---------- */
function caption(story) {
  if (!R || R.done) return '';
  if (story.phases) {
    const i = Math.max(R.chapter, 0), phase = story.phases[i];
    return `<section class="st-glass st-caption" id="stCaption" aria-live="polite"><p class="st-kicker">INV-07 · ${i + 1} of ${story.phases.length}</p>
      <h2>${esc(phase.title)}</h2><p>${esc(phase.detail)}</p></section>`;
  }
  const c = story.chapters[R.chapter];
  const shown = shownEvents(), time = clock(shown.at(-1)?.time || R.rec.events[0].time);
  if (!c) {
    return `<section class="st-glass st-caption" id="stCaption" aria-live="polite"><p class="st-kicker">${esc(time)}</p>
      <h2>The farm raises an alarm</h2><ul><li>Something is making less power than it should</li></ul></section>`;
  }
  return `<section class="st-glass st-caption" id="stCaption" aria-live="polite" data-agent="${esc(c.who)}">
    <p class="st-kicker">${R.chapter + 1} of ${story.chapters.length} · ${esc(time)}</p>
    <h2>${esc(c.title)}</h2><ul>${c.lines.map((l) => `<li>${esc(l)}</li>`).join('')}</ul>
    <p class="st-by">${avatar(c.who)}<span>${esc(NAMES[c.who])}</span></p></section>`;
}
function said(i) {
  const plain = i.plain || {title: i.text, points: []};
  const figure = evidenceFigure(plain.chart, esc);
  const tag = i.to ? `→ ${esc(NAMES[i.to] || i.to)}` : `${esc(KIND[i.kind] || 'Note')}${i.incident ? ` · ${esc(i.incident)}` : ''}`;
  return `<header>${avatar(i.agent)}<div><b>${esc(NAMES[i.agent] || i.agent)}</b><span>${tag}</span></div><time>${esc(clock(i.time))}</time></header>
    <h3>${esc(plain.title)}</h3>${figure || (plain.points.length ? `<ul>${plain.points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : '')}`;
}
function ending(story) {
  if (!R || !R.done) return '';
  const next = R.onFinish ? STORIES[STORY_ORDER[STORY_ORDER.indexOf(story.id) + 1]] : null;
  const title = story.ending;
  return `<section class="st-glass st-end" id="stEnd"><p class="st-kicker">${story.phases ? 'November case' : 'Case closed'}</p><h2>${esc(title)}</h2>
    ${story.finale ? `<div class="st-stats">${story.finale.map(([v, l]) => `<div><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('')}</div>` : ''}
    ${next ? `<p class="st-small">Next: ${esc(next.title)}…</p>`
      : `<div class="st-row"><button type="button" class="st-btn pri" data-k="play">Replay again</button><button type="button" class="st-btn" data-k="stop">${story.phases ? 'Back to story' : 'Back to live'}</button></div>`}</section>`;
}
// the group chat: what the agents said so far, and who is working on the next message
function chat() {
  if (!R?.rec || !S.chat) return '';
  const items = replayChat(shownEvents());
  const rows = replayActivity(shownEvents()).map(row => `<details class="st-work" data-worker="${row.who}"><summary>${avatar(row.who)}
    <b>${esc(NAMES[row.who])}</b><span>${row.working && !R.done ? 'Working…' : row.steps.length + ' actions'}</span></summary>
    <ul>${row.steps.length ? row.steps.map(step => `<li><time>${esc(clock(step.time))}</time> ${esc(step.label)}</li>`).join('') : '<li>Work started</li>'}</ul></details>`).join('');
  const fresh = R.fresh ?? -1;
  R.fresh = items.at(-1)?.seq ?? fresh;
  const group = ['mgr', 'pe', 'ops'].map((k) => avatar(k)).join('');
  return `<section class="st-glass st-chat" id="stChat" aria-label="Solar Operations group chat"><header class="st-chat-head"><span class="st-stack">${group}</span>
    <div><b>Solar Operations</b><span>${items.length} messages · the three agents</span></div></header>
    <div class="st-workers">${rows}</div><ol>${items.map((i) => `<li class="st-msg${i.seq > fresh ? ' new' : ''}" data-seq="${i.seq}" data-agent="${esc(i.agent)}" style="--ac:${COLORS[i.agent] || '#8a94a3'}">${said({...i, incident: R.rec.incident_id})}
      <details><summary>Their own words</summary><p>${esc(i.text)}</p></details></li>`).join('')}
    </ol></section>`;
}

/* ---------- render: each region is replaced only when it changed, so focus, scroll and open details survive ---------- */
const REGIONS = ['bar', 'menu', 'intro', 'caption', 'end', 'chat'];
function render() {
  if (!S.mounted) return;
  const story = STORIES[S.id];
  const farmTimeNow = R?.plan[R.sent - 1]?.ev?.time?.slice(11, 16);
  $('story').classList.toggle('st-raining', story.id === 'rain' && !R?.done && farmTimeNow >= '11:20' && farmTimeNow < '12:30');
  const html = {bar: bar(story), menu: menu(), intro: intro(story), caption: caption(story), end: ending(story), chat: chat()};
  const focused = document.activeElement?.closest?.('#story') ? document.activeElement.dataset.k : null;
  for (const r of REGIONS) {
    const el = $(`st-r-${r}`);
    if (el.dataset.html === html[r]) continue;
    const list = el.querySelector('.st-chat ol'), keep = list?.scrollTop ?? 0, atEnd = list ? list.scrollHeight - keep - list.clientHeight < 40 : true;
    const expandedWorkers = [...el.querySelectorAll('[data-worker][open]')].map(d => d.dataset.worker);
    const open = new Set([...el.querySelectorAll('[data-seq] details[open]')].map((d) => d.closest('[data-seq]')?.dataset.seq));
    el.dataset.html = html[r];
    el.innerHTML = html[r];
    for (const key of expandedWorkers) el.querySelector(`[data-worker="${key}"]`)?.setAttribute('open', '');
    for (const s of open) el.querySelector(`[data-seq="${s}"] details`)?.setAttribute('open', '');
    const again = el.querySelector('.st-chat ol');
    if (again && list) again.scrollTop = atEnd ? again.scrollHeight : keep;
  }
  if (focused && !document.activeElement?.closest?.('#story')) document.querySelector(`#story [data-k="${focused}"]`)?.focus();
}

async function rewind() {
  const before = S.demo?.last?.at;
  S.confirm = false; S.busy = true;
  S.demo = {...S.demo, status: 'rewinding'}; render();
  try { await post('/demo/rewind', {checkpoint: START}); } catch (e) { S.busy = false; S.demo = {...S.demo, status: 'failed', error: e.message}; render(); return; }
  // the farm and the agents restart with new event numbers: when they are back, reload so every page starts clean
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    const d = await get('/demo/state');
    if (d?.status === 'failed') { S.busy = false; S.demo = d; render(); return; }
    if (d?.status === 'running' && d.last?.at && d.last.at !== before) { location.reload(); return; }
  }
}

export function mountStories() {
  if (S.mounted) return;
  S.mounted = true;
  const css = document.createElement('style'); css.textContent = CSS; document.head.append(css);
  document.body.insertAdjacentHTML('beforeend', `<section id="story" aria-label="Storyline">${REGIONS.map((r) => `<div id="st-r-${r}" class="st-region"></div>`).join('')}</section>`);
  addEventListener('message', (e) => {
    if (e.origin !== location.origin || e.data?.type !== 'vsf:replay-ready' || e.source !== farmWin()) return;
    if (S.ready) return;
    S.ready = true; clearInterval(S.ping);
    const go = S.pending; S.pending = null;
    if (go && document.body.dataset.tab === 'story') go(); else render();
  });
  $('story').addEventListener('click', async (e) => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    const k = b.dataset.k;
    if (k === 'play') playReplay();
    else if (k === 'stop') stopReplay();
    else if (k === 'chat') { S.chat = !S.chat; render(); }
    else if (k === 'menu') { S.menu = !S.menu; S.confirm = false; render(); }
    else if (k === 'play4' || k === 'play30' || k === 'pause') {
      b.disabled = true;
      await post('/admin/clock', k === 'pause' ? {paused: true} : {speed: k === 'play30' ? 30 : 4, paused: false}).catch(() => {});
      await refresh();
    } else if (k === 'restart') { S.confirm = true; render(); }
    else if (k === 'rewind-no') { S.confirm = false; render(); }
    else if (k === 'rewind-yes') rewind();
  });
}

/** Show a story; refresh it every few seconds while it is on screen. */
export function showStory(id) {
  mountStories();
  const next = STORIES[id] ? id : 'dust';
  if (next !== S.id) { S.confirm = false; S.menu = false; S.pending = null; stopReplay({quiet: true}); }
  S.id = next;
  farmStage(true); pingFarm();
  if (!R) toFarm({action: 'focus', on: 'home'}); // a story opens on the whole farm
  render(); refresh();
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (document.body.dataset.tab === 'story') { farmStage(true); refresh(); } else clearInterval(S.timer); }, 3000);
}
