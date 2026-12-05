// The replay's camera director. Each recorded event may name a subject worth filming: the problem on the panels, an
// agent who decides or walks a handoff over, the drone, the cleaning robot, the technician, or the wide shot at the end.
// The director turns that stream into shots: it holds a shot for a moment so the camera is not yanked about, lets a
// bigger moment cut in at once, keeps a drone or robot in frame for its whole outing, and stays wide once it is over.

export const SHOT_HOLD = 4; // seconds a shot holds before a moment of the same or lesser weight may cut away
const AGENTS = new Set(['pe', 'ops', 'mgr']);
const SPOKEN = new Set(['decision', 'action', 'result']); // look-ups and status notes are not worth a shot
const MACHINES = { drone_inspection: 'drone', robot_cleaning: 'robot' };
const WEIGHT = { agent: 1, issue: 2, drone: 3, robot: 3, technician: 3, home: 4 };

/** The subject an event puts on screen, or null. */
export function shotFor(ev) {
  const d = (ev && ev.data) || {};
  switch (ev && ev.type) {
    case 'incident.created': case 'anomaly.detected': case 'anomaly.recovery_progress': return { on: 'issue' };
    case 'incident.step': return AGENTS.has(d.agent) && SPOKEN.has(d.kind) ? { on: 'agent', id: d.agent } : null;
    case 'handoff': return AGENTS.has(d.from) ? { on: 'agent', id: d.from } : null;
    case 'approval.decided': {
      const by = d.decision && d.decision.by;
      return AGENTS.has(by) ? { on: 'agent', id: by } : null;
    }
    case 'task.started': case 'task.completed': return MACHINES[d.type] ? { on: MACHINES[d.type] } : null;
    case 'field.visit': case 'vendor_ticket.visit': return { on: 'technician' };
    case 'incident.updated': return d.status === 'resolved' || d.status === 'closed' ? { on: 'home' } : null;
    default: return null;
  }
}

const keyOf = (s) => (s.on === 'agent' ? `agent:${s.id}` : s.on);

/** A director for one replay. take(ev) returns the shot to cut to now, or null to stay on the current one; a shot
 * that came too soon waits, and tick() returns it once the current shot has held (call it a few times a second). */
export function createDirector({ now = () => performance.now() / 1000 } = {}) {
  let cur = null, out = null, ended = false, waiting = null;
  const cut = (s) => { cur = { key: keyOf(s), weight: WEIGHT[s.on], at: now() }; waiting = null; return s; };
  return {
    take(ev) {
      const s = shotFor(ev);
      if (!s || ended) return null;
      if (s.on === 'home') { ended = true; out = null; return cut(s); }
      if (ev.type === 'task.completed' && out === s.on) { out = null; return cut(s); } // watch it fly home
      if (ev.type === 'task.started' && (s.on === 'drone' || s.on === 'robot')) { out = s.on; return cut(s); }
      if (out && WEIGHT[s.on] < WEIGHT[out]) return null; // the machine stays the star while it is out
      if (cur && keyOf(s) === cur.key) return null;
      if (cur && WEIGHT[s.on] <= cur.weight && now() - cur.at < SHOT_HOLD) { waiting = s; return null; }
      return cut(s);
    },
    tick() {
      if (!waiting || ended || out || now() - cur.at < SHOT_HOLD) return null;
      return cut(waiting);
    },
    /** The story ended from outside (the wide shot): no more cuts until reset. */
    end() { ended = true; out = null; waiting = null; },
    get filming() { return !ended && cur !== null; },
    /** Seconds the current shot still holds (0 when there is none). */
    remaining() { return cur ? Math.max(0, SHOT_HOLD - (now() - cur.at)) : 0; },
    reset() { cur = null; out = null; ended = false; waiting = null; },
  };
}

/** Shots for the camera. later(shot) waits for the next frame, so the farm has drawn the event first; after(ms, shot)
 * films a shot once the time has passed, leaving a waiting frame to land first (the end, after the last shot has held);
 * now(shot) films at once. now, later and cancel drop anything still waiting, so nothing lands after a stop or start.
 * Manual navigation holds the view until following resumes. Keep the latest subject so resuming is immediate. */
export function createShotQueue({ film, raf = requestAnimationFrame, caf = cancelAnimationFrame,
  setTimer = setTimeout, clearTimer = clearTimeout }) {
  let frame = 0, timer = 0, following = true, latest = null;
  const show = (shot) => {
    latest = shot;
    if (following) film(shot);
  };
  const cancel = () => { if (frame) caf(frame); if (timer) clearTimer(timer); frame = 0; timer = 0; };
  return {
    later(shot) { cancel(); frame = raf(() => { frame = 0; show(shot); }); },
    after(ms, shot) {
      if (timer) clearTimer(timer);
      timer = setTimer(() => { timer = 0; if (frame) { caf(frame); frame = 0; } show(shot); }, ms);
    },
    now(shot) { cancel(); show(shot); },
    get following() { return following; },
    pause() { following = false; },
    resume() { following = true; if (latest) film(latest); },
    reset() { cancel(); latest = null; following = true; },
    cancel,
  };
}
