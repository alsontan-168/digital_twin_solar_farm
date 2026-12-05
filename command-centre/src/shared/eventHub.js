// The shared event worker's logic: one EventSource for every page and iframe of this origin, fanned out over
// their MessagePorts. Pages say {kind:'hello', url}; they get {kind:'state', connected} and {kind:'ev', name, data, id}.
import { EVENT_TYPES } from './eventTypes.js';

export function createHub({ open, setTimeout: later = setTimeout }) {
  const ports = new Set();
  let src = null, base = null, lastSeq = null, connected = false, retry = 1000, waiting = false;
  const send = (m) => { for (const p of ports) { try { p.postMessage(m); } catch (e) { ports.delete(p); } } };
  function relay(name, e) {
    let seq = null;
    try { const m = JSON.parse(e.data); if (m && m.seq != null) seq = Number(m.seq); if (m && m.type === 'sim.reset') lastSeq = null; } catch (err) { /* not JSON */ }
    if (seq == null && e.lastEventId) seq = Number(e.lastEventId);
    if (seq != null && !Number.isNaN(seq)) lastSeq = lastSeq == null ? seq : Math.max(lastSeq, seq);
    send({ kind: 'ev', name, data: e.data, id: e.lastEventId || '' });
  }
  function connect() {
    waiting = false;
    try { src = open(lastSeq == null ? base : `${base}&since=${lastSeq}`); } catch (e) { retryLater(); return; }
    src.onopen = () => { retry = 1000; connected = true; send({ kind: 'state', connected: true }); };
    src.onmessage = (e) => relay(null, e);
    for (const t of EVENT_TYPES) src.addEventListener(t, (e) => relay(t, e));
    src.onerror = () => {
      connected = false; send({ kind: 'state', connected: false });
      try { src.close(); } catch (e) { /* already closed */ }
      src = null; retryLater();
    };
  }
  function retryLater() {
    if (waiting) return;
    waiting = true; const ms = retry; retry = Math.min(retry * 2, 15000); later(connect, ms);
  }
  return {
    add(p) { ports.add(p); },
    receive(p, m) {
      if (!m || m.kind !== 'hello') return;
      if (connected) p.postMessage({ kind: 'state', connected: true });
      if (base == null && typeof m.url === 'string') { base = m.url; connect(); }
    },
  };
}
