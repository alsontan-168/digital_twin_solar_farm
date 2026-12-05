/* ---------------- solar arrays ---------------- */
// 12 rows (one per inverter), 34 columns × 2 panels. Each row is split into 18 string segments,
// so every panel instance knows which platform string (INV-xx.PVyy) it stands for.
const TILT = 0.21, H = 1.7, COLS = 34, MW = 1.02;
const BLOCKS = [{ x0: -47.2, inv0: 1, invX: -11.4 }, { x0: 12.5, inv0: 7, invX: 11.4 }];
const rowZ = (i) => -36 + i * 8.4;
const panelTex = (() => {
  const W = 300, Hh = 504;
  const c = document.createElement('canvas'); c.width = W; c.height = Hh;
  const g = c.getContext('2d');
  g.fillStyle = '#2b3038'; g.fillRect(0, 0, W, Hh);
  const cw = (W - 14) / 6, ch = (Hh - 22) / 10;
  for (let i = 0; i < 6; i++) for (let j = 0; j < 10; j++) {
    const x = 7 + i * cw + 1.2, y = 11 + j * ch + 1.2, w = cw - 2.4, h = ch - 2.4, k = 5;
    const v = 0.9 + rnd() * 0.1;
    g.fillStyle = `rgb(${Math.round(132 * v)},${Math.round(150 * v)},${Math.round(188 * v)})`;
    g.beginPath(); g.moveTo(x + k, y); g.lineTo(x + w - k, y); g.lineTo(x + w, y + k); g.lineTo(x + w, y + h - k); g.lineTo(x + w - k, y + h); g.lineTo(x + k, y + h); g.lineTo(x, y + h - k); g.lineTo(x, y + k); g.closePath(); g.fill();
    g.strokeStyle = 'rgba(160,175,205,0.16)'; g.lineWidth = 0.6;
    for (let fy = y + 2; fy < y + h; fy += 2.6) { g.beginPath(); g.moveTo(x, fy); g.lineTo(x + w, fy); g.stroke(); }
    g.strokeStyle = 'rgba(235,240,248,0.75)'; g.lineWidth = 0.9;
    for (let b = 1; b <= 9; b++) { const bx = x + (w * b) / 10; g.beginPath(); g.moveTo(bx, y); g.lineTo(bx, y + h); g.stroke(); }
  }
  g.fillStyle = 'rgba(220,225,232,0.6)'; g.fillRect(W / 2 - 18, 2, 36, 5);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 16;
  return t;
})();
const panelCount = 2 * 6 * COLS * 2;
const panels = new THREE.InstancedMesh(
  new THREE.BoxGeometry(0.95, 0.04, 1.6),
  new THREE.MeshPhysicalMaterial({ map: panelTex, roughness: 0.28, metalness: 0.1, clearcoat: 1, clearcoatRoughness: 0.03, envMapIntensity: 6 }),
  panelCount
);
const frames = new THREE.InstancedMesh(new THREE.BoxGeometry(1.0, 0.035, 1.66), new THREE.MeshStandardMaterial({ color: '#c9ced6', metalness: 0.85, roughness: 0.3 }), panelCount);
frames.castShadow = true; frames.receiveShadow = true; scene.add(frames);
panels.castShadow = true; panels.receiveShadow = true;
scene.add(panels);
const CLEAN = new THREE.Color('#1a2640');
const LOW = new THREE.Color('#e9a64a');     // below baseline (cause unknown)
const DUST = new THREE.Color('#e9cf98');    // confirmed soiling
const SHADE = new THREE.Color('#4a4f63');   // confirmed shading
const ZERO = new THREE.Color('#e0524a');    // no current while others produce
const NODATA = new THREE.Color('#5b6270');  // inverter offline
const FLASH = new THREE.Color('#38c98a');
const PANEL = [];          // per instance: {inv, pv, col, s, pos}
const STRING_PANELS = {};  // 'INV-09.PV07' -> [instance idx]
const STR_LOOK = {};       // 'INV-09.PV07' -> {cur: Color, want: Color, flash}
const INVERTERS = [];
const strKey = (inv, pv) => `INV-${String(inv).padStart(2, '0')}.PV${String(pv).padStart(2, '0')}`;
{
  const dummy = new THREE.Object3D();
  let idx = 0;
  const railMat = std('#a7adb2', { metalness: 0.75, roughness: 0.42 });
  const postGeo = new THREE.BoxGeometry(0.12, 1, 0.09);
  const postPos = [];
  BLOCKS.forEach((b, bi) => {
    for (let i = 0; i < 6; i++) {
      const z = rowZ(i);
      const invNo = b.inv0 + i;
      for (let col = 0; col < COLS; col++) {
        const x = b.x0 + 0.51 + col * MW;
        const pv = Math.min(18, Math.floor((col * 18) / COLS) + 1);
        for (const s of [-0.85, 0.85]) {
          dummy.position.set(x, H - s * Math.sin(TILT), z + s * Math.cos(TILT));
          dummy.rotation.set(TILT, 0, 0);
          dummy.updateMatrix();
          frames.setMatrixAt(idx, dummy.matrix);
          dummy.translateY(0.012); dummy.updateMatrix();
          panels.setMatrixAt(idx, dummy.matrix);
          panels.setColorAt(idx, CLEAN);
          const k = strKey(invNo, pv);
          PANEL[idx] = { inv: invNo, pv, col, s, pos: dummy.position.clone() };
          (STRING_PANELS[k] = STRING_PANELS[k] || []).push(idx);
          idx++;
        }
      }
      const len = COLS * MW, cx = b.x0 + len / 2;
      mesh(new THREE.BoxGeometry(len, 0.07, 0.07), railMat, cx, 1.36, z + 1.2);
      mesh(new THREE.BoxGeometry(len, 0.07, 0.07), railMat, cx, 1.9, z - 1.2);
      for (let x = b.x0 + 1; x < b.x0 + len; x += 4.3) { postPos.push([x, z + 1.2, 1.36]); postPos.push([x, z - 1.2, 1.9]); }
      // inverter
      const inv = new THREE.Group(); inv.position.set(b.invX, 0, z + 1.5); scene.add(inv);
      const box = mesh(new RoundedBoxGeometry(0.95, 1.25, 0.5, 2, 0.06), std('#eef1f4', { roughness: 0.5 }), 0, 0.95, 0, inv);
      mesh(new THREE.BoxGeometry(0.1, 0.35, 0.1), std('#8a949e'), 0, 0.17, 0, inv);
      const led = mesh(new THREE.SphereGeometry(0.06, 10, 8), new THREE.MeshBasicMaterial({ color: 0x35d07f }), 0.3, 1.38, 0.26, inv, false);
      const hit = new THREE.Mesh(new THREE.BoxGeometry(1.6, 2.2, 1.2), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
      hit.position.y = 1; inv.add(hit);
      inv.userData = { id: invNo, led, hit, rowZ: z, x0: b.x0, x1: b.x0 + len };
      hit.userData.inverter = invNo;
      INVERTERS.push(inv);
    }
  });
  const pm = new THREE.InstancedMesh(postGeo, railMat, postPos.length);
  const m4 = new THREE.Matrix4();
  postPos.forEach((p, i) => { m4.compose(new V3(p[0], p[2] / 2, p[1]), new THREE.Quaternion(), new V3(1, p[2], 1)); pm.setMatrixAt(i, m4); });
  pm.castShadow = true; scene.add(pm);
  panels.instanceColor.needsUpdate = true;
  for (const k of Object.keys(STRING_PANELS)) STR_LOOK[k] = { cur: CLEAN.clone(), want: CLEAN.clone(), flash: 0 };
}
function inv(id) { return INVERTERS.find((v) => v.userData.id === id); }
// centre of a set of strings (for zones, drone paths, labels)
function stringsBox(ids) {
  const box = new THREE.Box3();
  for (const id of ids) for (const i of STRING_PANELS[id] || []) box.expandByPoint(PANEL[i].pos);
  return box;
}
// panel instance that holds module m (1..22) of a string
function modulePanel(id, m) {
  const list = (STRING_PANELS[id] || []).slice().sort((a, b) => PANEL[a].col - PANEL[b].col || PANEL[a].s - PANEL[b].s);
  if (!list.length) return null;
  return list[Math.min(list.length - 1, Math.floor(((m - 1) / 22) * list.length))];
}

/* zone highlight (follows the strings of the newest open anomaly) */
const zoneLineMat = new THREE.LineBasicMaterial({ color: 0xf5a623, transparent: true, opacity: 1 });
const zone = new THREE.Group(); zone.visible = false; scene.add(zone);
zone.add(new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)), zoneLineMat));
const zoneFillMat = new THREE.MeshBasicMaterial({ color: 0xf5a623, transparent: true, opacity: 0.1, depthWrite: false });
zone.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), zoneFillMat));
function placeZone(ids) {
  const b = stringsBox(ids); if (b.isEmpty()) { zone.visible = false; return; }
  const c = b.getCenter(new V3()), s = b.getSize(new V3());
  zone.position.set(c.x, 1.8, c.z); zone.scale.set(s.x + 1.4, 3.8, 4.4); zone.visible = true;
}

/* hotspot marker (optimizer temp_delta) */
const hotspot = new THREE.Group(); hotspot.visible = false; scene.add(hotspot);
{
  const glowTex = (() => {
    const c = document.createElement('canvas'); c.width = c.height = 128;
    const g = c.getContext('2d'); const gr = g.createRadialGradient(64, 64, 2, 64, 64, 62);
    gr.addColorStop(0, 'rgba(255,240,200,1)'); gr.addColorStop(0.25, 'rgba(255,120,60,0.9)'); gr.addColorStop(1, 'rgba(255,60,40,0)');
    g.fillStyle = gr; g.fillRect(0, 0, 128, 128); return new THREE.CanvasTexture(c);
  })();
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  sp.scale.set(2.4, 2.4, 1); hotspot.add(sp); hotspot.userData.sprite = sp;
}
