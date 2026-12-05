#!/usr/bin/env python3
"""Builds src/farm/main.js from the original 3D prototype (src/farm/base_main.js, kept verbatim)
plus the data-driven fragments in src/farm/frag_*.js. Re-run after editing a fragment."""
import os, re
HERE = os.path.dirname(os.path.abspath(__file__))
F = os.path.join(HERE, '..', 'src', 'farm')
src = open(os.path.join(F, 'base_main.js')).read().split('\n')

def sec(a, b):  # 1-based inclusive line range of the original file
    return '\n'.join(src[a - 1:b])

def find(marker):
    for i, l in enumerate(src):
        if l.startswith(marker):
            return i + 1
    raise SystemExit('marker not found: ' + marker)

L = {m: find('/* ---------------- ' + m) for m in ['solar arrays', 'buildings', 'sim clock', 'picking', 'camera focus', 'post-processing', 'per-frame']}
frag = lambda n: open(os.path.join(F, f'frag_{n}.js')).read()

head = sec(1, L['solar arrays'] - 1)
head = head.replace("img.src = window.__GRASS_URI || '';", "img.src = window.__GRASS_URI || 'assets/grass1024.jpg';")
head = head.replace("const $ = (id) => document.getElementById(id);",
                    "const $ = (id) => document.getElementById(id);\n"
                    "import { api, CFG, items, normId, parseStr, invId } from '../shared/api.js';\n"
                    "import { bus } from '../shared/bus.js';\n"
                    "import { clock, hhmm, dayLabel, tsHHMM, isoLocal, dayStartMs } from '../shared/clock.js';\n"
                    "import { connectEvents, sseState } from '../shared/sse.js';\n"
                    "import { store, startStore, refreshAll, invState, stringRatio, STATE_LABEL, fmt, agentKey } from '../shared/store.js';\n"
                    "import { createReplay } from '../shared/replay.js';\n"
                    "import { createDirector, createShotQueue } from '../shared/director.js';\n"
                    "import { decisionOf } from '../shared/text.js';\n"
                    "import { clay } from '../shared/avatar.js';\n"
                    "import { createWeatherFx, fxFromWeather, sound } from '../shared/weatherfx.js';\n"
                    "import { chipText, pickToInfo, infoToPick } from '../shared/mapLink.js';")
mid = sec(L['buildings'], L['sim clock'] - 1)
mid = mid.replace("""  if (!window.__XBOT_B64) return;
  try {
    const bin = atob(window.__XBOT_B64);
    const buf = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
    new GLTFLoader().parse(buf.buffer, '', (gltf) => { for (const a of agents) attachModel(a, gltf); }, (e) => console.error(e));
  } catch (e) { console.error(e); }""", """  const parse = (buf) => new GLTFLoader().parse(buf, '', (gltf) => { for (const a of agents) attachModel(a, gltf); }, (e) => console.error(e));
  if (window.__XBOT_B64) {
    const bin = atob(window.__XBOT_B64); const buf = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
    parse(buf.buffer); return;
  }
  fetch('assets/Xbot.glb').then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(r.status))).then(parse).catch((e) => console.warn('Xbot.glb not loaded, using built-in characters', e));""")
assert "fetch('assets/Xbot.glb')" in mid
# agent tool lists = real tool names from roles.json
mid = mid.replace("tools: ['list_approvals', 'decide_approval', 'get_incident', 'estimate_loss', 'get_energy_report', '+11 more'],",
                  "tools: ['list_approvals', 'decide_approval', 'get_incident', 'estimate_loss', 'get_energy_report', 'get_vendor_ticket', '+10 more'],")
mid = mid.replace("tools: ['get_inverter_strings', 'rank_strings', 'query_history', 'estimate_loss', 'get_optimizers', 'handoff', '+12 more'],",
                  "tools: ['get_inverter_strings', 'rank_strings', 'query_history', 'estimate_loss', 'get_optimizers', 'rank_optimizers', 'handoff', '+11 more'],")
mid = mid.replace("tools: ['list_assets', 'get_weather_forecast', 'create_task', 'get_task', 'handoff', '+8 more'],",
                  "tools: ['list_assets', 'get_weather_current', 'get_weather_forecast', 'create_task', 'create_vendor_ticket', 'handoff', '+7 more'],")
# ---- characters styled after the clay avatars (Wei Jie: teal shirt + glasses, Ravi: orange shirt, yellow hard hat and vest,
#      moustache, Aisyah: purple top + lilac hijab). The procedural rigs replace the Xbot mannequins.
EARS = "  for (const s of [-1, 1]) add(head, new THREE.SphereGeometry(0.02, 10, 8), skin, s * 0.09, 0, 0).scale.set(0.5, 1, 0.8);"
assert EARS in mid
mid = mid.replace(EARS, EARS + """
  const eyeM = M('#22202a', 0.3);
  for (const s of [-1, 1]) add(head, new THREE.SphereGeometry(0.011, 10, 8), eyeM, s * 0.034, 0.014, 0.088).scale.set(1, 1.25, 0.6);
  if (cfg.mus) { const mu = add(head, new THREE.CapsuleGeometry(0.009, 0.04, 4, 8), M('#2a1f1a', 0.7), 0, -0.04, 0.093); mu.rotation.z = Math.PI / 2; }""")
HELMET_END = "    add(head, new THREE.BoxGeometry(0.02, 0.025, 0.2), hm, 0, 0.145, -0.005);\n  }"
assert HELMET_END in mid
mid = mid.replace(HELMET_END, """    add(head, new THREE.BoxGeometry(0.02, 0.025, 0.2), hm, 0, 0.145, -0.005);
  } else if (cfg.style === 'hijab') {
    const hj = M(cfg.hair, 0.8, { side: THREE.DoubleSide }), hjd = M(cfg.hijabDark || cfg.hair, 0.8, { side: THREE.DoubleSide });
    // wrap round the head with the face left open, a crown over the forehead, and a drape over neck and shoulders
    const wrap = add(head, new THREE.SphereGeometry(0.114, 36, 20, Math.PI / 2 + 0.95, Math.PI * 2 - 1.9, 0, Math.PI * 0.86), hj, 0, -0.004, -0.006); wrap.scale.set(0.95, 1.14, 1.04);
    const crown = add(head, new THREE.SphereGeometry(0.116, 36, 10, 0, Math.PI * 2, 0, Math.PI * 0.3), hjd, 0, -0.002, -0.004); crown.scale.set(0.95, 1.14, 1.04);
    const dp = [[0.07, 1.66], [0.095, 1.57], [0.15, 1.5], [0.2, 1.44], [0.215, 1.35], [0.19, 1.27]].map((q) => new THREE.Vector2(q[0], q[1]));
    add(body, new THREE.LatheGeometry(dp, 36), hj, 0, 0, 0).scale.z = 0.8;
  }""")
AG_OLD = [
 "cfg: { style: 'bun', skin: '#e9c3a6', hair: '#2b1f1a', top: '#2f3341', pants: '#262931', shoes: '#1d1e22', prop: 'tablet', accent: '#8b74e8' },",
 "cfg: { style: 'short', skin: '#e2b897', hair: '#16171b', top: '#24434d', pants: '#3a4252', shoes: '#ecebe6', prop: 'laptop' },",
 "cfg: { style: 'helmet', skin: '#b98260', hair: '#221a15', top: '#4a5262', pants: '#5b5444', shoes: '#4b3a2a', prop: 'remote', vest: '#ef7d22', helmet: '#f3f2ed' },"]
AG_NEW = [
 "cfg: { style: 'hijab', skin: '#e3ad86', hair: '#9b7cf0', hijabDark: '#8a6ae6', top: '#7c5ce0', pants: '#2d2840', shoes: '#1d1e22', prop: 'tablet' },",
 "cfg: { style: 'short', skin: '#f2c9a2', hair: '#2a2420', top: '#1aa3c4', pants: '#2c3440', shoes: '#ecebe6', prop: 'laptop' },",
 "cfg: { style: 'helmet', skin: '#b0734b', hair: '#221a15', top: '#f08a24', pants: '#4a4f5a', shoes: '#4b3a2a', prop: 'remote', vest: '#ffd23d', helmet: '#ffc23d', mus: true },"]
for o, n in zip(AG_OLD, AG_NEW):
    assert o in mid, o
    mid = mid.replace(o, n)
cam = sec(L['camera focus'], L['post-processing'] - 1)
cam = cam.replace("const want = focus.agent.root.position.clone().add(new V3(0, 1.5, 0));",
                  "const want = focus.agent ? focus.agent.root.position.clone().add(new V3(0, 1.5, 0)) : focus.point.clone();")
cam = cam.replace("dir.setLength(len + (9 - len) *", "dir.setLength(len + ((focus.dist || 9) - len) *")
cam = cam.replace("const want = cardAgent && wide ?", "const want = (cardAgent || cardInfo) && wide ?")
assert 'focus.point' in cam and 'cardInfo' in cam
post = sec(L['post-processing'], L['per-frame'] - 1)
perframe = sec(L['per-frame'], len(src))
cut = perframe.index('let lastClock')
perframe = perframe[:cut]
perframe = perframe.replace('const T = simT;', 'const T = realT;').replace("simT > a.bubble.until", "realT > a.bubble.until")
assert 'simT' not in perframe

out = '\n'.join([head, frag('arrays'), mid, frag('director'), frag('emi'), frag('dashmode'), frag('picking'), cam, post, perframe, frag('frame')])
open(os.path.join(F, 'main.js'), 'w').write(out)
print('farm main.js', len(out))
