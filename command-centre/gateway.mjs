// Same-origin gateway for the Command Centre.
//
//   browser ──► gateway (this file) ──► vsf_platform backend
//               serves dist/            /api/v1/*, /health, /admin/clock
//               adds the operator token
//
// Why it exists: the backend has no CORS and requires a Bearer token on every call, and a browser
// EventSource cannot send headers. The gateway keeps the token on the server, never in the page.
//
// Usage:
//   node gateway.mjs
// Environment (all optional):
//   VSF_BACKEND     backend base URL               default http://127.0.0.1:8001
//   VSF_TOKEN       Bearer token to inject          default: "human" entry of VSF_CREDENTIALS
//   VSF_CREDENTIALS path to the backend's credentials.json
//   SOLAR_API       agents' backend (solar-agents)  default http://127.0.0.1:8000
//   DEMO_API        demo supervisor (rewind)        default http://127.0.0.1:8090
//   PORT            gateway port                    default 8080
//   HOST            interface to listen on          default 127.0.0.1 (this laptop only)
//
// The injected token is the operator ("human") token, so anyone who can open the gateway can approve
// work and move the clock. Keep HOST=127.0.0.1 unless the whole network is trusted.
//
// Agents: /agent/chat/<pe|ops|mgr>/messages goes to the agents' backend as the operator's direct message to
// that agent (GET reads, POST sends); GET /agent/profile/<pe|ops|mgr> reads that agent's profile (soul, skills, tools,
// memory) and GET /agent/runs/<pe|ops|mgr>?limit=<n> its run history; /agent/chat/group/messages is the Solar Operations
// group chat (GET reads, POST sends) and GET /agent/feed?limit=&before= what the agents tell each other.
// /agent/settings/<pe|ops|mgr> reads (GET) and saves (PATCH) an agent's SOUL, memory, disabled tools, model and thinking level;
// /agent/connectors[/<id>/...] manages the operator's connectors (GET, POST, PATCH, DELETE); GET
// /agent/inspection-media/imports lists imported inspection media; GET /api/connectors/supabase/callback is the
// Supabase sign-in return, passed on unchanged with its redirect. Nothing else reaches the agents' backend, and the
// platform token is not sent there.
//
// Demo: GET /demo/state and POST /demo/rewind go to the local demo supervisor (scripts/demo-control.mjs in
// solar-agents), which restores a saved checkpoint of the farm and the agents. No token is sent there.
//
// Changes (anything but GET/HEAD) are refused when another website sends them: the gateway acts as the operator, so
// a page elsewhere in the same browser must not be able to post through it.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));

function readToken(env = process.env) {
  if (env.VSF_TOKEN) return env.VSF_TOKEN;
  const file = env.VSF_CREDENTIALS;
  if (!file) throw new Error('Set VSF_TOKEN or VSF_CREDENTIALS (path to the backend var/credentials.json).');
  const creds = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (!creds.human) throw new Error(`No "human" token in ${file}.`);
  return creds.human;
}

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.json': 'application/json', '.map': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png',
  '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.glb': 'model/gltf-binary', '.mp4': 'video/mp4', '.webm': 'video/webm',
};
const proxied = (p) => p.startsWith('/api/v1/') || p === '/health' || p === '/admin/clock';

// solar-agents' agent ids by platform role; chat is the operator Alice's direct-message thread with the agent.
const AGENT_ID = { pe: 'platform_engineer', ops: 'field_ops_manager', mgr: 'farm_manager' };
const CHAT_PATH = /^\/agent\/chat\/([a-z]+)\/messages$/, READ_PATH = /^\/agent\/(profile|runs)\/([a-z]+)$/;
const SETTINGS_PATH = /^\/agent\/settings\/([a-z]+)$/;
// /agent/connectors and up to four plain path segments below it (ids, actions, artifact file names)
const CONNECTORS_PATH = /^\/agent\/connectors((?:\/(?!\.{1,2}(?:\/|$))[A-Za-z0-9._-]{1,128}){0,4})$/;
const SUPABASE_CALLBACK = '/api/connectors/supabase/callback';
const asAlice = (u) => { u.searchParams.set('demo_persona_id', 'alice'); return u.searchParams; };
// only these query values pass on to the agents' backend: whole numbers
const numericOnly = (u, names) => {
  const q = new URLSearchParams();
  for (const n of names) { const v = u.searchParams.get(n); if (v === null) continue; if (!/^\d{1,9}$/.test(v)) return null; q.set(n, v); }
  return q;
};
function agentTarget(method, reqUrl) {
  const u = new URL(reqUrl, 'http://x');
  if (u.pathname === '/agent/feed') {
    const q = method === 'GET' && numericOnly(u, ['limit', 'before']);
    if (!q) return null;
    q.set('demo_persona_id', 'alice');
    return `/api/agents/feed?${q}`;
  }
  const settings = SETTINGS_PATH.exec(u.pathname);
  if (settings) {
    const role = Object.hasOwn(AGENT_ID, settings[1]) && AGENT_ID[settings[1]];
    if (!role || (method !== 'GET' && method !== 'PATCH')) return null;
    return `/api/agents/${role}/settings?demo_persona_id=alice`;
  }
  const conn = CONNECTORS_PATH.exec(u.pathname);
  if (conn) {
    if (!['GET', 'POST', 'PATCH', 'DELETE'].includes(method)) return null;
    return `/api/connectors${conn[1]}?${asAlice(u)}`;
  }
  if (u.pathname === '/agent/inspection-media/imports') {
    if (method !== 'GET') return null;
    return `/api/inspection-media/imports?${asAlice(u)}`;
  }
  if (u.pathname === '/agent/chat/group/messages') {
    if (method !== 'GET' && method !== 'POST') return null;
    u.searchParams.set('demo_persona_id', 'alice');
    return `/api/conversations/solar-operations/messages?${u.searchParams}`;
  }
  const chat = CHAT_PATH.exec(u.pathname), read = READ_PATH.exec(u.pathname);
  const key = chat ? chat[1] : read && read[2];
  const role = key && Object.hasOwn(AGENT_ID, key) && AGENT_ID[key];
  if (!role || (read && method !== 'GET') || (chat && method !== 'GET' && method !== 'POST')) return null;
  if (read && read[1] === 'profile') return `/api/agents/${role}/profile?demo_persona_id=alice`;
  if (read) {
    // run history: only a numeric limit passes through
    const limit = u.searchParams.get('limit');
    if (limit !== null && !/^\d{1,4}$/.test(limit)) return null;
    return `/api/agents/${role}/runs?${limit !== null ? `limit=${limit}&` : ''}demo_persona_id=alice`;
  }
  u.searchParams.set('demo_persona_id', 'alice');
  return `/api/conversations/dm-alice-${role}/messages?${u.searchParams}`;
}

function forward(req, res, upstream, upPath, headers, failure) {
  const up = http.request({ hostname: upstream.hostname, port: upstream.port, method: req.method, path: upPath, headers }, (r) => {
    const out = { ...r.headers };
    if (String(out['content-type'] || '').startsWith('text/event-stream')) {
      out['cache-control'] = 'no-cache'; out['x-accel-buffering'] = 'no';
      res.writeHead(r.statusCode, out); res.flushHeaders?.();
    } else res.writeHead(r.statusCode, out);
    r.pipe(res);
  });
  up.on('error', (err) => {
    // the path only: a query can carry a sign-in code
    console.error(`upstream ${req.method} ${upPath.split('?')[0]}: ${err.code || err.message}`);
    if (!res.headersSent) res.writeHead(502, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: false, error: failure }));
  });
  // stop the upstream call (e.g. the SSE stream) when the browser goes away before the response ends.
  // (req 'close' fires as soon as the request body is read, so it must not be used for this)
  res.on('close', () => { if (!res.writableFinished) up.destroy(); });
  req.pipe(up);
}

// A change sent by another website: browsers mark it with Sec-Fetch-Site and Origin. Tools such as curl send neither.
function crossSiteChange(req) {
  if (req.method === 'GET' || req.method === 'HEAD') return false;
  const site = req.headers['sec-fetch-site'];
  if (site && site !== 'same-origin' && site !== 'none') return true;
  const origin = req.headers.origin;
  if (!origin) return false;
  try { return new URL(origin).host !== req.headers.host; } catch { return true; }
}

function serveFile(dist, req, res) {
  let p;
  try { p = decodeURIComponent(new URL(req.url, 'http://x').pathname); } catch { res.writeHead(400); return res.end(); }
  if (p === '/') p = '/index.html';
  const file = path.normalize(path.join(dist, p));
  if (!file.startsWith(dist + path.sep)) { res.writeHead(403); return res.end(); }
  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) { res.writeHead(404, { 'content-type': 'text/plain' }); return res.end('Not found'); }
    res.writeHead(200, { 'content-type': TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', 'content-length': st.size });
    fs.createReadStream(file).pipe(res);
  });
}

export function createGateway({ backend, agents, demo = 'http://127.0.0.1:8090', token, dist = path.join(HERE, 'dist') }) {
  const platform = new URL(backend), solar = new URL(agents), supervisor = new URL(demo);
  return http.createServer((req, res) => {
    const p = req.url.split('?')[0];
    if (crossSiteChange(req)) {
      res.writeHead(403, { 'content-type': 'application/json' });
      return res.end(JSON.stringify({ ok: false, error: { code: 'cross_site', message: 'Changes must come from this gateway\'s own pages.' } }));
    }
    if (p === SUPABASE_CALLBACK) {
      if (req.method !== 'GET') { res.writeHead(405); return res.end(); }
      const headers = { ...req.headers, host: solar.host };
      delete headers.cookie; delete headers.authorization;
      return forward(req, res, solar, req.url, headers,
        { code: 'agents_unavailable', message: 'The agents backend is not reachable.' });
    }
    if (proxied(p)) {
      const headers = { ...req.headers, host: platform.host, authorization: `Bearer ${token}` };
      delete headers.cookie; // nothing from the browser's own session should reach the backend
      return forward(req, res, platform, req.url, headers,
        { code: 'upstream_unavailable', message: 'Platform backend is not reachable.' });
    }
    if (p.startsWith('/demo/')) {
      const method = { '/demo/state': 'GET', '/demo/rewind': 'POST' }[p];
      if (!method) { res.writeHead(404, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: false, error: { code: 'not_found', message: 'Not a demo route.' } })); }
      if (req.method !== method) { res.writeHead(405); return res.end(); }
      const headers = { 'content-type': req.headers['content-type'] || 'application/json', host: supervisor.host };
      if (req.headers['content-length']) headers['content-length'] = req.headers['content-length'];
      return forward(req, res, supervisor, p, headers,
        { code: 'demo_unavailable', message: 'The demo supervisor is not running (node scripts/demo-control.mjs).' });
    }
    if (p.startsWith('/agent/')) {
      const target = agentTarget(req.method, req.url);
      if (!target) { res.writeHead(404, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: false, error: { code: 'not_found', message: 'Not an agent route.' } })); }
      const headers = { ...req.headers, host: solar.host };
      delete headers.cookie; delete headers.authorization;
      return forward(req, res, solar, target, headers,
        { code: 'agents_unavailable', message: 'The agents backend is not reachable.' });
    }
    if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405); return res.end(); }
    serveFile(dist, req, res);
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const backend = process.env.VSF_BACKEND || 'http://127.0.0.1:8001';
  const agents = process.env.SOLAR_API || 'http://127.0.0.1:8000';
  const demo = process.env.DEMO_API || 'http://127.0.0.1:8090';
  const PORT = Number(process.env.PORT || 8080), HOST = process.env.HOST || '127.0.0.1';
  createGateway({ backend, agents, demo, token: readToken() }).listen(PORT, HOST, () => {
    console.log(`Command Centre on http://${HOST}:${PORT}  →  backend ${new URL(backend).origin} · agents ${new URL(agents).origin}`);
  });
}
