import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const BASELINE = '.basedpyright/baseline.json';
const base = process.argv[2] ?? 'origin/main';

function counts(text) {
  const tally = new Map();
  for (const [file, entries] of Object.entries(JSON.parse(text).files)) {
    for (const { code } of entries) {
      const key = `${file} ${code}`;
      tally.set(key, (tally.get(key) ?? 0) + 1);
    }
  }
  return tally;
}

let previous;
try {
  previous = execFileSync('git', ['show', `${base}:${BASELINE}`], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
} catch {
  console.log(`No ${BASELINE} on ${base}; nothing to compare.`);
  process.exit(0);
}

const before = counts(previous);
const grown = [...counts(readFileSync(BASELINE, 'utf8'))]
  .filter(([key, count]) => count > (before.get(key) ?? 0))
  .map(([key, count]) => `  ${key}: ${before.get(key) ?? 0} -> ${count}`);

if (grown.length) {
  console.error(`${BASELINE} gained entries compared with ${base}:\n${grown.join('\n')}`);
  console.error('Fix the new type errors instead of adding them to the baseline.');
  process.exit(1);
}
