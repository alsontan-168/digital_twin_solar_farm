import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

/* Live 3D plant for the command-centre dashboard.
   Layout: 12 inverter blocks (4 × 3), each 3 rows × 6 strings = 216 strings. */
function init(host, D, opts = {}) {
  const W = () => host.clientWidth, H = () => host.clientHeight;
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
  catch (e) { host.innerHTML = '<p style="padding:20px;color:#a3adba">3D needs WebGL, which this browser has turned off.</p>'; return null; }
  renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
  renderer.setSize(W(), H());
  renderer.setClearColor(0x000000, 0);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.95;
  host.prepend(renderer.domElement);
  renderer.domElement.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;touch-action:none';

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0xe8c49a, 60, 160);
  const cam = new THREE.PerspectiveCamera(38, W() / H(), 0.5, 400);
  cam.position.set(24, 27, 38);
  const ctl = new OrbitControls(cam, renderer.domElement);
  ctl.target.set(2, 0, 1);
  ctl.enableDamping = true; ctl.dampingFactor = 0.08;
  ctl.minDistance = 18; ctl.maxDistance = 95;
  ctl.maxPolarAngle = Math.PI * 0.44; ctl.minPolarAngle = Math.PI * 0.12;
  ctl.autoRotate = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  ctl.autoRotateSpeed = 0.45;
  ctl.enablePan = false;
  ctl.addEventListener('start', () => { ctl.autoRotate = false; });

  scene.add(new THREE.HemisphereLight(0xcfe0ff, 0x5a6a2e, 1.0));
  const sun = new THREE.DirectionalLight(0xffd9a6, 2.8);
  sun.position.set(-34, 26, 14);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -40, right: 40, top: 30, bottom: -30, near: 1, far: 120 });
  scene.add(sun);
  const rim = new THREE.DirectionalLight(0xffc98a, 0.35); rim.position.set(30, 12, -30); scene.add(rim);

  // ground
  const ground = new THREE.Mesh(new THREE.CircleGeometry(90, 64), new THREE.MeshStandardMaterial({ color: 0x6b7a3a, roughness: 1 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
  const grid = new THREE.GridHelper(120, 60, 0x1aa3c4, 0x1aa3c4);
  grid.material.transparent = true; grid.material.opacity = 0.0; grid.visible = false; grid.position.y = 0.01; scene.add(grid);
  const pad = new THREE.Mesh(new THREE.PlaneGeometry(56, 34), new THREE.MeshStandardMaterial({ color: 0x8a8a62, roughness: 1 }));
  pad.rotation.x = -Math.PI / 2; pad.position.set(-1, 0.02, 1); pad.receiveShadow = true; scene.add(pad);

  // panel texture
  const cv = document.createElement('canvas'); cv.width = 256; cv.height = 96;
  const g = cv.getContext('2d');
  const grd = g.createLinearGradient(0, 0, 0, 96); grd.addColorStop(0, '#ffffff'); grd.addColorStop(1, '#c9d6ee');
  g.fillStyle = grd; g.fillRect(0, 0, 256, 96);
  g.strokeStyle = 'rgba(20,30,60,.55)'; g.lineWidth = 1.2;
  for (let x = 0; x <= 256; x += 256 / 11) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, 96); g.stroke(); }
  for (let y = 0; y <= 96; y += 48) { g.beginPath(); g.moveTo(0, y); g.lineTo(256, y); g.stroke(); }
  const ptex = new THREE.CanvasTexture(cv); ptex.colorSpace = THREE.SRGBColorSpace; ptex.anisotropy = 4;

  // strings
  const SW = 1.9, SD = 1.15, TILT = THREE.MathUtils.degToRad(12);
  const BX = 6 * (SW + 0.12) + 2.2, BZ = 3 * 2.0 + 1.6;
  const blockOrigin = (b) => { const c = b % 4, r = Math.floor(b / 4); return new THREE.Vector3(-1.5 * BX + c * BX, 0, -BZ + r * BZ); };
  const panelGeo = new THREE.BoxGeometry(SW, 0.05, SD);
  const panelMat = new THREE.MeshStandardMaterial({ map: ptex, metalness: 0.35, roughness: 0.32 });
  const panels = new THREE.InstancedMesh(panelGeo, panelMat, 216);
  panels.castShadow = true; panels.receiveShadow = true;
  const legGeo = new THREE.BoxGeometry(0.06, 1, 0.06);
  const legs = new THREE.InstancedMesh(legGeo, new THREE.MeshStandardMaterial({ color: 0x8a94a3, metalness: 0.6, roughness: 0.4 }), 432);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion().setFromEuler(new THREE.Euler(-TILT, 0, 0)), one = new THREE.Vector3(1, 1, 1);
  const pos = [];
  let li = 0;
  for (let b = 0; b < 12; b++) {
    const o = blockOrigin(b);
    for (let j = 0; j < 18; j++) {
      const col = j % 6, row = Math.floor(j / 6);
      const p = new THREE.Vector3(o.x + col * (SW + 0.12) + SW / 2, 0.85, o.z + row * 2.0);
      pos.push(p);
      m4.compose(p, q, one); panels.setMatrixAt(b * 18 + j, m4);
      for (const dz of [-0.4, 0.4]) {
        const h = 0.85 + (dz < 0 ? 0.08 : -0.08);
        m4.compose(new THREE.Vector3(p.x, h / 2, p.z + dz), new THREE.Quaternion(), new THREE.Vector3(1, h, 1));
        legs.setMatrixAt(li++, m4);
      }
    }
  }
  scene.add(panels, legs);

  const healthy = new THREE.Color('#3d64b4'), low = new THREE.Color('#ffb03a');
  const heat = (r) => r < 0.85 ? new THREE.Color('#ff5d5d') : r < 0.92 ? new THREE.Color('#f0a23a') : r < 0.97 ? new THREE.Color('#2c8f8a') : new THREE.Color('#2fb3a0');
  const tmp = new THREE.Color();
  let mode = 'panel';
  const paint = () => {
    for (let b = 0; b < 12; b++) for (let j = 0; j < 18; j++) {
      const r = D.ratios[b][j];
      if (r == null) tmp.set('#2a2f38');
      else if (mode === 'heat') tmp.copy(heat(r));
      else if (r < 0.9) tmp.copy(low);
      else tmp.copy(healthy).lerp(new THREE.Color('#5a86d6'), Math.max(0, Math.min(1, (r - 0.97) * 8)));
      panels.setColorAt(b * 18 + j, tmp);
    }
    panels.instanceColor.needsUpdate = true;
  };
  paint();

  // glow over hot strings
  const hotIdx = [];
  for (let b = 0; b < 12; b++) for (let j = 0; j < 18; j++) if (D.ratios[b][j] != null && D.ratios[b][j] < 0.9) hotIdx.push(b * 18 + j);
  const allIdx = Array.from({ length: 216 }, (_, i) => i);
  const glowMat = new THREE.MeshBasicMaterial({ color: 0xffa62b, transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false });
  const glowGeo = new THREE.PlaneGeometry(SW + 0.5, SD + 0.5);
  const glows = allIdx.map((i) => {
    const m = new THREE.Mesh(glowGeo, glowMat);
    m.rotation.x = -Math.PI / 2; m.position.copy(pos[i]).add(new THREE.Vector3(0, 0.12, 0)); m.visible = hotIdx.includes(i); scene.add(m); return m;
  });

  // inverters
  const invs = [];
  const cabGeo = new THREE.BoxGeometry(0.9, 1.6, 0.6);
  for (let b = 0; b < 12; b++) {
    const o = blockOrigin(b);
    const cab = new THREE.Mesh(cabGeo, new THREE.MeshStandardMaterial({ color: 0x4d5a6e, metalness: 0.5, roughness: 0.45 }));
    cab.position.set(o.x + 6 * (SW + 0.12) + 0.8, 0.8, o.z + 2.0);
    cab.castShadow = true; cab.userData.pick = { type: 'inverter', b }; scene.add(cab);
    const led = new THREE.Mesh(new THREE.SphereGeometry(0.12, 12, 12), new THREE.MeshBasicMaterial({ color: b === 8 ? 0xffb03a : 0x3fbf7f }));
    led.position.set(cab.position.x, 1.25, cab.position.z + 0.31); scene.add(led);
    invs.push({ cab, led, label: new THREE.Vector3(o.x + 3 * (SW + 0.12), 2.6, o.z - 0.9) });
  }

  // substation + ESS
  const sub = new THREE.Group(); sub.position.set(2.3 * BX + 1.5, 0, 3);
  const box = (w, h, d, c, x, y, z) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color: c, metalness: 0.4, roughness: 0.5 })); m.position.set(x, y, z); m.castShadow = true; sub.add(m); return m; };
  for (let k = 0; k < 3; k++) box(0.3, 1.4, 0.3, 0x8a94a3, -1 + k, 2.9, 4);
  const meterBox = box(3.2, 2.2, 2.4, 0x56647a, 0, 1.1, 4); meterBox.userData.pick = { type: 'meter' };
  const ess1 = box(4.6, 2.2, 1.8, 0x26775a, 0, 1.1, -2.2), ess2 = box(4.6, 2.2, 1.8, 0x26775a, 0, 1.1, 0.2);
  ess1.userData.pick = ess2.userData.pick = { type: 'ess' };
  const socBar = new THREE.Mesh(new THREE.BoxGeometry(4.6 * 0.48, 0.18, 0.05), new THREE.MeshBasicMaterial({ color: 0x7be0a6 }));
  socBar.position.set(-4.6 / 2 + 4.6 * 0.24, 1.7, 1.13); sub.add(socBar);
  const socBar2 = socBar.clone(); socBar2.position.z = -1.27; sub.add(socBar2);
  scene.add(sub);
  // environmental monitor EMI-01: mast, pyranometers, temperature shield, cup anemometer and wind vane
  const emi = new THREE.Group(); emi.position.set(-1.5 * BX - 4.5, 0, BZ + 4.5); emi.rotation.y = 0.5; scene.add(emi);
  const eM = (geo, c, x, y, z, o = {}) => { const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: c, metalness: 0.4, roughness: 0.45, ...o })); m.position.set(x, y, z); m.castShadow = true; emi.add(m); return m; };
  eM(new THREE.BoxGeometry(1, 0.2, 1), 0xa3a39b, 0, 0.1, 0);
  eM(new THREE.CylinderGeometry(0.06, 0.08, 4.2, 10), 0xb9bfc6, 0, 2.2, 0, { metalness: 0.75 });
  eM(new THREE.BoxGeometry(0.6, 0.75, 0.3), 0xdfe2e5, 0, 1.45, 0.2);
  const eLed = eM(new THREE.BoxGeometry(0.07, 0.07, 0.02), 0x36e08a, 0.2, 1.72, 0.36, { emissive: 0x36e08a, emissiveIntensity: 1.2 });
  eM(new THREE.BoxGeometry(2.1, 0.07, 0.07), 0xb9bfc6, 0, 3.9, 0, { metalness: 0.75 });
  for (const [x, tl] of [[-0.9, 0], [-0.5, -0.21]]) { const d = eM(new THREE.CylinderGeometry(0.17, 0.17, 0.05, 20), 0xf2f3f1, x, 4.0, 0); d.rotation.x = tl; const gl = eM(new THREE.SphereGeometry(0.07, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2), 0xe8f4ff, x, 4.04, 0, { transparent: true, opacity: 0.6 }); gl.rotation.x = tl; }
  for (let i = 0; i < 6; i++) eM(new THREE.CylinderGeometry(0.15, 0.19, 0.04, 18), 0xf2f3f1, 0.55, 3.25 + i * 0.07, 0);
  eM(new THREE.CylinderGeometry(0.025, 0.025, 0.7, 8), 0xb9bfc6, 1.0, 4.25, 0);
  const eCups = new THREE.Group(); eCups.position.set(1.0, 4.62, 0); emi.add(eCups);
  for (let i = 0; i < 3; i++) { const a = (i * Math.PI * 2) / 3; const c = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8, 0, Math.PI * 2, 0, Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0xf2f3f1 })); c.position.set(Math.cos(a) * 0.3, 0, Math.sin(a) * 0.3); c.rotation.set(0, -a, Math.PI / 2); eCups.add(c); const r = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.02, 0.02), new THREE.MeshStandardMaterial({ color: 0x2b2f35 })); r.position.set(Math.cos(a) * 0.15, 0, Math.sin(a) * 0.15); r.rotation.y = -a; eCups.add(r); }
  eM(new THREE.CylinderGeometry(0.025, 0.03, 0.9, 8), 0xb9bfc6, 0, 4.6, 0);
  const eVane = new THREE.Group(); eVane.position.set(0, 5.08, 0); emi.add(eVane);
  { const bar = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.03, 0.03), new THREE.MeshStandardMaterial({ color: 0x2b2f35 })); eVane.add(bar);
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.2, 0.02), new THREE.MeshStandardMaterial({ color: 0xf2f3f1 })); fin.position.x = -0.4; eVane.add(fin);
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.045, 0.15, 8), new THREE.MeshStandardMaterial({ color: 0x2b2f35 })); nose.position.x = 0.48; nose.rotation.z = -Math.PI / 2; eVane.add(nose); }
  const eHit = new THREE.Mesh(new THREE.CylinderGeometry(1.2, 1.2, 5.4, 10), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
  eHit.position.y = 2.7; eHit.userData.pick = { type: 'emi' }; emi.add(eHit);
  let eYaw = 0;
  const subPt = new THREE.Vector3().copy(sub.position).add(new THREE.Vector3(0, 0.25, 4));

  // cables with energy particles
  const flows = [];
  const pMat = new THREE.MeshBasicMaterial({ color: 0xffc23d, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false });
  const pGeo = new THREE.SphereGeometry(0.11, 8, 8);
  invs.forEach((iv, b) => {
    const a = new THREE.Vector3(iv.cab.position.x, 0.25, iv.cab.position.z);
    const mid = new THREE.Vector3(a.x, 0.25, 9.6);
    const pts = [a, mid, new THREE.Vector3(subPt.x - 3, 0.25, 9.6), subPt];
    const curve = new THREE.CatmullRomCurve3(pts, false, 'catmullrom', 0.05);
    const line = new THREE.Mesh(new THREE.TubeGeometry(curve, 60, 0.05, 6), new THREE.MeshBasicMaterial({ color: 0x3a3f46, transparent: true, opacity: 0.55 }));
    scene.add(line);
    for (let k = 0; k < 3; k++) { const s = new THREE.Mesh(pGeo, pMat); scene.add(s); flows.push({ curve, s, t: (k / 3 + b * 0.07) % 1, sp: b === 8 ? 0.05 : 0.06 }); }
  });

  // trees around the plant (as in the 3D farm)
  {
    const trunkG = new THREE.CylinderGeometry(0.12, 0.18, 1.6, 6), crownG = new THREE.IcosahedronGeometry(1, 1);
    const trunkM = new THREE.MeshStandardMaterial({ color: 0x6b4a2e, roughness: 0.9 }), crownM = new THREE.MeshStandardMaterial({ color: 0x86a64a, roughness: 0.85, flatShading: true });
    const N = 46, trunks = new THREE.InstancedMesh(trunkG, trunkM, N), crowns = new THREE.InstancedMesh(crownG, crownM, N);
    const mm = new THREE.Matrix4(), cc = new THREE.Color();
    for (let i = 0; i < N; i++) {
      const a = (i / N) * Math.PI * 2 + Math.sin(i * 7.3) * 0.08, rx = 44 + Math.sin(i * 3.1) * 5, rz = 30 + Math.cos(i * 2.3) * 4;
      const x = Math.cos(a) * rx + 4, z = Math.sin(a) * rz + 1, sc = 1.3 + ((i * 37) % 10) / 10;
      mm.compose(new THREE.Vector3(x, 0.8 * sc, z), new THREE.Quaternion(), new THREE.Vector3(sc, sc, sc)); trunks.setMatrixAt(i, mm);
      mm.compose(new THREE.Vector3(x, 2.1 * sc, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(0, i, 0)), new THREE.Vector3(sc * 1.4, sc * 1.25, sc * 1.4)); crowns.setMatrixAt(i, mm);
      crowns.setColorAt(i, cc.set(i % 3 ? '#86a64a' : '#9ab858'));
    }
    trunks.castShadow = crowns.castShadow = true; scene.add(trunks, crowns);
  }

  // drone over INV-09 hot strings
  const hc = new THREE.Vector3(); hotIdx.forEach((i) => hc.add(pos[i])); hc.divideScalar(Math.max(1, hotIdx.length));
  const drone = new THREE.Group();
  const dMat = new THREE.MeshStandardMaterial({ color: 0xe9eefb, metalness: 0.3, roughness: 0.4 });
  const body = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.22, 0.9), dMat); drone.add(body);
  const rotors = [];
  for (const [x, z] of [[-0.7, -0.7], [0.7, -0.7], [-0.7, 0.7], [0.7, 0.7]]) {
    const arm = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.06, 1.1), dMat); arm.position.set(x / 2, 0, z / 2); arm.lookAt(0, 0, 0); drone.add(arm);
    const r = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.02, 0.08), new THREE.MeshBasicMaterial({ color: 0xcfd6e2 })); r.position.set(x, 0.14, z); drone.add(r); rotors.push(r);
  }
  const eye = new THREE.Mesh(new THREE.SphereGeometry(0.09, 10, 10), new THREE.MeshBasicMaterial({ color: 0xff5d5d })); eye.position.set(0, -0.08, 0.46); drone.add(eye);
  const coneH = 5.2;
  const cone = new THREE.Mesh(new THREE.ConeGeometry(3.4, coneH, 40, 1, true), new THREE.MeshBasicMaterial({ color: 0xffd08a, transparent: true, opacity: 0.12, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
  cone.position.y = -coneH / 2; drone.add(cone);
  drone.position.set(hc.x, 6.4, hc.z);
  drone.traverse((o) => { o.userData.pick = { type: 'drone' }; });
  cone.userData.pick = null;
  scene.add(drone);
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.9, 1.05, 48), new THREE.MeshBasicMaterial({ color: 0xffb03a, transparent: true, opacity: 0.8, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
  ring.rotation.x = -Math.PI / 2; ring.position.set(hc.x, 1.15, hc.z); scene.add(ring);

  // HTML labels
  const lay = document.createElement('div'); lay.className = 'lbls'; host.appendChild(lay);
  const fmt = (n) => Math.round(n).toLocaleString('en');
  const labels = invs.map((iv, b) => {
    const el = document.createElement('span'); el.className = 'lb' + (b === 8 ? ' warn' : '');
    el.textContent = `INV-${String(b + 1).padStart(2, '0')} · ${Math.round(D.invp[b])} kW`; lay.appendChild(el); return { el, p: iv.label };
  });
  const extra = [
    { t: `GRID ${fmt(D.grid[D.grid.length - 1])} kW`, c: ' grid', p: new THREE.Vector3(sub.position.x, 4.6, sub.position.z + 4) },
    { t: 'ESS 48% · +250 kW', c: ' ess', p: new THREE.Vector3(sub.position.x+1, 3.0, sub.position.z - 3.5) },
    { t: 'Drone D-02 · standing by', c: ' dr', p: new THREE.Vector3(hc.x, 7.3, hc.z) },
    { t: 'EMI-01 · — W/m²', c: ' emi', p: new THREE.Vector3(emi.position.x, 6.1, emi.position.z) },
  ].map((e) => { const el = document.createElement('span'); el.className = 'lb' + e.c; el.textContent = e.t; lay.appendChild(el); return { el, p: e.p }; });
  const allLabels = labels.concat(extra);
  const v = new THREE.Vector3();
  const placeLabels = () => {
    const w = W(), h = H();
    for (const L of allLabels) {
      v.copy(L.p).project(cam);
      const vis = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
      L.el.style.opacity = vis ? 1 : 0;
      L.el.style.transform = `translate(${((v.x + 1) / 2 * w).toFixed(1)}px,${((1 - v.y) / 2 * h).toFixed(1)}px) translate(-50%,-50%)`;
    }
  };

  // hover
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  const tip = opts.tip;
  renderer.domElement.addEventListener('pointermove', (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, cam);
    const hit = ray.intersectObject(panels)[0];
    if (!hit) { const h2 = ray.intersectObjects(pickables.slice(1), true)[0]; renderer.domElement.style.cursor = h2 ? 'pointer' : ''; if (tip) tip.style.opacity = 0; return; }
    if (!tip) { if (tip) tip.style.opacity = 0; renderer.domElement.style.cursor = ''; return; }
    const id = hit.instanceId, b = Math.floor(id / 18), j = id % 18, ratio = D.ratios[b][j];
    tip.innerHTML = `<b class="mono">INV-${String(b + 1).padStart(2, '0')}.PV${String(j + 1).padStart(2, '0')}</b><br>${ratio == null ? 'no data' : Math.round(ratio * 100) + '% of peers'}${ratio != null && ratio < 0.9 ? ' · <span style="color:#ffd08a">low</span>' : ''}`;
    tip.style.left = (e.clientX - r.left) + 'px'; tip.style.top = (e.clientY - r.top) + 'px'; tip.style.opacity = 1;
    renderer.domElement.style.cursor = 'pointer';
  });
  renderer.domElement.addEventListener('pointerleave', () => { if (tip) tip.style.opacity = 0; });

  // camera focus animation
  let fly = null;
  // selection
  const selBox = new THREE.Mesh(new THREE.BoxGeometry(SW + 0.3, 0.3, SD + 0.3), new THREE.MeshBasicMaterial({ color: 0x4cc3dd, wireframe: false, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }));
  const selEdge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)), new THREE.LineBasicMaterial({ color: 0xffffff }));
  selBox.visible = selEdge.visible = false; scene.add(selBox, selEdge);
  const pickables = [panels];
  scene.traverse((o) => { if (o.userData && o.userData.pick) pickables.push(o); });
  const select = (hit) => {
    if (!hit) { selBox.visible = selEdge.visible = false; opts.onSelect && opts.onSelect(null); return; }
    let info, center = new THREE.Vector3(), size = new THREE.Vector3(1, 1, 1);
    if (hit.object === panels) {
      const id = hit.instanceId; info = { type: 'string', b: Math.floor(id / 18), j: id % 18 };
      center.copy(pos[id]); selBox.position.copy(center); selBox.quaternion.copy(q); selBox.visible = true;
      size.set(SW + 0.3, 0.35, SD + 0.3); selEdge.quaternion.copy(q);
    } else {
      let o = hit.object; while (o && !(o.userData && o.userData.pick)) o = o.parent;
      info = o.userData.pick; selBox.visible = false;
      const bb = new THREE.Box3().setFromObject(info.type === 'drone' ? body : info.type === 'ess' ? sub : info.type === 'emi' ? emi : o);
      if (info.type === 'drone') bb.expandByScalar(0.9);
      if (info.type === 'ess') bb.setFromObject(ess1).union(new THREE.Box3().setFromObject(ess2));
      bb.getCenter(center); bb.getSize(size).multiplyScalar(1.12); selEdge.quaternion.identity();
    }
    selEdge.position.copy(center); selEdge.scale.copy(size); selEdge.visible = true;
    ctl.autoRotate = false;
    const dir = cam.position.clone().sub(ctl.target).normalize();
    const dist = info.type === 'string' ? 16 : 20;
    const right = new THREE.Vector3().crossVectors(dir, new THREE.Vector3(0, 1, 0)).normalize().multiplyScalar(-dist * 0.2);
    const tt = center.clone().add(right);
    fly = { t0: performance.now(), d: 1000, fp: cam.position.clone(), ft: ctl.target.clone(), tt, tp: tt.clone().add(dir.multiplyScalar(dist)) };
    opts.onSelect && opts.onSelect(info);
  };
  let down = null;
  renderer.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, cam);
    const hit = ray.intersectObjects(pickables, true).find((h) => h.object === panels || (() => { let o = h.object; while (o) { if (o.userData && o.userData.pick) return true; o = o.parent; } return false; })());
    select(hit || null);
  });

  const focus = (which) => {
    ctl.autoRotate = false;
    selBox.visible = selEdge.visible = false;
    let tgt = null;
    if (which === 'issue') { const idx = []; for (let i = 0; i < 216; i++) if (glows[i].visible) idx.push(i); if (idx.length) { tgt = new THREE.Vector3(); idx.forEach((i) => tgt.add(pos[i])); tgt.divideScalar(idx.length); } }
    else if (typeof which === 'number') tgt = pos[which].clone();
    const to = tgt ? { t: tgt.clone().setY(0.8), p: tgt.clone().add(new THREE.Vector3(9, 11, 14)) } : { t: new THREE.Vector3(0, 0, 2), p: new THREE.Vector3(24, 27, 38) };
    fly = { t0: performance.now(), d: 1400, fp: cam.position.clone(), ft: ctl.target.clone(), tp: to.p, tt: to.t };
  };

  const ro = new ResizeObserver(() => { if (!W()) return; renderer.setSize(W(), H()); cam.aspect = W() / H(); cam.updateProjectionMatrix(); });
  ro.observe(host);

  const clock = new THREE.Clock();
  let running = true;
  const tick = () => {
    if (!running) return;
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, clock.getDelta()), t = clock.elapsedTime;
    selEdge.material.opacity = 1; selBox.material.opacity = 0.25 + 0.15 * Math.sin(t * 4);
    if (fly) {
      const k = Math.min(1, (performance.now() - fly.t0) / fly.d), e = 1 - (1 - k) ** 3;
      cam.position.lerpVectors(fly.fp, fly.tp, e); ctl.target.lerpVectors(fly.ft, fly.tt, e);
      if (k >= 1) fly = null;
    }
    ctl.update();
    glowMat.opacity = 0.25 + 0.3 * (0.5 + 0.5 * Math.sin(t * 3.2));
    drone.position.set(hc.x + Math.sin(t * 0.7) * 1.5, 6.4 + Math.sin(t * 1.6) * 0.25, hc.z);
    drone.rotation.y = Math.sin(t * 0.5) * 0.4;
    rotors.forEach((r, i) => { r.rotation.y += (i % 2 ? 1 : -1) * dt * 40; });
    cone.material.opacity = 0.08 + 0.06 * (0.5 + 0.5 * Math.sin(t * 2));
    const s = (t * 0.6) % 1; ring.scale.setScalar(1 + s * 3.2); ring.material.opacity = 0.8 * (1 - s);
    for (const f of flows) { f.t = (f.t + dt * f.sp) % 1; f.s.position.copy(f.curve.getPointAt(f.t)); }
    { const em = D.emi || {}; eCups.rotation.y -= dt * (1.5 + (em.ws || 2) * 2.4);
      const want = Math.PI / 2 - ((em.wd != null ? em.wd : 200) * Math.PI) / 180 - emi.rotation.y + Math.sin(t * 1.4) * 0.06;
      let d = want - eYaw; d = Math.atan2(Math.sin(d), Math.cos(d)); eYaw += d * (1 - Math.exp(-dt * 2)); eVane.rotation.y = eYaw;
      eLed.material.emissiveIntensity = Math.sin(t * 4) > 0.6 ? 1.6 : 0.4; }
    renderer.render(scene, cam);
    placeLabels();
  };
  tick();

  return {
    get cam() { return cam; }, get ctl() { return ctl; },
    setMode(m) { mode = m; paint(); },
    focus,
    selectString(b, j) { select({ object: panels, instanceId: b * 18 + j }); },
    clear() { select(null); },
    refresh(live) {
      paint();
      for (let i = 0; i < 216; i++) { const r = D.ratios[Math.floor(i / 18)][i % 18]; glows[i].visible = r != null && r < 0.9; }
      const stc = (s) => s === 512 ? 0x3fbf7f : s === 513 ? 0x5fa0ff : s === 514 ? 0xffb03a : s === 45056 ? 0x6f7a89 : s === 40960 ? 0x3a4556 : 0xff5d5d;
      invs.forEach((iv, b) => {
        const st = D.invst ? D.invst[b] : 512, p = D.invp[b];
        iv.led.material.color.setHex(D.inv && D.inv[b] && D.inv[b].t >= 70 && st === 512 ? 0xffb03a : stc(st));
        const lowN = D.ratios[b].filter((r) => r != null && r < 0.9).length;
        labels[b].el.textContent = st === 45056 ? `INV-${String(b + 1).padStart(2, '0')} · no data` : `INV-${String(b + 1).padStart(2, '0')} · ${Math.round(p || 0)} kW`;
        labels[b].el.className = 'lb' + (lowN || st !== 512 || (D.inv && D.inv[b] && D.inv[b].t >= 70) ? ' warn' : '');
      });
      const tg = D.droneTargets || [];
      if (tg.length) { hc.set(0, 0, 0); tg.forEach((i) => hc.add(pos[i])); hc.divideScalar(tg.length); ring.position.set(hc.x, 1.15, hc.z); extra[2].p.set(hc.x, 7.3, hc.z); }
      [drone, ring].forEach((o) => { o.visible = tg.length > 0; });
      extra[2].el.style.display = tg.length ? '' : 'none';
      extra[2].el.textContent = D.droneLabel || 'Drone';
      extra[0].el.textContent = `GRID ${fmt(D.grid[D.grid.length - 1])} kW`;
      if (D.emi) extra[3].el.textContent = `EMI-01 · ${D.emi.irr == null ? '—' : Math.round(D.emi.irr)} W/m²`;
      extra[1].el.textContent = `ESS ${Math.round(D.ess.soc)}% · ${D.ess.p > 0 ? '+' : ''}${Math.round(D.ess.p)} kW`;
      socBar.scale.x = socBar2.scale.x = Math.max(0.02, D.ess.soc / 48);
      socBar.position.x = socBar2.position.x = -2.3 + 2.3 * D.ess.soc / 100;
    },
    pickType(t) { const o = pickables.find((p) => p.userData.pick && p.userData.pick.type === t); if (o) select({ object: o }); },
    resume() { if (!running) { running = true; clock.getDelta(); tick(); } },
    pause() { running = false; },
  };
}

export { init };
