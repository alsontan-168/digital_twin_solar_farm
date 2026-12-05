// A drone task's result.hotspots: the platform gives a count (0 when none); a list names the hot modules.
export const hotspotList = (r) => (r && Array.isArray(r.hotspots) ? r.hotspots : []);
export const hotspotCount = (r) => (r && Array.isArray(r.hotspots) ? r.hotspots.length : (r && Number(r.hotspots)) || 0);
