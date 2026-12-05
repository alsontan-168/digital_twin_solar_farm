// The Solar Operations group: the operator's group chat with the three agents (/agent/chat/group/messages)
// merged with what the agents tell each other while they work (/agent/feed) into one farm-time timeline.
// Pure data; agents.js renders it.
export const ROLE = {mgr: 'farm_manager', pe: 'platform_engineer', ops: 'field_ops_manager'};
export const KEY = Object.fromEntries(Object.entries(ROLE).map(([k, v]) => [v, k]));

// The group composer can address an individual role or request a reply from each role.
export function mentionsFor(replyTo) {
  if (replyTo === 'all') return Object.values(ROLE);
  return replyTo && replyTo !== 'mgr' && ROLE[replyTo] ? [ROLE[replyTo]] : [];
}

const at = (e) => (e.at ? Date.parse(e.at) : Infinity); // no farm time yet (a message still being sent) → last

export function timeline(turns, feed) {
  const out = [];
  const broadcasts = new Set();
  // Platform events carry only farm time. At the same farm instant (a paused clock) they come first: chat is read-only
  // and never writes them, so the platform work at that instant is already done when the operator reads the room.
  const push = (when, entry, platform = false) => out.push({...entry, at: when, platform, n: out.length});
  for (const t of [...(turns || [])].sort((a, b) => Number(!!a.local) - Number(!!b.local))) {
    const r = t.request;
    if (!r) continue;
    const sentAt = t.local ? null : r.farm_time;
    // Each addressed role has a durable turn. Show the shared question once, including after a reload.
    const broadcast = /^everyone:([0-9a-f]{32}):(farm_manager|platform_engineer|field_ops_manager)$/.exec(r.client_message_id || '');
    const batch = broadcast && r.mentions?.length === 1 && r.mentions[0] === broadcast[2]
      ? JSON.stringify([r.actor_id, broadcast[1], r.text]) : null;
    if (!batch || !broadcasts.has(batch)) {
      push(sentAt, {who: 'you', kind: 'message', text: r.text, mentions: batch ? Object.values(ROLE) : r.mentions || []});
      if (batch) broadcasts.add(batch);
    }
    for (const c of t.consultations || []) {
      push(c.task?.started_at || sentAt, {who: KEY[c.task?.recipient_id] || null, kind: 'consult', from: KEY[c.task?.requester_id] || 'mgr',
        brief: c.task?.brief || '', answer: c.assignee_account || null, state: c.task?.state, detail: c.task?.detail});
    }
    const by = KEY[t.reply?.actor_id] || KEY[t.accepted?.recipient_id] || ((r.mentions || []).length === 1 ? KEY[r.mentions[0]] : 'mgr');
    if (t.reply) push(t.reply.farm_time, {who: by, kind: 'reply', text: t.reply.text, turn: t});
    else if (['blocked', 'cancelled'].includes(t.task?.state)) push(sentAt, {who: by, kind: 'stop', text: t.task.detail || `The reply was ${t.task.state}.`});
    else push(null, {who: by, kind: 'wait', turn: t, coordinating: (r.mentions || []).length > 1});
  }
  for (const i of [...(feed || [])].reverse()) {
    push(i.time, {who: i.agent, kind: i.kind, text: i.text, to: i.to, ref: i.ref, incident: i.incident_id}, true);
  }
  out.sort((a, b) => (at(a) - at(b)) || (Number(b.platform) - Number(a.platform)) || (a.n - b.n));
  // Consecutive notes by one agent become one block, and a line it repeats is shown once.
  const merged = [];
  for (const e of out) {
    const prev = merged[merged.length - 1];
    if (e.kind === 'note' && prev?.kind === 'note' && prev.who === e.who) {
      if (!prev.lines.some((l) => l.text === e.text)) prev.lines.push({at: e.at, text: e.text});
      continue;
    }
    merged.push(e.kind === 'note' ? {...e, lines: [{at: e.at, text: e.text}]} : e);
  }
  return merged;
}

// The group panel: what waits on the operator, what is open, what is closed. Built from the agent feed plus the
// platform's incident list. An approval goes to the operator unless it is addressed to the Farm Manager (architecture J).
const NAMES = {mgr: 'Farm Manager', pe: 'Platform Engineer', ops: 'Field Ops Manager'};
const DONE = new Set(['resolved', 'closed']);
const words = (s) => { const w = String(s || '').replace(/_/g, ' '); return w.charAt(0).toUpperCase() + w.slice(1); };
const subject = (text) => (String(text).match(/^(\S+) needs approval/) || [])[1] || null;
const newest = (a, b) => (Date.parse(b.at) || 0) - (Date.parse(a.at) || 0);

export function workItems(feed, incidents) {
  const needs = [], open = [], closed = [];
  const decided = new Set((feed || []).filter((i) => i.kind === 'approval_decided').map((i) => i.ref));
  for (const i of feed || []) {
    const by = NAMES[i.agent] ? `${NAMES[i.agent]} asked` : 'Asked';
    if (i.kind === 'approval_requested' && !decided.has(i.ref)) {
      const entry = {who: i.agent, id: subject(i.text) || i.ref, sub: by, at: i.time, incident: i.incident_id};
      if (i.to === 'mgr') open.push({...entry, title: 'Waiting for the Farm Manager to approve'});
      else needs.push({...entry, title: 'Needs your approval'});
    } else if (i.kind === 'approval_decided') {
      closed.push({who: i.agent, id: (String(i.text).match(/^\w+ (\S+?)[:.]/) || [])[1] || i.ref, title: i.text, sub: 'Approval', at: i.time});
    } else if (i.kind === 'task_completed') {
      closed.push({who: i.agent, id: i.ref, title: i.text, sub: 'Task', at: i.time});
    }
  }
  for (const c of incidents || []) {
    const entry = {who: c.assignee, id: c.incident_id, title: c.title, sub: words(c.status), at: c.resolved_at || c.updated_at};
    (DONE.has(c.status) ? closed : open).push(entry);
  }
  return {needs: needs.sort(newest), open: open.sort(newest), closed: closed.sort(newest)};
}
