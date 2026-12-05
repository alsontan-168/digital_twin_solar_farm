// Storylines of the out-v3 demo farm (the platform's "数据故事线"): what each story is about, the steps of its script,
// and how to tell from the live platform and the agents' feed which steps the farm has reached.
// The platform numbers incidents as they open, so a story is found by the panels it is about, not by its number.

const has = (feed, kind, re) => feed.some((i) => i.kind === kind && (!re || re.test(i.text || '')));
const APPROVED = /^(?!.*reject).*approv/i;
const isEvent = (type, pred = () => true) => (e) => e.type === type && pred(e.data || {});

export const STORIES = {
  dust: {
    id: 'dust', title: 'Dust on six strings', where: 'INV-09 · PV07–PV12', tag: 'Main demo',
    pitch: 'Dust quietly builds up on six panel strings. Watch three AI agents notice it, check it with a drone, get a cleaning approved and prove the fix, with nobody sent on site.',
    summary: 'Six strings lose output day by day as dust builds up. The platform raises an alarm at 10:25; the agents rule out weather, '
      + 'grid limits and the battery, send a drone, get RM300 of robot cleaning approved, and close the case only after six readings in a row show recovery.',
    match: (t) => /^INV-09\.PV(0[7-9]|1[0-2])$/.test(t),
    steps: [
      {at: '09:45', title: 'Six strings are about 20% behind', who: 'Platform', reached: () => true},
      {at: '10:25', title: 'Alarm: six readings in a row below 85% of normal', who: 'Platform Engineer', reached: (inc) => Boolean(inc)},
      {at: '≈10:31', title: 'Drone inspection finds dust', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /drone/i)},
      {at: '≈10:31', title: 'RM300 cleaning approved (payback ≈23 days)', who: 'Farm Manager', reached: (inc, feed) => has(feed, 'approval_decided', APPROVED)},
      {at: '≈10:44', title: 'Robot cleaning done', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /clean/i)},
      {at: '11:15', title: 'Recovery verified; case closed', who: 'Platform Engineer', reached: (inc) => ['resolved', 'closed'].includes(inc?.status)},
    ],
    // how the recorded run is told to an audience: one caption per chapter, each opened by a recorded event
    chapters: [
      {title: 'Six panel strings are losing power', lines: ['20% less than their neighbours since 10:00', 'No grid limit and no fault alarm', 'Dust is the main suspect, but it needs checking'], who: 'pe', camera: 'issue',
        opens: isEvent('anomaly.detected')},
      {title: 'A drone goes to take a look', lines: ['Field Ops checks the wind and rain first', 'Then flies the drone over the six strings'], who: 'ops', camera: 'issue',
        opens: isEvent('task.started', (d) => d.type === 'drone_inspection')},
      {title: 'Found it: dust on the panels', lines: ['Dust covers 79% of the six strings', 'No cracks and no hot spots'], who: 'ops',
        opens: isEvent('task.completed', (d) => d.type === 'drone_inspection')},
      {title: 'RM300 cleaning approved', lines: ['RM384 back in the first 30 days', 'Pays for itself in about 23 days', 'Within the Farm Manager agent’s budget'], who: 'mgr',
        opens: isEvent('approval.decided', (d) => d.decision?.decision === 'approve' || d.decision === 'approved')},
      {title: 'A robot cleans the six strings', lines: ['Done in 13 minutes', 'Nobody had to go on site'], who: 'ops', camera: 'issue',
        opens: isEvent('task.started', (d) => d.type === 'robot_cleaning')},
      {title: 'Back to 100%. Case closed.', lines: ['Closed only after six good readings in a row', 'From alarm to fixed in 50 minutes'], who: 'pe', camera: 'home',
        opens: isEvent('incident.updated', (d) => d.status === 'resolved')},
    ],
    ending: 'Dust found, cleaned and the fix proven',
    finale: [['50 min', 'from alarm to fixed'], ['RM300', 'spent on cleaning'], ['RM384', 'back in 30 days'], ['0', 'people sent on site']],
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
    chapters: [
      {title: 'One panel is weak and running hot', lines: ['Panel 14 makes 64% of normal power', 'It runs 18 °C hotter than its neighbours', 'Too small to see on the string: a daily check caught it'], who: 'pe', camera: 'issue',
        opens: isEvent('incident.created')},
      {title: 'A thermal drone takes a look', lines: ['Compares panel 14 with the panels beside it', 'Wind and rain are within the drone’s limits'], who: 'ops', camera: 'issue',
        opens: isEvent('task.started', (d) => d.type === 'drone_inspection')},
      {title: 'Hotspot found, cracks flagged', lines: ['One hotspot on panel 14', 'Cleaning cannot fix this'], who: 'ops',
        opens: isEvent('task.completed', (d) => d.type === 'drone_inspection')},
      {title: 'Handed to the vendor, with the evidence', lines: ['A service ticket goes out with the drone result', 'No guessing: a technician confirms the cause'], who: 'ops',
        opens: isEvent('vendor_ticket.created')},
      {title: 'Technician booked for 6 Dec, 14:00', lines: ['The vendor answered and scheduled a visit', 'Field Ops keeps the case open meanwhile'], who: 'ops',
        opens: isEvent('vendor_ticket.reply', (d) => d.status === 'visit_scheduled')},
      {title: 'The technician is on site', lines: ['Assessing panel 14 in person', 'The case stays open until the repair'], who: 'ops', camera: 'home',
        opens: isEvent('vendor_ticket.visit')},
    ],
    ending: 'A cracked panel caught early and sent to the vendor',
    finale: [['64%', 'power left in panel 14'], ['1', 'hotspot found by the drone'], ['28 h', 'from flag to technician on site']],
  },
  rain: {
    id: 'rain', title: 'After the rain', where: 'INV-09 · PV07–PV12', tag: 'Weather',
    pitch: 'Six strings are down 20%. A shower is coming. Should the farm send a drone, wait for the rain, or pay for cleaning?',
    summary: 'A recorded 5 December investigation. Field Ops waits for a dry flight window and checks whether the rain cleared the deposits.',
    match: () => false, steps: [],
    pace: {say: 1350, quiet: 50, perSimMinute: 150, minGap: 800, maxGap: 2200},
    chapters: [
      {title: 'Six strings fall behind', lines: ['Six comparable readings at 80% of baseline', 'An inspection can distinguish dirt from shade'], who: 'pe', camera: 'issue', opens: isEvent('anomaly.detected')},
      {title: 'Wait for a dry flight window', lines: ['The forecast puts the inspection at risk', 'Field Ops books the drone for 13:00'], who: 'ops', opens: e => e.seq === 168},
      {title: 'The drone still finds dirt after the rain', lines: ['The drone reports deposits across 79% of the area', 'No cracks or hotspots reported'], who: 'ops', opens: isEvent('task.completed', d => d.type === 'drone_inspection')},
      {title: 'Approve RM300 if the panels are dry', lines: ['Projected 30-day benefit is RM384', 'The cleaning targets only the six affected strings'], who: 'mgr', opens: isEvent('approval.decided')},
      {title: 'Cleaning finishes. Did output recover?', lines: ['All six strings were cleaned', 'The engineer waits for comparable power readings'], who: 'ops', opens: isEvent('task.completed', d => d.type === 'robot_cleaning')},
      {title: 'Six strings recover after cleaning', lines: ['Independent readings confirm recovery at 13:50'], who: 'pe', camera: 'home', opens: isEvent('incident.updated', d => d.status === 'resolved')},
    ],
    ending: 'Rain alone was not enough. Cleaning restored output.',
    finale: [['79%', 'deposit coverage reported'], ['RM300', 'cleaning approved'], ['6 of 6', 'strings recovered']],
  },
};
export const STORY_ORDER = ['dust', 'crack', 'rain'];

/** Which chapter the replay is in after these events (-1 before the first). */
export function chapterAt(story, shown) {
  let at = -1;
  (story.chapters || []).forEach((c, i) => { if (shown.some(c.opens)) at = i; });
  return at;
}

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
    if (e.type === 'incident.step' && !isLookupStep(e)) out.push({seq: e.seq, time: e.time, agent: d.agent, to: null, kind: d.kind, text: d.text, plain: d.plain || null});
    if (e.type === 'handoff') out.push({seq: e.seq, time: e.time, agent: d.from, to: d.to, kind: 'handoff', text: d.summary, plain: d.plain || null});
    if (e.type === 'approval.decided' && d.decision) {
      const verdict = d.decision.decision === 'approve' ? 'Approved' : 'Rejected';
      out.push({seq: e.seq, time: e.time, agent: d.decision.by, to: null, kind: 'approval', text: `${verdict}: ${d.decision.comment || d.summary || ''}`.trim(), plain: d.plain || null});
    }
    if (e.type === 'vendor_ticket.visit') out.push({seq: e.seq, time: e.time, agent: 'vendor', kind: 'result', text: 'The technician arrived to assess panel 14. The service case stayed open.',
      plain: {title: 'The technician is on site', points: ['Assessing panel 14 in person', 'The service case stays open']}});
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
    if (e.type === 'approval.decided') {
      const verdict = d.decision?.decision === 'approve' || d.decision === 'approved' ? 'Approved' : 'Rejected';
      feed.push({incident_id: e.incident_id, kind: 'approval_decided', text: `${verdict}: ${d.summary || ''}`});
    }
  }
  return {incident, feed};
}

// Public work observed so far in a replay. Each agent owns a row and a list of recorded actions.
export function replayActivity(events) {
  const agents = new Map();
  for (const event of events) {
    const d = event.data || {}, who = d.agent || d.from || d.decision?.by;
    if (!['pe', 'ops', 'mgr'].includes(who)) continue;
    const row = agents.get(who) || {who, working: false, steps: []};
    if (event.type === 'agent.status') {
      row.working = ['thinking', 'working', 'busy', 'walking', 'talking'].includes(d.status);
    } else {
      let label = d.plain?.title;
      if (!label && event.type === 'incident.step' && isLookupStep(event)) label = d.text;
      if (!label) continue;
      row.steps.push({time: event.time, label});
    }
    agents.set(who, row);
  }
  return [...agents.values()];
}
