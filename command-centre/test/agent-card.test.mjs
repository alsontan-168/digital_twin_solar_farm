// The dashboard's agent card shows the real solar-agents profile: its SOUL, skills, tools, memory and current task.
import { test } from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { VSF_CONFIG: {} };
const { api } = await import('../src/shared/api.js');
const { profileHTML } = await import('../src/dash/agentCard.js');

const PROFILE = {
  role_id: 'farm_manager', label: 'Farm Manager',
  soul: { id: 'soul', revision: 'r1', text: '# Farm Manager\n\nYou coordinate the investigation and own the next decision.\n\nSecond paragraph.' },
  playbooks: [{ id: 'soiling-recovery', revision: 'r1', text: '# Soiling recovery\n...' }, { id: 'approval-budget', revision: 'r1', text: 'Approve within budget.' }],
  tools: ['get_incident', 'decide_approval', 'submit_report'],
  memory: { facts: [{ id: 'f1', role_id: 'farm_manager', revision: 1, status: 'verified', case_id: 'INC-0002', run_id: 'r1',
    asset_id: 'INV-09', affected_footprint: ['INV-09.PV07'], action: 'robot_cleaning', contract_id: 'c1', verdict_id: 'v1',
    result: 'recovered', cause_status: 'supported', cause_attributions: [] }, { id: 'f2', status: 'retracted', case_id: 'INC-0001',
    asset_id: 'INV-12', action: 'drone_inspection', result: 'consistent', cause_status: 'inconclusive' }] },
  current_task: { id: 't1', kind: 'case', state: 'running' },
};

test('api.agentProfile reads the profile through the gateway', async () => {
  const calls = [];
  globalThis.fetch = async (url) => { calls.push(url); return { ok: true, status: 200, json: async () => PROFILE }; };
  assert.deepEqual(await api.agentProfile('mgr'), PROFILE);
  assert.deepEqual(calls, ['/agent/profile/mgr']);
});

test('the card shows the soul, skills, tools, memory and task from the profile', () => {
  const html = profileHTML(PROFILE);
  assert.match(html, /You coordinate the investigation and own the next decision\./);
  assert.match(html, /Soiling recovery/);
  assert.match(html, /approval-budget/);
  for (const t of PROFILE.tools) assert.match(html, new RegExp(`<code[^>]*>${t}</code>`));
  assert.match(html, /robot cleaning on INV-09: recovered \(cause supported, INC-0002\)/);
  assert.doesNotMatch(html, /INC-0001/, 'retracted facts are not shown');
  assert.match(html, /case · running/);
});

test('profile text is escaped', () => {
  const html = profileHTML({ ...PROFILE, soul: { text: '<img src=x onerror=alert(1)>' }, tools: ['<b>'] });
  assert.doesNotMatch(html, /<img|<b>/);
});

test('the dashboard no longer carries its own tool lists', async () => {
  const src = (await import('node:fs')).readFileSync(new URL('../src/dash/entry.js', import.meta.url), 'utf8');
  assert.doesNotMatch(src, /const TOOLS\s*=/);
});

test('the 3D farm has no hard-coded agent descriptions or tool lists, and reads the profile', async () => {
  const fs = await import('node:fs');
  for (const f of ['../src/farm/base_main.js', '../src/farm/main.js']) {
    const src = fs.readFileSync(new URL(f, import.meta.url), 'utf8');
    assert.doesNotMatch(src, /blurb: '[^']+'/, f);
    assert.doesNotMatch(src, /tools: \['/, f);
  }
  assert.match(fs.readFileSync(new URL('../src/farm/main.js', import.meta.url), 'utf8'), /api\.agentProfile\(/);
});

test('api.agentRuns reads the run history through the gateway', async () => {
  const calls = [];
  globalThis.fetch = async (url) => { calls.push(url); return { ok: true, status: 200, json: async () => ({ runs: [] }) }; };
  assert.deepEqual(await api.agentRuns('pe', 5), { runs: [] });
  assert.deepEqual(calls, ['/agent/runs/pe?limit=5']);
});
