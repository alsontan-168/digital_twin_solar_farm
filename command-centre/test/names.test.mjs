// The frontend uses the agent names of solar-agents (Farm Manager, Platform Engineer, Field Ops Manager)
// and its operator persona (Operator Alice), not the earlier story personas.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const OLD = /Aisyah|Wei Jie|\bRavi\b|Daniel/;
const ROOTS = ['src', 'public', '../helio/src', '../helio/template.html'];
const files = (p) => (fs.statSync(p).isDirectory() ? fs.readdirSync(p).flatMap((f) => files(path.join(p, f))) : [p]);

test('no source file shows the old persona names', () => {
  const hits = [];
  for (const root of ROOTS) for (const f of files(fileURLToPath(new URL(`../${root}`, import.meta.url)))) {
    if (!/\.(js|html|css)$/.test(f)) continue;
    const text = fs.readFileSync(f, 'utf8');
    text.split('\n').forEach((line, i) => { if (OLD.test(line)) hits.push(`${path.relative(process.cwd(), f)}:${i + 1}`); });
  }
  assert.deepEqual(hits, []);
});

test('the agents carry the solar-agents labels', async () => {
  globalThis.window = {};
  const { AGENT_META } = await import('../src/shared/store.js');
  assert.deepEqual(Object.fromEntries(Object.entries(AGENT_META).map(([k, v]) => [k, v.name])),
    { pe: 'Platform Engineer', ops: 'Field Ops Manager', mgr: 'Farm Manager' });
});
