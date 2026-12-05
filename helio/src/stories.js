// Helio · Storylines: a story plays over the live 3D farm. A glass bar on top holds the story and its controls, the
// script ticks on the left and the agents talk on the right, while the farm underneath shows them walking, the drone
// and the robot. "Play the story" replays the recorded run of that story (helio/src/replays, exported from the
// agents' database) into the farm in about a minute; the live controls drive the platform clock, and
// "Restart from 09:45" asks the demo supervisor (behind the gateway's /demo/*) to rewind the farm and the agents.
import CSS from './stories.css';
import DUST from './replays/dust-2026-12-05.json';
import {STORIES, incidentFor, stepsReached, storyFeed, replayPlan, replayChat, replayState} from './story.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const NAMES = {pe: 'Platform Engineer', ops: 'Field Ops Manager', mgr: 'Farm Manager'};
const SHORT = {pe: 'PE', ops: 'OPS', mgr: 'FM'};
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const START = 'main-0945';
const REPLAYS = {dust: DUST};
const S = {mounted: false, id: 'dust', timer: null, playback: null, incidents: [], feed: [], demo: undefined, confirm: false, asked: false, busy: false};
// the replay running now: its plan, how many events the farm has been sent, and when it started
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
const toFarm = (msg) => { try { $('tfarm')?.contentWindow?.postMessage({type: 'vsf:replay', ...msg}, location.origin === 'null' ? '*' : location.origin); } catch { /* farm not loaded */ } };

/* ---------- live data ---------- */
async function refresh() {
  if (R) return; // a replay owns the page until it stops
  const [health, inc, feed, demo] = await Promise.all([get('/health'), get('/api/v1/incidents'), get('/agent/feed?limit=200'), get('/demo/state')]);
  if (R) return;
  if (health?.playback) S.playback = health.playback;
  if (inc?.data) S.incidents = inc.data.items || [];
  if (feed) S.feed = Array.isArray(feed) ? feed : feed.items || [];
  S.demo = demo;
  render();
}

/* ---------- replay ---------- */
function playReplay() {
  const rec = REPLAYS[S.id]; if (!rec) return;
  stopReplay({quiet: true});
  const speed = Number(window.__replaySpeed) || 1;
  R = {rec, plan: replayPlan(rec.events), sent: 0, t0: performance.now(), speed, done: false, tick: null};
  toFarm({action: 'start'});
  step();
}
function step() {
  if (!R) return;
  const elapsed = (performance.now() - R.t0) * R.speed;
  let moved = false;
  while (R.sent < R.plan.length && R.plan[R.sent].at <= elapsed) { toFarm({action: 'event', ev: R.plan[R.sent].ev}); R.sent += 1; moved = true; }
  if (R.sent >= R.plan.length) R.done = true;
  if (moved || R.done) render();
  if (!R.done) R.tick = setTimeout(step, 80);
}
function stopReplay({quiet = false} = {}) {
  if (!R) return;
  clearTimeout(R.tick); R = null;
  toFarm({action: 'stop'});
  if (!quiet) { render(); refresh(); }
}
/** Helio calls this when another tab is opened: a replay only runs while its story is on screen. */
export function leaveStory() { stopReplay({quiet: true}); clearInterval(S.timer); }

/* ---------- view ---------- */
function liveControls() {
  const p = S.playback, running = p && !p.paused;
  const ready = S.demo && S.demo.status !== 'rewinding';
  return `${running ? '<button type="button" class="st-btn" data-clock="pause">Pause</button>'
    : '<button type="button" class="st-btn" data-clock="play">Play 4×</button>'}
    <button type="button" class="st-btn" id="stRestart" ${ready && !S.busy ? '' : 'disabled'}>Restart from 09:45</button>`;
}
function bar(story) {
  const rec = REPLAYS[story.id];
  const shown = R ? R.plan.slice(0, R.sent).map((p) => p.ev) : null;
  const time = R ? (shown.length ? shown.at(-1).time : R.rec.events[0].time) : S.playback?.time;
  const running = !R && S.playback && !S.playback.paused;
  const mode = R ? `<small>Replay of the ${esc(farmTime(R.rec.recorded + 'T00:00').split(' · ')[0])} run</small>`
    : `<small>${S.playback ? (running ? `live · playing ${esc(S.playback.speed)}×` : 'live · paused') : 'farm offline'}</small>`;
  const progress = R ? Math.round((R.sent / R.plan.length) * 100) : 0;
  let ctl;
  if (R && !R.done) ctl = '<button type="button" class="st-btn" data-replay="stop">Back to live</button>';
  else if (R) ctl = '<button type="button" class="st-btn pri" data-replay="play">Replay again</button><button type="button" class="st-btn" data-replay="stop">Back to live</button>';
  else ctl = `${rec ? `<button type="button" class="st-btn pri" data-replay="play">▶ Play the story · ${Math.round(replayPlan(rec.events).at(-1).at / 1000)} s</button>` : ''}${story.steps.length ? liveControls() : ''}`;
  return `<header class="st-bar"><div class="st-title"><span class="st-tag">${esc(story.tag)}</span><h1>${esc(story.title)}</h1><span class="st-where">${esc(story.where)}</span></div>
    ${story.steps.length ? `<div class="st-farm" id="stFarm"><span class="st-dot" data-on="${Boolean(R && !R.done) || running}"></span><b>${esc(farmTime(time))}</b>${mode}</div>` : ''}
    <div class="st-ctl">${ctl}</div>${R ? `<i class="st-progress" style="--p:${progress}%"></i>` : ''}</header>`;
}
function status() {
  if (R) return '';
  const d = S.demo;
  if (d === null) return '<p class="st-note">Restart needs the demo supervisor behind the gateway (<code>node scripts/demo-control.mjs</code>). Play and Pause still work.</p>';
  if (!d) return '';
  if (d.status === 'rewinding') return '<p class="st-note busy">Rewinding… saving this run, then restarting the farm and the agents at 09:45.</p>';
  if (d.status === 'failed') return `<p class="st-note bad">The rewind failed: ${esc(d.error)}. The farm and the agents were started again on what was there.</p>`;
  if (S.asked && d.last) return `<p class="st-note ok">Back at 09:45, paused. The previous run was saved as <code>${esc(d.last.saved_as)}</code>.</p>`;
  return '';
}
function confirmBox() {
  if (!S.confirm) return '';
  return `<div class="st-confirm" id="stConfirm" role="alertdialog" aria-label="Restart the farm">
    <p><b>Restart the whole farm at 5 Dec 09:45?</b> Every story, chat and incident goes back to the saved start, for everyone watching.
    This run is saved first, so it can be brought back.</p>
    <div><button type="button" class="st-btn pri" data-rewind="yes">Restart the farm</button><button type="button" class="st-btn" data-rewind="no">Cancel</button></div></div>`;
}
function talkItem(i, fresh) {
  return `<li data-agent="${esc(i.agent)}"${fresh ? ' class="new"' : ''}><span class="st-av">${esc(SHORT[i.agent] || '·')}</span><div>
    <div class="st-who"><b>${esc(NAMES[i.agent] || i.agent)}${i.to ? ` → ${esc(NAMES[i.to] || i.to)}` : ''}</b><span>${esc(clock(i.time))}</span></div>
    <p>${esc(i.text)}</p></div></li>`;
}
function panels(story) {
  if (story.cases) {
    return `<section class="st-card st-left" id="stScript"><h2>The seven earlier cases</h2><p class="st-sum">${esc(story.summary)}</p><ol class="st-cases" id="stCases">${story.cases.map(([when, what, fix, lesson]) =>
      `<li><span class="st-when">${esc(when)}</span><div><b>${esc(what)}</b><small>${esc(fix)} · ${esc(lesson)}</small></div></li>`).join('')}</ol></section>`;
  }
  let inc, reached, said;
  if (R) {
    const shown = R.plan.slice(0, R.sent).map((p) => p.ev), st = replayState(shown);
    inc = st.incident; reached = stepsReached(story, inc, st.feed); said = replayChat(shown);
  } else {
    inc = incidentFor(story, S.incidents); reached = stepsReached(story, inc, S.feed); said = storyFeed(S.feed, inc?.incident_id);
  }
  const next = reached.indexOf(false);
  const empty = R ? 'The alarm is about to go off…' : inc ? 'Nothing said about this case yet.' : 'The agents have not started on this story yet. Press ▶ Play the story to watch the recorded run.';
  return `<section class="st-card st-left" id="stScript"><h2>The script</h2>
      <p class="st-inc">${inc ? `<code>${esc(inc.incident_id)}</code> · ${esc(String(inc.status).replace(/_/g, ' '))}` : 'No incident yet'}</p>
      <ol class="st-steps" id="stSteps">${story.steps.map((s, i) => `<li${i === next ? ' class="next"' : ''}>
        <span class="st-mark" data-reached="${reached[i]}" aria-label="${reached[i] ? 'reached' : 'not yet'}"></span>
        <div><b>${esc(s.title)}</b><small>${esc(s.at)} · ${esc(s.who)}</small></div></li>`).join('')}</ol></section>
    <section class="st-card st-right" id="stTalk"><h2>Agents talking</h2>${said.length
      ? `<ul class="st-feed" id="stFeed">${said.map((i, n) => talkItem(i, R && n === said.length - 1)).join('')}</ul>`
      : `<p class="st-empty" id="stFeed">${empty}</p>`}</section>`;
}

let lastCount = 0;
function render() {
  if (!S.mounted) return;
  const story = STORIES[S.id];
  const feedEl = document.querySelector('#story .st-feed'), atEnd = !feedEl || feedEl.scrollHeight - feedEl.scrollTop - feedEl.clientHeight < 40;
  const keep = feedEl ? feedEl.scrollTop : 0;
  $('story').innerHTML = `${bar(story)}<div class="st-msgs"><div id="stStatus">${status()}</div>${confirmBox()}</div>${panels(story)}`;
  const again = document.querySelector('#story .st-feed');
  if (again) {
    const count = again.children.length;
    // follow the conversation while it grows, unless the reader scrolled up
    again.scrollTop = atEnd && count >= lastCount ? again.scrollHeight : keep;
    lastCount = count;
  }
}

async function rewind() {
  S.confirm = false; S.asked = true; S.busy = true;
  S.demo = {...S.demo, status: 'rewinding'}; render();
  try { await post('/demo/rewind', {checkpoint: START}); } catch (e) { S.demo = {status: 'failed', error: e.message}; }
  S.busy = false; render();
}

export function mountStories() {
  if (S.mounted) return;
  S.mounted = true;
  const css = document.createElement('style'); css.textContent = CSS; document.head.append(css);
  document.body.insertAdjacentHTML('beforeend', '<section id="story" aria-label="Storyline"></section>');
  $('story').addEventListener('click', async (e) => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    if (b.dataset.replay === 'play') playReplay();
    else if (b.dataset.replay === 'stop') stopReplay();
    else if (b.dataset.clock) {
      b.disabled = true;
      await post('/admin/clock', b.dataset.clock === 'play' ? {speed: 4, paused: false} : {paused: true}).catch(() => {});
      await refresh();
    } else if (b.id === 'stRestart') { S.confirm = true; render(); }
    else if (b.dataset.rewind === 'no') { S.confirm = false; render(); }
    else if (b.dataset.rewind === 'yes') rewind();
  });
}

/** Show a story; refresh it every few seconds while it is on screen. */
export function showStory(id) {
  mountStories();
  const next = STORIES[id] ? id : 'dust';
  if (next !== S.id) { S.confirm = false; stopReplay({quiet: true}); lastCount = 0; }
  S.id = next;
  render(); refresh();
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (document.body.dataset.tab === 'story') refresh(); else clearInterval(S.timer); }, 3000);
}
