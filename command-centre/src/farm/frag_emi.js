
/* ---------------- environmental monitor EMI-01 (weather station) ---------------- */
// Mast with a crossarm: two pyranometers (horizontal GHI + one tilted like the modules), a temperature/humidity
// radiation shield, a cup anemometer and a wind vane, plus the logger box and its small PV panel.
// Cups spin with the measured wind speed and the vane follows the measured wind direction.
const EMI_POS = new V3(-8, 0, 10);
const EMI = (() => {
  const g = new THREE.Group(); g.position.copy(EMI_POS); g.rotation.y = 0.35; g.scale.setScalar(1.3); scene.add(g);
  const steel = std('#b9bfc6', { metalness: 0.75, roughness: 0.35 }), white = std('#f2f3f1', { roughness: 0.4 }), dark = std('#2b2f35', { roughness: 0.45 });
  const glassM = new THREE.MeshStandardMaterial({ color: '#e8f4ff', transparent: true, opacity: 0.55, roughness: 0.05, metalness: 0.1 });
  mesh(new THREE.BoxGeometry(1.3, 0.24, 1.3), std('#a3a39b', { roughness: 0.95 }), 0, 0.12, 0, g);
  mesh(new THREE.CylinderGeometry(0.075, 0.095, 5.6, 14), steel, 0, 2.9, 0, g);
  // logger box with a status light, and the PV panel that powers it
  mesh(new RoundedBoxGeometry(0.75, 0.95, 0.36, 2, 0.04), std('#dfe2e5', { roughness: 0.5 }), 0, 1.9, 0.25, g);
  const led = mesh(new THREE.BoxGeometry(0.08, 0.08, 0.02), new THREE.MeshStandardMaterial({ color: '#36e08a', emissive: '#36e08a', emissiveIntensity: 1.2 }), 0.25, 2.25, 0.44, g, false);
  const pv = mesh(new THREE.BoxGeometry(0.95, 0.04, 0.62), std('#1d3d78', { metalness: 0.3, roughness: 0.25 }), 0, 3.25, -0.42, g); pv.rotation.x = -0.45;
  // crossarm
  mesh(new THREE.BoxGeometry(2.6, 0.08, 0.08), steel, 0, 5.15, 0, g);
  const pyr = (x, tilt) => {
    const p = new THREE.Group(); p.position.set(x, 5.27, 0); p.rotation.x = tilt; g.add(p);
    mesh(new THREE.CylinderGeometry(0.21, 0.21, 0.05, 24), white, 0, 0, 0, p);
    mesh(new THREE.CylinderGeometry(0.11, 0.12, 0.09, 20), dark, 0, 0.06, 0, p);
    mesh(new THREE.SphereGeometry(0.075, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2), glassM, 0, 0.1, 0, p, false);
  };
  pyr(-1.15, 0); pyr(-0.62, -0.21);
  // temperature / humidity radiation shield
  mesh(new THREE.BoxGeometry(0.04, 0.5, 0.04), steel, 0.7, 4.9, 0, g);
  for (let i = 0; i < 7; i++) mesh(new THREE.CylinderGeometry(0.19, 0.24, 0.045, 22), white, 0.7, 4.2 + i * 0.075, 0, g);
  // wind sensors on a short mast at the arm's end
  mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.9, 8), steel, 1.25, 5.6, 0, g);
  const cups = new THREE.Group(); cups.position.set(1.25, 6.08, 0); g.add(cups);
  mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.1, 12), dark, 0, 0, 0, cups);
  for (let i = 0; i < 3; i++) {
    const a = (i * Math.PI * 2) / 3, c = Math.cos(a), s = Math.sin(a);
    const arm = mesh(new THREE.BoxGeometry(0.34, 0.02, 0.02), dark, c * 0.17, 0, s * 0.17, cups); arm.rotation.y = -a;
    const cup = mesh(new THREE.SphereGeometry(0.075, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2), white, c * 0.36, 0, s * 0.36, cups);
    cup.rotation.set(0, -a, Math.PI / 2);
  }
  mesh(new THREE.CylinderGeometry(0.03, 0.035, 1.2, 8), steel, 0, 6.2, 0, g);
  const vane = new THREE.Group(); vane.position.set(0, 6.85, 0); g.add(vane);
  mesh(new THREE.BoxGeometry(1.0, 0.03, 0.03), dark, 0, 0, 0, vane);
  const nose = mesh(new THREE.ConeGeometry(0.05, 0.18, 10), dark, 0.55, 0, 0, vane); nose.rotation.z = -Math.PI / 2;
  mesh(new THREE.BoxGeometry(0.28, 0.24, 0.02), white, -0.48, 0.04, 0, vane);
  const hit = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.5, 7.4, 10), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
  hit.position.y = 3.7; g.add(hit);
  return { g, cups, vane, led, hit, yaw: 0 };
})();
siteLabels.push((() => { const el = document.createElement('div'); el.className = 'site'; el.textContent = 'Weather station · EMI-01'; overlay.appendChild(el); return { el, p: EMI_POS.clone().setY(10) }; })());
function updateEmi(dt) {
  const e = store.emi || {}, ws = e.wind_speed_m_s != null ? e.wind_speed_m_s : 2;
  EMI.cups.rotation.y -= dt * (1.5 + ws * 2.4);
  // vane nose points to where the wind comes from (compass bearing; scene north = -z), in the station's frame
  const dir = ((e.wind_direction_deg != null ? e.wind_direction_deg : 200) * Math.PI) / 180;
  const want = Math.PI / 2 - dir - EMI.g.rotation.y + Math.sin(realT * (1.3 + WX.gust * 3)) * (0.05 + WX.gust * 0.25);
  let d = want - EMI.yaw; d = Math.atan2(Math.sin(d), Math.cos(d)); EMI.yaw += d * (1 - Math.exp(-dt * 2));
  EMI.vane.rotation.y = EMI.yaw;
  EMI.led.material.emissiveIntensity = Math.sin(realT * 4) > 0.6 ? 1.6 : 0.4;
}
bus.on('store:emi', () => { if (cardInfo && cardInfo.kind === 'emi') renderInfo(); });
