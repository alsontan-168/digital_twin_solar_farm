// The dashboard's "Live 3D plant" is the realistic farm (index.html?view=dash) with the dashboard's chips on it.
// Needs a built dist (npm run build).
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { launch } from './browser.mjs';
import { createGateway } from '../gateway.mjs';

const DIST = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist');
const DEV = {
  'EMI-01': { device_id: 'EMI-01', irradiance_w_m2: 639, ambient_temp_c: 32.3, wind_speed_m_s: 2.6 },
  'ESS-01': { device_id: 'ESS-01', soc: 0.98, power_kw: 0, soh: 0.99 },
  'METER-01': { device_id: 'METER-01', active_power_kw: 1356.1 },
};
const INV = Array.from({ length: 12 }, (_, i) => ({ device_id: `INV-${String(i + 1).padStart(2, '0')}`, ac_power_kw: 110 + i, status: 'grid_connected' }));
let platform, gateway, base, browser;
before(async () => {
  platform = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://x'), json = (d) => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: true, data: d })); };
    if (u.pathname === '/health') return json(undefined) || undefined;
    if (u.pathname === '/api/v1/events') { res.writeHead(200, { 'content-type': 'text/event-stream' }); return res.write(': hb\n\n'); }
    const dev = /^\/api\/v1\/devices\/([A-Z0-9-]+)\/realtime$/.exec(u.pathname);
    if (dev && DEV[dev[1]]) return json(DEV[dev[1]]);
    if (/\/devices\/realtime$/.test(u.pathname)) return json({ items: INV });
    if (/\/admin\/clock$|\/clock$/.test(u.pathname)) return json({ time: '2026-12-05T14:25:00+08:00', paused: true, speed: 1 });
    json({ items: [] });
  });
  await new Promise((r) => platform.listen(0, '127.0.0.1', r));
  gateway = createGateway({ backend: `http://127.0.0.1:${platform.address().port}`, agents: 'http://127.0.0.1:9', token: 't', dist: DIST });
  await new Promise((r) => gateway.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${gateway.address().port}`;
  browser = await launch();
});
after(async () => { await browser?.close(); gateway?.closeAllConnections?.(); gateway?.close(); platform?.closeAllConnections?.(); platform?.close(); });

test('the Live 3D plant is the realistic farm in dashboard mode, with chips, and a click opens the dashboard details', async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = []; page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(`${base}/dashboard.html`);
  const map = page.locator('#map iframe#mapFrame');
  await map.waitFor({ state: 'attached', timeout: 60000 });
  assert.equal(await map.getAttribute('src'), 'index.html?view=dash');
  assert.equal(await page.locator('#map > canvas').count(), 0, 'no second 3D model');
  for (const sel of ['.card.agents', '.card.chat']) assert.equal(await page.locator(sel).count(), 0, sel);
  // inside the farm: dashboard mode, its own chrome hidden, the chips filled from the live devices
  await page.waitForFunction(() => {
    const d = document.querySelector('#mapFrame').contentDocument;
    const t = d && [...d.querySelectorAll('.chip')].map((c) => c.textContent).join('|');
    return t && /EMI-01 · 639 W\/m²/.test(t) && /ESS 98% · 0 kW/.test(t) && /GRID 1,356 kW/.test(t) && /INV-12 · 121 kW/.test(t);
  }, null, { timeout: 90000 });
  const inside = await page.evaluate(() => {
    const d = document.querySelector('#mapFrame').contentDocument;
    return { dash: d.body.classList.contains('dash'), brand: getComputedStyle(d.querySelector('#brand')).display, ctrl: getComputedStyle(d.querySelector('#ctrl')).display, invChips: d.querySelectorAll('.chip.inv').length };
  });
  assert.deepEqual(inside, { dash: true, brand: 'none', ctrl: 'none', invChips: 12 });
  // the ESS chip is a button: it opens the dashboard's own details panel
  await page.evaluate(() => document.querySelector('#mapFrame').contentDocument.querySelector('.chip.ess').click());
  await page.waitForFunction(() => document.querySelector('#info').classList.contains('open'), null, { timeout: 30000 });
  assert.match(await page.locator('#iName').textContent(), /ESS-01|Battery/i);
  // the dashboard's "EMI-01 ↗" button selects the weather station on the farm, which reports it back
  await page.evaluate(() => document.querySelector('#emiBtn').click());
  await page.waitForFunction(() => /EMI-01/.test(document.querySelector('#iName').textContent), null, { timeout: 30000 });
  assert.deepEqual(errors, []);
  await page.close();
});
