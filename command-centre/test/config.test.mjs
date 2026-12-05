// The platform's clock speed is simulated seconds per real second (1 = real time), so a "4×" button must send 4.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const multiplier = (label) => Number(/^(\d+(?:\.\d+)?)×$/.exec(label)[1]);

test('speed buttons in public/config.js send the speed their label shows', () => {
  const ctx = { window: {} };
  vm.runInNewContext(fs.readFileSync(new URL('../public/config.js', import.meta.url), 'utf8'), ctx);
  for (const p of ctx.window.VSF_CONFIG.speedPresets) assert.equal(p.speed, multiplier(p.label), p.label);
});

test('built-in default speed buttons do the same', async () => {
  globalThis.window = {};
  const { CFG } = await import('../src/shared/api.js');
  for (const p of CFG.speedPresets) assert.equal(p.speed, multiplier(p.label), p.label);
});
