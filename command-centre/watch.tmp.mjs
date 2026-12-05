// Opens Helio through the gateway and saves a screenshot of the live Overview every 40 s, plus page errors.
import { chromium } from 'playwright'; import fs from 'node:fs';
const out = process.argv[2]; fs.mkdirSync(out, { recursive: true });
const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
const log = (s) => fs.appendFileSync(`${out}/page.log`, `${new Date().toISOString()} ${s}\n`);
p.on('pageerror', (e) => log('pageerror ' + e.message.slice(0, 300)));
p.on('console', (m) => { if (m.type() === 'error') log('console ' + m.text().slice(0, 300)); });
p.on('frameattached', (f) => f.page().on && null);
await p.goto('http://127.0.0.1:8080/helio.html');
await p.waitForTimeout(15000); await p.screenshot({ path: `${out}/names-overview.png` });
for (let i = 30; i < 105; i++) {
  await p.waitForTimeout(40000);
  const t = await p.evaluate(() => { try { return document.querySelector('#tfarm').contentDocument.querySelector('#clock').textContent; } catch (e) { return '?'; } });
  await p.screenshot({ path: `${out}/s${String(i).padStart(2, '0')}.png` }); log(`shot ${i} clock=${t}`);
}
await b.close();
