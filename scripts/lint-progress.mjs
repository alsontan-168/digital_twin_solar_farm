// progress.txt is the short handoff each Ralph iteration reads first. Issue outcomes live in
// docs/issues/done and docs/evidence, so the handoff stays small enough to read every time.
import { readFileSync } from 'node:fs';

const MAX_LINES = 60;
const MAX_BYTES = 8_000;
const text = readFileSync('progress.txt', 'utf8');
const lines = text.split('\n').length;
const bytes = Buffer.byteLength(text);
if (lines > MAX_LINES || bytes > MAX_BYTES) {
  console.error(`progress.txt is ${lines} lines and ${bytes} bytes; keep it within ${MAX_LINES} lines and ${MAX_BYTES} bytes. `
    + 'Replace finished work with its outcome link instead of appending; record issue evidence in the issue file.');
  process.exit(1);
}
