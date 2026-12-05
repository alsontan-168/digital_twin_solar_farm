// Storylines of the out-v3 demo farm (the platform's "数据故事线"): what each story is about, the steps of its script,
// and how to tell from the live platform and the agents' feed which steps the farm has reached.
// The platform numbers incidents as they open, so a story is found by the panels it is about, not by its number.

const has = (feed, kind, re) => feed.some((i) => i.kind === kind && (!re || re.test(i.text || '')));

export const STORIES = {
  dust: {
    id: 'dust', title: 'Dust on six strings', where: 'INV-09 · PV07–PV12', tag: 'Main demo',
    summary: 'Six strings lose output day by day as dust builds up. The platform raises an alarm at 10:25; the agents rule out weather, '
      + 'grid limits and the battery, send a drone, get RM300 of robot cleaning approved, and close the case only after six readings in a row show recovery.',
    match: (t) => /^INV-09\.PV(0[7-9]|1[0-2])$/.test(t),
    steps: [
      {at: '09:45', title: 'Six strings are about 20% behind', who: 'Platform', reached: () => true},
      {at: '10:25', title: 'Alarm: six readings in a row below 85% of normal', who: 'Platform Engineer', reached: (inc) => Boolean(inc)},
      {at: '≈10:31', title: 'Drone inspection finds dust', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /drone/i)},
      {at: '≈10:31', title: 'RM300 cleaning approved (payback ≈23 days)', who: 'Farm Manager', reached: (inc, feed) => has(feed, 'approval_decided')},
      {at: '≈10:44', title: 'Robot cleaning done', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /clean/i)},
      {at: '11:15', title: 'Recovery verified; case closed', who: 'Platform Engineer', reached: (inc) => ['resolved', 'closed'].includes(inc?.status)},
    ],
  },
  crack: {
    id: 'crack', title: 'Cracked panel', where: 'INV-12 · PV03 · panel 14', tag: 'Side story',
    summary: 'One panel slowly loses power and runs hotter, too little to show on its string. The daily panel check flags it; '
      + 'the agents inspect it with a thermal drone and ask the vendor to assess it on site.',
    match: (t) => t === 'INV-12.PV03.M14',
    steps: [
      {at: '09:45', title: 'Daily panel check flags panel 14 (64% power, +18 °C)', who: 'Platform Engineer', reached: (inc) => Boolean(inc)},
      {at: '≈11:06', title: 'Thermal drone finds a hotspot', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /drone/i)},
      {at: '≈11:06', title: 'Vendor service ticket opened', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'ticket_opened')},
      {at: '≈15:06', title: 'Vendor schedules a technician', who: 'Vendor', reached: (inc, feed) => has(feed, 'ticket_scheduled') || feed.some((i) => /visit_scheduled|scheduled a .*visit/i.test(i.text || ''))},
      {at: '6 Dec 14:00', title: 'Technician visit', who: 'Vendor', reached: (inc, feed) => has(feed, 'technician_arrived') || ['resolved', 'closed'].includes(inc?.status)},
    ],
  },
  history: {
    id: 'history', title: 'Past cases', where: 'Sep–Nov 2026', tag: 'Background',
    summary: 'Seven closed cases written into the dataset before the demo. The agents did not live through them; they look them up as precedent.',
    match: () => false, steps: [],
    cases: [
      ['9/9–9/10', 'INV-05 PV14 current drops to zero', 'Burnt connector replaced', 'Zero current can be an electrical fault'],
      ['9/18', 'Whole plant capped at 1,500 kW', 'Grid dispatch limit, recorded', 'Check for a limit before blaming equipment'],
      ['10/2–10/6', 'Six INV-03 strings lose power day by day', 'Dust confirmed, cleaned', 'The precedent for dust → inspect → clean'],
      ['10/15–10/17', 'Two INV-02 strings low only in the morning', 'Tree shade, trimmed', 'Cleaning cannot fix shade'],
      ['10/27–10/29', 'INV-11 runs at about 80 °C and derates', 'Vendor replaced the fan', 'Heat goes to the vendor'],
      ['11/8', 'INV-03 readings missing; meter normal', 'Communications restored', 'Missing data is not zero output'],
      ['11/20–11/24', 'INV-07 dust; heavy rain only partly helped', 'Cleaned after the rain', 'Rain does not always save a cleaning'],
    ],
  },
};
export const STORY_ORDER = ['dust', 'crack', 'history'];

/** The live incident a story is about: the newest one whose targets are the story's panels. */
export function incidentFor(story, incidents) {
  const mine = (incidents || []).filter((i) => (i.targets || []).some(story.match));
  return mine.sort((a, b) => String(b.incident_id).localeCompare(String(a.incident_id), undefined, {numeric: true}))[0] || null;
}

/** Which steps of the story's script the farm has reached, from the incident and that incident's feed. */
export function stepsReached(story, incident, feed) {
  const mine = incident ? (feed || []).filter((i) => i.incident_id === incident.incident_id) : [];
  return story.steps.map((s) => Boolean(s.reached(incident, mine)));
}

// the agents re-read the incident and its tasks before every decision; those lines say nothing new
const LOOKUP = /^(Incident INC-\d+ and its evidence\.|Task T-\d+ status and observed result\.)$/;

/** What the agents said and did about one incident, in order, without the repeated look-ups. */
export function storyFeed(feed, incidentId) {
  if (!incidentId) return [];
  return (feed || []).filter((i) => i.incident_id === incidentId && !LOOKUP.test(i.text || ''))
    .sort((a, b) => a.seq - b.seq);
}

/* ---------- the recorded replay ----------
   A replay plays one incident's recorded platform events (scripts/export_story_replay.py) on the live 3D farm,
   squeezed into about a minute and a half: the agents' messages stay up long enough to read, the quiet minutes
   between moments shrink to a few seconds, and the drone and the robot get time to fly and clean. */
const simMs = (e) => Date.parse(e.time);
// status lines the platform writes for each change: the steps panel and the handoff messages already say them
const STATUS_LINE = /^(Updated INC-\d+: [a-z_]+\.|Handed INC-\d+ to [a-z]+\.|(T|APR|VT)-\d+: [a-z_]+\.)$/;
const isLookupStep = (e) => e.type === 'incident.step' && (LOOKUP.test(e.data?.text || '') || STATUS_LINE.test(e.data?.text || ''));
const spoken = (e) => (e.type === 'incident.step' && !isLookupStep(e)) || e.type === 'handoff' || e.type === 'approval.decided';

/** When (ms from the start) each recorded event is shown. */
export function replayPlan(events, {say = 2800, quiet = 120, perSimMinute = 600, minGap = 1500, maxGap = 7000} = {}) {
  const plan = [];
  const started = {};
  let at = 0;
  events.forEach((e, i) => {
    if (i > 0) {
      const prev = events[i - 1], minutes = (simMs(e) - simMs(prev)) / 60000;
      at += minutes >= 1 ? Math.min(maxGap, Math.max(minGap, minutes * perSimMinute)) : spoken(prev) ? say : quiet;
    }
    const kind = e.data?.type;
    if (e.type === 'task.started') started[kind] = at;
    if (e.type === 'task.completed' && started[kind] != null) at = Math.max(at, started[kind] + (kind === 'robot_cleaning' ? 10500 : 6500));
    plan.push({at, ev: e});
  });
  return plan;
}

/** The replay's conversation: what each agent said or handed over, without the look-ups. */
export function replayChat(events) {
  const out = [];
  for (const e of events) {
    const d = e.data || {};
    if (e.type === 'incident.step' && !isLookupStep(e)) out.push({seq: e.seq, time: e.time, agent: d.agent, to: null, kind: d.kind, text: d.text});
    if (e.type === 'handoff') out.push({seq: e.seq, time: e.time, agent: d.from, to: d.to, kind: 'handoff', text: d.summary});
    if (e.type === 'approval.decided' && d.decision) {
      const verdict = d.decision.decision === 'approve' ? 'Approved' : 'Rejected';
      out.push({seq: e.seq, time: e.time, agent: d.decision.by, to: null, kind: 'approval', text: `${verdict}: ${d.decision.comment || d.summary || ''}`.trim()});
    }
    if (e.type === 'vendor_ticket.visit') out.push({seq: e.seq, time: e.time, agent: 'vendor', kind: 'result', text: 'The technician arrived to assess panel 14. The service case stayed open.'});
  }
  return out;
}

/** The incident and feed a replay has reached so far, in the shape stepsReached reads. */
export function replayState(events) {
  let incident = null;
  const feed = [];
  for (const e of events) {
    const d = e.data || {};
    if (e.type === 'incident.created') incident = {incident_id: e.incident_id, status: d.status || 'open', targets: []};
    if (!incident) continue;
    if (e.type === 'anomaly.detected') incident.targets = d.targets || [];
    if (e.type === 'incident.updated' && d.status) incident.status = d.status;
    if (e.type === 'task.completed') feed.push({incident_id: e.incident_id, kind: 'task_completed', text: `${(d.type || '').replace('_', ' ')} ${d.task_id || ''}`.replace('robot cleaning', 'robot cleaning clean')});
    if (e.type === 'vendor_ticket.created') feed.push({incident_id: e.incident_id, kind: 'ticket_opened'});
    if (e.type === 'vendor_ticket.reply' && d.status === 'visit_scheduled') feed.push({incident_id: e.incident_id, kind: 'ticket_scheduled'});
    if (e.type === 'vendor_ticket.visit') feed.push({incident_id: e.incident_id, kind: 'technician_arrived'});
    if (e.type === 'approval.decided') feed.push({incident_id: e.incident_id, kind: 'approval_decided', text: d.summary || ''});
  }
  return {incident, feed};
}
