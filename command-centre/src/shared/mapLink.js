// The dashboard's "Live 3D plant" is the realistic farm page (index.html) in dashboard mode, in an iframe.
// This module is the contract between the two: the chips' text and the messages they exchange.
//   dashboard → farm  {type:'vsf:map', mode:'panel'|'heat'} · {focus:'issue'|'plant'} · {select: info} · {clear:true}
//   farm → dashboard  {type:'vsf:map-select', info}  (info null when the selection is cleared) · {type:'vsf:map-ready'}
export const MAP_SRC = 'index.html?view=dash';
const pad = (n) => String(n).padStart(2, '0');
const num = (v, d = 0) => (v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('en-US', { maximumFractionDigits: d, minimumFractionDigits: 0 }));
const int = (v) => (v == null || !Number.isFinite(Number(v)) ? '—' : Math.round(Number(v)).toLocaleString('en-US'));

export const chipText = {
  emi: (d) => `EMI-01 · ${int(d && d.irradiance_w_m2)} W/m²`,
  ess: (d) => `ESS ${d && d.soc != null ? Math.round(d.soc * 100) : '—'}% · ${int(d && d.power_kw)} kW`,
  grid: (d) => `GRID ${int(d && d.active_power_kw)} kW`,
  inverter: (id, d) => `${id} · ${int(d && d.ac_power_kw)} kW`,
};

// the farm's pick → the dashboard's selection (b = inverter index from 0, j = string index from 0)
export function pickToInfo(p) {
  if (!p) return null;
  if (p.string) { const m = /^INV-(\d+)\.PV(\d+)$/.exec(p.string); return m ? { type: 'string', b: +m[1] - 1, j: +m[2] - 1 } : null; }
  if (p.inverter) return { type: 'inverter', b: +p.inverter - 1 };
  for (const k of ['emi', 'ess', 'meter']) if (p[k]) return { type: k };
  return null;
}
// and back
export function infoToPick(i) {
  if (!i) return null;
  if (i.type === 'string') return { string: `INV-${pad(i.b + 1)}.PV${pad(i.j + 1)}` };
  if (i.type === 'inverter') return { inverter: i.b + 1 };
  return ['emi', 'ess', 'meter'].includes(i.type) ? { [i.type]: true } : null;
}
export { num };
