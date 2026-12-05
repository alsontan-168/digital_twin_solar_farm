// Screen-space weather effects layered over a 3D view: rain streaks, a storm veil, lightning bolts,
// flashes and thunder (WebAudio, starts after the first user gesture; mute state is remembered).
// Usage: const fx = createWeatherFx(hostEl, { fixed, isActive, onFlash }); fx.set({ rain, storm, wind, dark });

let actx = null, master = null, muted = false;
try { muted = localStorage.getItem('vsf.mute') === '1'; } catch (e) { /* storage unavailable */ }
const unlock = () => {
  try {
    if (!actx) { actx = new (window.AudioContext || window.webkitAudioContext)(); master = actx.createGain(); master.gain.value = muted ? 0 : 0.55; master.connect(actx.destination); }
    if (actx.state === 'suspended') actx.resume();
  } catch (e) { /* no audio */ }
};
addEventListener('pointerdown', unlock, { capture: true }); addEventListener('keydown', unlock, { capture: true });

export const sound = {
  get muted() { return muted; },
  toggle() { muted = !muted; try { localStorage.setItem('vsf.mute', muted ? '1' : '0'); } catch (e) { /* ignore */ } if (master) master.gain.value = muted ? 0 : 0.55; return muted; },
};

let noiseBuf = null;
function noise() {
  if (noiseBuf) return noiseBuf;
  const n = actx.sampleRate * 5; noiseBuf = actx.createBuffer(1, n, actx.sampleRate);
  const d = noiseBuf.getChannelData(0); let b = 0;
  for (let i = 0; i < n; i++) { b = 0.97 * b + 0.03 * (Math.random() * 2 - 1); d[i] = b * 6 + (Math.random() * 2 - 1) * 0.15; } // brown-ish
  return noiseBuf;
}
function thunder(dist) { // dist 0 (overhead) .. 1 (far)
  if (!actx || actx.state !== 'running' || muted) return;
  const t = actx.currentTime, dur = 2.6 + dist * 2.2;
  const src = actx.createBufferSource(); src.buffer = noise(); src.playbackRate.value = 0.85 + Math.random() * 0.3;
  const lp = actx.createBiquadFilter(); lp.type = 'lowpass';
  lp.frequency.setValueAtTime(dist < 0.35 ? 2200 : 900, t); lp.frequency.exponentialRampToValueAtTime(110, t + dur);
  const g = actx.createGain(); const peak = 0.9 - dist * 0.5;
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(peak, t + (dist < 0.35 ? 0.02 : 0.25));
  // rolling: a few swells while it decays
  let tt = t + 0.3;
  while (tt < t + dur - 0.4) { g.gain.linearRampToValueAtTime(peak * (0.25 + Math.random() * 0.5), tt); tt += 0.25 + Math.random() * 0.5; }
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  src.connect(lp); lp.connect(g); g.connect(master);
  src.start(t, Math.random() * 1.5, dur + 0.1);
}
function rainHiss(level) { // continuous rain noise, follows rain intensity
  if (!actx) return null;
  if (!rainHiss.node) {
    const src = actx.createBufferSource(); src.buffer = noise(); src.loop = true;
    const hp = actx.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 900;
    const lp = actx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 7000;
    const g = actx.createGain(); g.gain.value = 0;
    src.connect(hp); hp.connect(lp); lp.connect(g); g.connect(master); src.start();
    rainHiss.node = g;
  }
  rainHiss.node.gain.setTargetAtTime(level * 0.06, actx.currentTime, 0.8);
  return rainHiss.node;
}

export function createWeatherFx(host, opts = {}) {
  const cv = document.createElement('canvas');
  cv.setAttribute('aria-hidden', 'true');
  cv.style.cssText = `position:${opts.fixed ? 'fixed' : 'absolute'};inset:0;width:100%;height:100%;pointer-events:none;z-index:${opts.z ?? 5}`;
  host.appendChild(cv);
  const g = cv.getContext('2d');
  const S = { rain: 0, storm: false, wind: 0, dark: 0 };
  const cur = { rain: 0, dark: 0 };
  const N = 1100, drops = [];
  for (let i = 0; i < N; i++) drops.push({ x: Math.random(), y: Math.random(), z: Math.random(), r: Math.random() });
  let bolt = null, flash = 0, nextStrike = 2 + Math.random() * 3, last = performance.now(), W = 0, H = 0, dpr = 1;
  const active = () => (opts.isActive ? opts.isActive() : true);

  function resize() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    const r = cv.getBoundingClientRect(); W = r.width; H = r.height;
    cv.width = Math.max(1, Math.round(W * dpr)); cv.height = Math.max(1, Math.round(H * dpr));
  }
  resize(); addEventListener('resize', resize);
  if (window.ResizeObserver) new ResizeObserver(resize).observe(host);

  function makeBolt() {
    const x0 = W * (0.15 + Math.random() * 0.7), yEnd = H * (0.45 + Math.random() * 0.3);
    const main = [[x0, -10]]; let x = x0, y = -10;
    const branches = [];
    while (y < yEnd) {
      y += 8 + Math.random() * 22; x += (Math.random() - 0.5) * 34;
      main.push([x, y]);
      if (Math.random() < 0.16) {
        const br = [[x, y]]; let bx = x, by = y; const dir = Math.random() < 0.5 ? -1 : 1, len = 3 + Math.random() * 6;
        for (let k = 0; k < len; k++) { by += 8 + Math.random() * 16; bx += dir * (6 + Math.random() * 16); br.push([bx, by]); }
        branches.push(br);
      }
    }
    return { main, branches, t: 0, life: 0.55 };
  }
  function strike() {
    bolt = makeBolt(); flash = 1;
    const dist = Math.random();
    setTimeout(() => active() && thunder(dist), 250 + dist * 2200);
    if (opts.onFlash) opts.onFlash(1);
  }
  const path = (pts) => { g.beginPath(); g.moveTo(pts[0][0], pts[0][1]); for (const p of pts) g.lineTo(p[0], p[1]); g.stroke(); };

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    if (!active()) { g.clearRect(0, 0, cv.width, cv.height); rainHiss(0); return; }
    cur.rain += (S.rain - cur.rain) * (1 - Math.exp(-dt * 1.5));
    cur.dark += (S.dark - cur.dark) * (1 - Math.exp(-dt * 1.0));
    rainHiss(cur.rain);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    // storm veil: darker, bluer light
    if (cur.dark > 0.01) { g.fillStyle = `rgba(28,36,50,${0.38 * cur.dark})`; g.fillRect(0, 0, W, H); }
    // rain streaks in three depth layers
    const n = Math.round(N * cur.rain);
    if (n > 0) {
      const slant = 0.12 + S.wind * 0.35;
      g.lineCap = 'round';
      for (let L = 0; L < 3; L++) {
        const zl = L / 2; // 0 far .. 1 near
        g.strokeStyle = `rgba(${200 + zl * 30},${212 + zl * 25},${230 + zl * 20},${0.22 + zl * 0.3})`;
        g.lineWidth = 0.7 + zl * 1.3;
        g.beginPath();
        for (let i = L; i < n; i += 3) {
          const d = drops[i], sp = (0.9 + zl * 1.6 + d.r * 0.4) * (0.9 + cur.rain * 0.5);
          d.y += sp * dt; d.x += sp * dt * slant * (H / Math.max(W, 1));
          if (d.y > 1.05) { d.y = -0.05 - Math.random() * 0.1; d.x = Math.random() * 1.1 - 0.1; }
          if (d.x > 1.05) d.x -= 1.15;
          const len = (10 + zl * 26 + d.r * 8) * (0.7 + cur.rain * 0.5);
          const x = d.x * W, y = d.y * H;
          g.moveTo(x, y); g.lineTo(x - len * slant, y - len);
        }
        g.stroke();
      }
      // splashes on the ground band
      if (cur.rain > 0.3) {
        g.fillStyle = `rgba(220,232,245,${0.25 * cur.rain})`;
        for (let i = 0; i < 40 * cur.rain; i++) { const x = Math.random() * W, y = H * (0.55 + Math.random() * 0.45); g.fillRect(x, y, 2 + Math.random() * 2, 1); }
      }
    }
    // lightning
    if (S.storm) { nextStrike -= dt; if (nextStrike <= 0) { strike(); nextStrike = 3.5 + Math.random() * 7; if (Math.random() < 0.25) setTimeout(() => S.storm && strike(), 350 + Math.random() * 500); } }
    if (bolt) {
      bolt.t += dt;
      const t = bolt.t, on = t < 0.09 || (t > 0.15 && t < 0.24) || (t > 0.3 && t < 0.42);
      if (on) {
        g.save(); g.shadowColor = 'rgba(170,190,255,1)'; g.shadowBlur = 22; g.strokeStyle = 'rgba(245,248,255,.95)';
        g.lineWidth = 3.2; path(bolt.main); g.lineWidth = 1.4; for (const b of bolt.branches) path(b);
        g.shadowBlur = 0; g.lineWidth = 1.2; g.strokeStyle = '#fff'; path(bolt.main);
        g.restore();
      }
      if (t > bolt.life) bolt = null;
    }
    if (flash > 0.001) {
      g.fillStyle = `rgba(225,232,255,${0.5 * flash})`; g.fillRect(0, 0, W, H);
      const prev = flash; flash *= Math.exp(-dt * 7);
      if (bolt && bolt.t > 0.15 && bolt.t < 0.17 && prev < 0.6) flash = 0.7; // second pulse
      if (opts.onFlash) opts.onFlash(flash);
    }
  }
  requestAnimationFrame(frame);
  return {
    set(s) { Object.assign(S, s); if (!S.storm) nextStrike = 1 + Math.random() * 2; },
    strike, el: cv,
  };
}

// Map a platform weather observation to effect levels.
export function fxFromWeather(w) {
  const cond = String((w && w.condition) || 'clear');
  const rain = cond === 'thunderstorm' ? 1 : cond === 'heavy_rain' ? 0.85 : cond === 'light_rain' ? 0.4 : (w && w.rain_mm > 0 ? 0.35 : 0);
  const dark = cond === 'thunderstorm' ? 1 : cond === 'heavy_rain' ? 0.75 : cond === 'light_rain' ? 0.45 : cond === 'overcast' ? 0.3 : 0;
  const wind = Math.max(0, Math.min(1, (((w && w.gust_m_s) || 0) - 4) / 8));
  return { rain, dark, wind, storm: cond === 'thunderstorm' };
}
