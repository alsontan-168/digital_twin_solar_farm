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
      + 'the agents inspect it with a thermal drone and hand it to the vendor under warranty, without calling the crack confirmed.',
    match: (t) => t === 'INV-12.PV03.M14',
    steps: [
      {at: '09:45', title: 'Daily panel check flags panel 14 (64% power, +18 °C)', who: 'Platform Engineer', reached: (inc) => Boolean(inc)},
      {at: '≈11:06', title: 'Thermal drone finds a hotspot', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'task_completed', /drone/i)},
      {at: '≈11:06', title: 'Vendor warranty ticket opened', who: 'Field Ops Manager', reached: (inc, feed) => has(feed, 'ticket_opened')},
      {at: '≈15:06', title: 'Vendor schedules a technician', who: 'Field Ops Manager', reached: (inc, feed) => feed.some((i) => /visit_scheduled|scheduled a .*visit/i.test(i.text || ''))},
      {at: '6 Dec 14:00', title: 'Technician visit', who: 'Vendor', reached: (inc) => ['resolved', 'closed'].includes(inc?.status)},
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
