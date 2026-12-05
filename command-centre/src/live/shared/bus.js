// Tiny event bus shared by the data layer and the views.
const handlers = new Map();
export const bus = {
  on(type, fn) { if (!handlers.has(type)) handlers.set(type, new Set()); handlers.get(type).add(fn); return () => handlers.get(type).delete(fn); },
  emit(type, payload) {
    for (const k of [type, '*']) {
      const hs = handlers.get(k); if (!hs) continue;
      for (const fn of [...hs]) { try { fn(payload, type); } catch (e) { console.error(`[bus] ${type}`, e); } }
    }
  },
};
