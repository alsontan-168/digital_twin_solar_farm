/* ---------------- picking ---------------- */
const ray = new THREE.Raycaster();
const ndc = new THREE.Vector2();
let down = null, hoverId = null;
const invHits = INVERTERS.map((iv) => iv.userData.hit);
function pick(e) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const h = ray.intersectObjects(pickables, false);
  if (h.length) return { agent: AGENTS[h[0].object.userData.agent] };
  if (ray.intersectObject(EMI.hit, false).length) return { emi: true };
  const hi = ray.intersectObjects(invHits, false);
  if (hi.length) return { inverter: hi[0].object.userData.inverter };
  const hp = ray.intersectObject(panels, false);
  if (hp.length && PANEL[hp[0].instanceId]) { const p = PANEL[hp[0].instanceId]; return { string: strKey(p.inv, p.pv) }; }
  return null;
}
canvas.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
canvas.addEventListener('pointerup', (e) => {
  if (!down) return;
  const moved = Math.hypot(e.clientX - down[0], e.clientY - down[1]); down = null;
  if (moved > 6) return;
  const p = pick(e);
  if (DASH && !(p && p.agent)) return dashPick(p);
  if (!p) closeCard();
  else if (p.agent) openCard(p.agent);
  else if (p.emi) openInfo({ kind: 'emi', id: 'EMI-01' });
  else if (p.inverter) openInfo({ kind: 'inverter', id: p.inverter });
  else if (p.string) openInfo({ kind: 'string', id: p.string });
});
const tipEl = $('tip');
canvas.addEventListener('pointermove', (e) => {
  const p = pick(e);
  hoverId = p && p.agent ? p.agent.id : null;
  canvas.style.cursor = p ? 'pointer' : '';
  if (p && p.string) {
    const ps = parseStr(p.string), s = (store.strings[invId(ps.inv)] || []).find((x) => x.string_id === p.string);
    tipEl.innerHTML = `<b>${esc(p.string)}</b><br>${s ? (s.status === 'no_data' ? 'no data' : `${fmt(s.current_a, 2)} A · ${pct(stringRatio(s))} of baseline`) : '…'}`;
    tipEl.style.transform = `translate(${e.clientX + 14}px, ${e.clientY + 14}px)`; tipEl.hidden = false;
  } else if (p && p.inverter) {
    const d = store.inverters[invId(p.inverter)];
    tipEl.innerHTML = `<b>${invId(p.inverter)}</b><br>${d ? `${fmt(d.ac_power_kw, 1)} kW · ${esc(STATE_LABEL[invState(d)] || '')}` : '…'}`;
    tipEl.style.transform = `translate(${e.clientX + 14}px, ${e.clientY + 14}px)`; tipEl.hidden = false;
  } else if (p && p.emi) {
    const em = store.emi || {};
    tipEl.innerHTML = `<b>EMI-01 · weather station</b><br>${fmt(em.irradiance_w_m2, 0)} W/m² · ${fmt(em.ambient_temp_c, 1)} °C · wind ${fmt(em.wind_speed_m_s, 1)} m/s`;
    tipEl.style.transform = `translate(${e.clientX + 14}px, ${e.clientY + 14}px)`; tipEl.hidden = false;
  } else tipEl.hidden = true;
});
canvas.addEventListener('pointerleave', () => { tipEl.hidden = true; });
controls.addEventListener('start', () => { homeAnim = null; intro = null; });
