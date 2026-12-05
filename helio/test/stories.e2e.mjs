// Helio's Storylines against a stand-in gateway: /health, /api/v1/incidents, /agent/feed, /admin/clock, the demo
// supervisor's /demo/state and /demo/rewind, and a stand-in farm page that records what Helio sends it.
// Needs a built out/index.html (npm run build).
import {test, before, after} from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';

const HELIO = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'out', 'index.html');
// the stand-in farm keeps every replay message and answers the ready check, like the real farm page
const FARM = `<!doctype html><title>farm</title><body><div id="ctrl">clock</div><div id="card">card</div><script>
window.got=[];addEventListener("message",(e)=>{const m=e.data;if(!m||m.type!=="vsf:replay")return;window.got.push(m);
if(m.action==="hello")parent.postMessage({type:"vsf:replay-ready"},location.origin)});</script></body>`;

let server, base, browser;
let playback, incidents, clockCalls, demo, rewinds, farmReady;
function reset() {
  playback = {time: '2026-12-05T09:47:00+08:00', paused: true, speed: 1};
  incidents = [{incident_id: 'INC-0001', status: 'awaiting_field', targets: ['INV-12.PV03.M14'], title: 'Persistent module power deficit'}];
  clockCalls = []; rewinds = []; farmReady = true;
  demo = {status: 'running', error: null, last: null, checkpoints: [{name: 'main-0945', at: '2026-12-05T01:45:00.000Z'}]};
}

before(async () => {
  assert.ok(fs.existsSync(HELIO), 'out/index.html missing: run npm run build');
  reset();
  server = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://x');
    const send = (status, body) => { res.writeHead(status, {'content-type': 'application/json'}); res.end(JSON.stringify(body)); };
    const body = () => new Promise((r) => { let b = ''; req.on('data', (c) => { b += c; }); req.on('end', () => r(b ? JSON.parse(b) : null)); });
    if (u.pathname === '/helio.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end(fs.readFileSync(HELIO)); }
    if (u.pathname === '/index.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end(farmReady ? FARM : '<!doctype html><title>slow farm</title>'); }
    if (u.pathname === '/dashboard.html') { res.writeHead(200, {'content-type': 'text/html'}); return res.end('<!doctype html><title>stub</title>'); }
    if (u.pathname === '/health') return send(200, {ok: true, status: 'ready', playback});
    if (u.pathname === '/api/v1/incidents') return send(200, {ok: true, data: {items: incidents, next_cursor: null}});
    if (u.pathname === '/agent/feed') return send(200, {items: [], next_before: null});
    if (u.pathname === '/admin/clock' && req.method === 'POST') {
      return body().then((b) => { clockCalls.push(b); Object.assign(playback, b.speed ? {speed: b.speed} : {}, 'paused' in b ? {paused: b.paused} : {}); send(200, {ok: true, data: playback}); });
    }
    if (u.pathname === '/demo/state') return demo ? send(200, demo) : send(502, {ok: false, error: {code: 'demo_unavailable', message: 'The demo supervisor is not running.'}});
    if (u.pathname === '/demo/rewind' && req.method === 'POST') {
      return body().then((b) => {
        rewinds.push(b); demo = {...demo, status: 'rewinding'};
        setTimeout(() => { demo = {...demo, status: 'running', last: {checkpoint: b.checkpoint, at: '2026-12-05T02:00:00.000Z'}}; playback = {time: '2026-12-05T09:45:00+08:00', paused: true, speed: 1}; }, 700);
        send(202, {ok: true, status: 'rewinding', checkpoint: b.checkpoint});
      });
    }
    send(404, {});
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch();
});
after(async () => { await browser?.close(); server?.close(); });

async function openStory(id, {replaySpeed} = {}) {
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.errors = []; page.on('pageerror', (e) => page.errors.push(e.message));
  if (replaySpeed) await page.addInitScript((k) => { window.__replaySpeed = k; }, replaySpeed);
  await page.goto(`${base}/helio.html`);
  await page.locator('#boot').waitFor({state: 'detached', timeout: 15000});
  await page.getByRole('button',{name:'Open quick menu'}).click();
  const story = {dust:'Story 1',crack:'Story 2',rain:'Story 3'}[id];
  await page.getByRole('button',{name:story,exact:true}).locator('text').click();
  await page.locator('#story').waitFor({state: 'visible'});
  return page;
}
const farm = (page) => page.frameLocator('#tfarm').locator('body');
const farmGot = (page) => farm(page).evaluate(() => window.got);
const play = (page) => page.getByRole('button', {name: /Play the story/});

test('a story opens on the farm with one short introduction, and the farm hides its own controls', async () => {
  reset();
  const page = await openStory('dust');
  assert.deepEqual(await page.locator('.rm-segment[aria-label^=Story] title').allTextContents(), ['Dust on six strings', 'Cracked panel', 'After the rain']);
  assert.equal(await page.locator('#tfarm').isVisible(), true);
  const intro = page.locator('#stIntro');
  await intro.getByRole('heading', {name: 'Dust on six strings'}).waitFor();
  assert.match(await intro.innerText(), /replay of the recorded 5 Dec run/i);
  // the intro leaves most of the farm in view
  const box = await intro.boundingBox();
  assert.ok(box.width * box.height < 1440 * 900 * 0.25, 'the introduction covers less than a quarter of the screen');
  await page.waitForFunction(() => document.getElementById('tfarm').contentDocument.body.classList.contains('story'));
  assert.equal(await page.frameLocator('#tfarm').locator('#ctrl').isVisible(), false, "the farm's clock bar is hidden in a story");
  assert.equal(await page.locator('#stChat').isVisible(), false, 'the group chat opens when the story plays');
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('playing the story tells it in six captions over the farm and ends on the result', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 20});
  await play(page).click();
  const caption = page.locator('#stCaption');
  await caption.getByText('Six panel strings are losing power').waitFor();
  await page.locator('#stEnd').waitFor({timeout: 15000});
  const end = await page.locator('#stEnd').innerText();
  for (const fact of ['50 min', 'RM300', 'RM384', 'people sent on site']) assert.match(end, new RegExp(fact));
  assert.deepEqual(await page.locator('#stDots i').evaluateAll((els) => els.map((e) => e.dataset.state)), ['done', 'done', 'done', 'done', 'done', 'done']);
  const got = await farmGot(page);
  const actions = got.map((m) => m.action);
  assert.ok(actions.indexOf('start') < actions.indexOf('event'), 'the farm is told to start first');
  const events = got.filter((m) => m.action === 'event').map((m) => m.ev);
  for (let i = 1; i < events.length; i++) assert.ok(events[i].seq > events[i - 1].seq, 'recorded order');
  assert.ok(got.some((m) => m.action === 'focus' && m.on === 'issue'), 'the camera flies to the dusty strings');
  assert.equal(got.filter((m) => m.action === 'focus').at(-1).on, 'home', 'and back to the whole farm for the result');
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('the agents talk in a group chat with their faces, in plain language, and show who is working next', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 4});
  await play(page).click();
  const chat = page.locator('#stChat');
  await chat.getByText('Solar Operations').waitFor();
  const first = chat.locator('li.st-msg').first();
  await first.waitFor();
  assert.equal(await first.locator('.st-av svg').count(), 1, 'each message has the agent\'s picture');
  assert.match(await first.locator('header').innerText(), /Platform Engineer/);
  assert.doesNotMatch(await first.locator('h3, ul').first().innerText(), /MPPT|INV-09\.PV07|W\/m²/, 'no equipment IDs in what the audience reads');
  await page.locator('.st-work summary').first().waitFor({timeout: 15000});
  assert.ok(await page.locator('.st-work summary .st-av svg').count() >= 1);
  await page.close();
});

test('the whole conversation stays in the chat, and each agent\'s own words are one click away', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 20});
  await play(page).click();
  await page.locator('#stEnd').waitFor({timeout: 15000});
  const chat = page.locator('#stChat');
  const items = chat.locator('li.st-msg');
  assert.ok(await items.count() >= 10);
  assert.ok(await chat.locator('li.st-msg h3').count() >= 10, 'every message has a plain title');
  assert.equal(await page.locator('#stTyping').count(), 0, 'nobody is working once the case is closed');
  await items.first().locator('summary').click();
  assert.match(await items.first().innerText(), /MPPT|baseline/, "the agent's own words are kept");
  await page.getByRole('button', {name: 'Hide chat'}).click();
  assert.equal(await chat.isVisible(), false, 'the chat can be hidden to show the whole farm');
  await page.getByRole('button', {name: 'Show chat'}).click();
  await chat.waitFor();
  await page.close();
});

test('opening or switching a story frames the whole farm', async () => {
  reset();
  const page = await openStory('dust');
  const homes = async () => (await farmGot(page)).filter((m) => m.action === 'focus' && m.on === 'home').length;
  await farm(page).evaluate(() => new Promise((r) => setTimeout(r, 300)));
  const first = await homes();
  assert.ok(first >= 1, 'the story opens on the whole farm');
  await page.getByRole('button', {name: 'Open quick menu'}).click();
  await page.getByRole('button', {name: 'Story 2', exact: true}).locator('text').click();
  await farm(page).evaluate(() => new Promise((r) => setTimeout(r, 300)));
  assert.ok(await homes() > first, 'and so does switching to another story');
  await page.close();
});

test('the story waits for the farm before it plays', async () => {
  reset(); farmReady = false;
  const page = await openStory('dust', {replaySpeed: 20});
  await play(page).waitFor();
  assert.equal(await play(page).isDisabled(), true);
  await page.close();
});

test('Back to live stops the replay; leaving the story gives the farm its controls back', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 2});
  await play(page).click();
  await page.locator('#stCaption').waitFor();
  await page.getByRole('button', {name: 'Back to live'}).click();
  await play(page).waitFor();
  assert.equal((await farmGot(page)).at(-1).action, 'stop');
  await play(page).click();
  await page.locator('#stCaption').waitFor();
  await page.getByRole('button',{name:'Open quick menu'}).click();
  await page.getByRole('button',{name:'Overview',exact:true}).locator('text').click();
  await page.waitForFunction(() => document.getElementById('tfarm').contentWindow.got.at(-1).action === 'stop');
  await page.waitForFunction(() => !document.getElementById('tfarm').contentDocument.body.classList.contains('story'));
  await page.close();
});

test('the live farm menu plays and pauses the clock', async () => {
  reset();
  const page = await openStory('dust');
  await page.getByRole('button', {name: 'Live farm'}).click();
  await page.getByRole('button', {name: 'Play 4×'}).click();
  await page.getByRole('button', {name: 'Pause'}).click();
  // the agents hold the clock while they think, so the fast speed is safe for a live demo
  await page.getByRole('button', {name: 'Play 30×'}).click();
  await page.getByRole('button', {name: 'Pause'}).click();
  await page.getByRole('button', {name: 'Play 4×'}).waitFor();
  assert.deepEqual(clockCalls, [{speed: 4, paused: false}, {paused: true}, {speed: 30, paused: false}, {paused: true}]);
  await page.close();
});

test('Restart from 09:45 asks first, rewinds the farm and reloads the page on the restored farm', async () => {
  reset();
  const page = await openStory('dust');
  await page.getByRole('button', {name: 'Live farm'}).click();
  await page.getByRole('button', {name: 'Restart from 09:45'}).click();
  await page.locator('#stConfirm').getByText(/discards live progress/).waitFor();
  await page.locator('#stConfirm').getByRole('button', {name: 'Cancel'}).click();
  assert.equal(rewinds.length, 0);
  await page.getByRole('button', {name: 'Restart from 09:45'}).click();
  const reloaded = page.waitForEvent('load', {timeout: 15000});
  await page.locator('#stConfirm').getByRole('button', {name: 'Restart the farm'}).click();
  await page.locator('#stMenu').getByText(/Rewinding/).waitFor();
  await reloaded;
  assert.deepEqual(rewinds, [{checkpoint: 'main-0945'}]);
  await page.close();
});

test('Restart is offered only when the supervisor and the 09:45 checkpoint are there', async () => {
  for (const state of [null, {status: 'running', error: null, last: null, checkpoints: []}]) {
    reset(); demo = state;
    const page = await openStory('crack');
    await page.getByRole('button', {name: 'Live farm'}).click();
    await page.locator('#stMenu').getByText(state ? /no 09:45 checkpoint/ : /demo supervisor/).waitFor();
    assert.equal(await page.getByRole('button', {name: 'Restart from 09:45'}).isDisabled(), true);
    await page.close();
  }
});

test('Cracked panel replays through the technician visit without moving the live farm', async () => {
  reset();
  const page = await openStory('crack', {replaySpeed: 15});
  await play(page).click();
  await page.locator('#stCaption').getByText('One panel is weak and running hot').waitFor();
  await page.locator('#stEnd').waitFor({timeout: 10000});
  assert.match(await page.locator('#stEnd').innerText(), /28 h/);
  const got = await farmGot(page);
  const events = got.filter((m) => m.action === 'event').map((m) => m.ev);
  assert.equal(events[0].incident_id, 'INC-0001');
  assert.equal(events.at(-1).type, 'vendor_ticket.visit');
  assert.ok(got.some((m) => m.action === 'focus' && m.on === 'issue'), 'the camera goes to the panel');
  assert.deepEqual(clockCalls, []);
  assert.deepEqual(rewinds, []);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('Play all stories plays the two recordings and the rain story back to back, within three minutes', async () => {
  reset();
  const page = await openStory('dust', {replaySpeed: 15});
  const all = page.getByRole('button', {name: /Play all stories/});
  const [, minutes, secs] = /([0-9]+):([0-9]{2})/.exec(await all.innerText());
  assert.ok(Number(minutes) * 60 + Number(secs) <= 180);
  await all.click();
  assert.equal(await page.locator('.rm-dialog').isVisible(), false);
  // at 15× each card is up for a fraction of a second: check every frame rather than every half second
  const seen = (region, text) => page.waitForFunction(([r, t]) => (document.getElementById(r)?.innerText || '').toLowerCase().includes(t),
    [region, text.toLowerCase()], {polling: 'raf', timeout: 20000});
  await seen('st-r-end', 'Next: Cracked panel');
  await seen('st-r-caption', 'The drone still finds dirt after the rain');
  await page.getByRole('button', {name: 'Replay again'}).waitFor();
  const events = (await farmGot(page)).filter((m) => m.action === 'event').map((m) => m.ev);
  assert.equal(events[0].incident_id, 'INC-0002');
  assert.ok(events.some((e) => e.type === 'incident.updated' && e.data.status === 'resolved'));
  assert.equal(events.at(-1).time.slice(11,16), '13:50');
  assert.deepEqual(clockCalls, []);
  assert.deepEqual(rewinds, []);
  assert.deepEqual(page.errors, []);
  await page.close();
});

test('rain shows the weather, all three agents and the measured outcome', async () => {
  reset();
  const page = await openStory('rain', {replaySpeed: 6});
  await play(page).click();
  const chat = page.getByRole('region', {name: 'Solar Operations group chat'});
  await page.locator('#story.st-raining').waitFor();
  await page.locator('#stEnd').waitFor({timeout: 20000});
  assert.equal(await page.locator('#story.st-raining').count(), 0);
  for (const agent of ['pe', 'ops', 'mgr']) assert.ok(await chat.locator('.st-msg[data-agent=' + agent + ']').count());
  await chat.locator('[data-worker="ops"] summary').click();
  assert.match(await chat.locator('[data-worker="ops"] ul').innerText(), /drone|cleaning/i);
  assert.match(await chat.locator('figure').allTextContents().then(rows => rows.join(' ')), /620.1 kW/);
  assert.deepEqual(clockCalls, []);
  assert.deepEqual(rewinds, []);
  await page.close();
});
