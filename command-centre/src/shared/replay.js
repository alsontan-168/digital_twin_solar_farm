// Story replay: Helio sends recorded platform events (one incident, from a saved run) and the farm plays them as if
// they were live. While a replay runs the farm's incident list comes from the replay, and live refreshes that would
// overwrite it wait (liveOnly) until the replay stops.
import { emitPlatformEvent } from './eventTypes.js';

// while a replay runs, live platform events are held back (sse.js), so they cannot move the replayed scene
let held = false;
export const liveHeld = () => held;

/** Wraps a live refresh so it does nothing while a replay runs. */
export const liveOnly = (store, fn) => (...args) => (store.replaying ? undefined : fn(...args));

export function createReplay({ store, bus, onStart = () => {}, onStop = () => {} }) {
  const incidents = () => { bus.emit('store:incidents', store.incidents); };
  function track(ev) {
    const d = ev.data || {};
    let inc = store.incidents.find((i) => i.incident_id === ev.incident_id);
    if (ev.type === 'incident.created' && !inc) {
      inc = { incident_id: ev.incident_id, title: d.title || '', status: d.status || 'open', targets: d.targets || [] };
      store.incidents = [...store.incidents, inc];
    }
    if (!inc) return;
    if (ev.type === 'anomaly.detected' && d.targets) inc.targets = d.targets;
    if (ev.type === 'incident.updated' && d.status) inc.status = d.status;
    if (['incident.created', 'anomaly.detected', 'incident.updated'].includes(ev.type)) incidents();
  }
  return {
    start() { store.replaying = true; held = true; store.incidents = []; onStart(); incidents(); },
    event(ev) {
      if (!store.replaying || !ev || typeof ev.type !== 'string') return;
      track(ev);
      emitPlatformEvent(bus, ev);
    },
    stop() { held = false; if (!store.replaying) return; store.replaying = false; onStop(); },
  };
}
