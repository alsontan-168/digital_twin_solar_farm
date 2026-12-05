// Helio · Storylines: one page per story of the demo farm. It shows the story's script, which steps the live farm
// has reached, and what the agents said about it; Play/Pause drive the platform clock, and "Restart from 09:45"
// asks the demo supervisor (behind the gateway's /demo/*) to rewind the farm and the agents to the saved start.
import CSS from './stories.css';
import {STORIES, incidentFor, stepsReached, storyFeed} from './story.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const NAMES = {pe: 'Platform Engineer', ops: 'Field Ops Manager', mgr: 'Farm Manager'};
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const START = 'main-0945';
const S = {mounted: false, id: 'dust', timer: null, playback: null, incidents: [], feed: [], demo: undefined, confirm: false, asked: false, busy: false};

async function get(path) {
  try { const r = await fetch(path, {cache: 'no-store'}); return r.ok ? await r.json() : null; } catch { return null; }
}
async function post(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message || `HTTP ${r.status}`);
  return r.json().catch(() => null);
}
// the platform's playback time is local farm time (+08:00): read it as written
function farmTime(t) {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(t || '');
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} · ${m[4]}:${m[5]}` : '—';
}
const clock = (t) => (/T(\d\d:\d\d)/.exec(t || '') || [])[1] || '';

async function refresh() {
  const [health, inc, feed, demo] = await Promise.all([get('/health'), get('/api/v1/incidents'), get('/agent/feed?limit=200'), get('/demo/state')]);
  if (health?.playback) S.playback = health.playback;
  if (inc?.data) S.incidents = inc.data.items || [];
  if (feed) S.feed = Array.isArray(feed) ? feed : feed.items || [];
  S.demo = demo;
  render();
}

function controls() {
  const p = S.playback, running = p && !p.paused;
  const live = S.demo && S.demo.status !== 'rewinding';
  return `<div class="st-farm" id="stFarm"><span class="st-dot" data-on="${running}"></span><b>${esc(farmTime(p?.time))}</b>
      <small>${p ? (running ? `playing ${esc(p.speed)}×` : 'paused') : 'farm offline'}</small></div>
    ${running ? '<button type="button" class="st-btn" data-clock="pause">Pause</button>'
    : '<button type="button" class="st-btn pri" data-clock="play">Play 4×</button>'}
    <button type="button" class="st-btn" id="stRestart" ${live && !S.busy ? '' : 'disabled'}>Restart from 09:45</button>`;
}

function status() {
  const d = S.demo;
  if (d === null) return '<p class="st-note">Restart needs the demo supervisor behind the gateway (<code>node scripts/demo-control.mjs</code>). Play and Pause still work.</p>';
  if (!d) return '';
  if (d.status === 'rewinding') return '<p class="st-note busy">Rewinding… saving this run, then restarting the farm and the agents at 09:45. This can take a few minutes.</p>';
  if (d.status === 'failed') return `<p class="st-note bad">The rewind failed: ${esc(d.error)}. The farm and the agents were started again on what was there.</p>`;
  if (S.asked && d.last) return `<p class="st-note ok">Back at 09:45, paused. The previous run was saved as <code>${esc(d.last.saved_as)}</code>. Press Play to start.</p>`;
  return '';
}

function confirmBox() {
  if (!S.confirm) return '';
  return `<div class="st-confirm" id="stConfirm" role="alertdialog" aria-label="Restart the farm">
    <p><b>Restart the whole farm at 5 Dec 09:45?</b> Every story, chat and incident goes back to the saved start, for everyone watching.
    This run is saved first, so it can be brought back.</p>
    <div><button type="button" class="st-btn pri" data-rewind="yes">Restart the farm</button><button type="button" class="st-btn" data-rewind="no">Cancel</button></div></div>`;
}

function body(story) {
  if (story.cases) {
    return `<section class="st-card st-wide"><h2>The seven earlier cases</h2><ol class="st-cases" id="stCases">${story.cases.map(([when, what, fix, lesson]) =>
      `<li><span class="st-when">${esc(when)}</span><div><b>${esc(what)}</b><small>${esc(fix)} · ${esc(lesson)}</small></div></li>`).join('')}</ol></section>`;
  }
  const inc = incidentFor(story, S.incidents), reached = stepsReached(story, inc, S.feed);
  const said = storyFeed(S.feed, inc?.incident_id);
  const next = reached.indexOf(false);
  return `<section class="st-card"><h2>The script</h2>
      <p class="st-inc">${inc ? `<code>${esc(inc.incident_id)}</code> · ${esc(String(inc.status).replace(/_/g, ' '))}` : 'No incident yet'}</p>
      <ol class="st-steps" id="stSteps">${story.steps.map((s, i) => `<li${i === next ? ' class="next"' : ''}>
        <span class="st-mark" data-reached="${reached[i]}" aria-label="${reached[i] ? 'reached' : 'not yet'}"></span>
        <div><b>${esc(s.title)}</b><small>${esc(s.at)} · ${esc(s.who)}</small></div></li>`).join('')}</ol></section>
    <section class="st-card"><h2>What the agents said</h2>${said.length ? `<ul class="st-feed" id="stFeed">${said.map((i) => `<li data-agent="${esc(i.agent)}">
        <div class="st-who"><b>${esc(NAMES[i.agent] || i.agent)}${i.to ? ` → ${esc(NAMES[i.to] || i.to)}` : ''}</b><span>${esc(clock(i.time))}</span></div>
        <p>${esc(i.text)}</p></li>`).join('')}</ul>`
      : `<p class="st-empty" id="stFeed">${inc ? 'Nothing said about this case yet.' : 'The agents have not started on this story yet. Press Play to run the farm clock.'}</p>`}</section>`;
}

function render() {
  if (!S.mounted) return;
  const story = STORIES[S.id];
  const feedEl = document.querySelector('#story .st-feed'), keep = feedEl ? feedEl.scrollTop : 0;
  $('story').innerHTML = `<header class="st-head"><div><span class="st-tag">${esc(story.tag)}</span><h1>${esc(story.title)}</h1>
      <p class="st-where">${esc(story.where)}</p></div><div class="st-ctl">${controls()}</div></header>
    <p class="st-sum">${esc(story.summary)}</p><div id="stStatus">${status()}</div>${confirmBox()}
    <div class="st-grid">${body(story)}</div>`;
  const again = document.querySelector('#story .st-feed'); if (again) again.scrollTop = keep;
}

async function rewind() {
  S.confirm = false; S.asked = true; S.busy = true;
  S.demo = {...S.demo, status: 'rewinding'}; render();
  try { await post('/demo/rewind', {checkpoint: START}); } catch (e) { S.demo = {status: 'failed', error: e.message}; }
  S.busy = false; render();
}

export function mountStories() {
  if (!S.mounted) {
    S.mounted = true;
    const css = document.createElement('style'); css.textContent = CSS; document.head.append(css);
    document.body.insertAdjacentHTML('beforeend', '<section id="story" aria-label="Storyline"></section>');
    $('story').addEventListener('click', async (e) => {
      const b = e.target.closest('button'); if (!b || b.disabled) return;
      if (b.dataset.clock) {
        b.disabled = true;
        await post('/admin/clock', b.dataset.clock === 'play' ? {speed: 4, paused: false} : {paused: true}).catch(() => {});
        await refresh();
      } else if (b.id === 'stRestart') { S.confirm = true; render(); }
      else if (b.dataset.rewind === 'no') { S.confirm = false; render(); }
      else if (b.dataset.rewind === 'yes') rewind();
    });
  }
}

/** Show a story; refresh it every few seconds while it is on screen. */
export function showStory(id) {
  mountStories();
  if (id !== S.id) { S.confirm = false; }
  S.id = STORIES[id] ? id : 'dust';
  render(); refresh();
  clearInterval(S.timer);
  S.timer = setInterval(() => { if (document.body.dataset.tab === 'story') refresh(); else clearInterval(S.timer); }, 3000);
}
