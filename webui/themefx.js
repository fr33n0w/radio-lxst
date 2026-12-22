// Theme progress bars and display effects: the same drawings as the station window (ui_common.py).
"use strict";

const FX = {bar: "classic", fx: "none", snow: false, on: true};  // the theme's, and View > Effects
const MATRIX = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789";
const NOTES = "♪♫♩♬";
const CONFETTI = ["#ff3b30", "#ffb020", "#34c759", "#8be3ff", "#b48cff", "#ff6bd6"];
const ECG = [[0, 0], [10, 0], [12, -2], [14, 0], [17, 0], [19, -7], [21, 6], [23, 0], [36, 0]];
const fxNow = () => performance.now() / 1000;

function rng(seed) {  // small seeded generator: the same particles at every start
  let a = seed >>> 0;
  const r = () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  r.uniform = (x, y) => x + (y - x) * r();
  r.choice = (a2) => a2[Math.floor(r() * a2.length)];
  r.randint = (x, y) => x + Math.floor(r() * (y - x + 1));
  return r;
}

const PARTS = {};
function particles(key, n, seed, make) {
  if (!PARTS[key]) { const r = rng(seed); PARTS[key] = Array.from({length: n}, () => make(r)); }
  return PARTS[key];
}
const mod = (a, b) => ((a % b) + b) % b;

// ---- canvas helpers in the Tk way: boxes by corners
function fRect(c, x0, y0, x1, y1, fill) { c.fillStyle = fill; c.fillRect(x0, y0, x1 - x0, y1 - y0); }
function oRect(c, x0, y0, x1, y1, col, wd = 1) {
  c.strokeStyle = col; c.lineWidth = wd; c.strokeRect(x0 + 0.5, y0 + 0.5, x1 - x0, y1 - y0);
}
function oval(c, x0, y0, x1, y1, fill, outline, wd = 1) {
  c.beginPath(); c.ellipse((x0 + x1) / 2, (y0 + y1) / 2, Math.max(0.1, (x1 - x0) / 2), Math.max(0.1, (y1 - y0) / 2), 0, 0, 2 * Math.PI);
  if (fill) { c.fillStyle = fill; c.fill(); }
  if (outline) { c.strokeStyle = outline; c.lineWidth = wd; c.stroke(); }
}
function pline(c, pts, col, wd = 1, cap = "butt", dash = null) {
  c.beginPath(); c.moveTo(pts[0], pts[1]);
  for (let i = 2; i < pts.length; i += 2) c.lineTo(pts[i], pts[i + 1]);
  c.strokeStyle = col; c.lineWidth = wd; c.lineCap = cap; c.setLineDash(dash || []); c.stroke();
  c.setLineDash([]); c.lineCap = "butt";
}
function poly(c, pts, fill) {
  c.beginPath(); c.moveTo(pts[0], pts[1]);
  for (let i = 2; i < pts.length; i += 2) c.lineTo(pts[i], pts[i + 1]);
  c.closePath(); c.fillStyle = fill; c.fill();
}
function fxText(c, x, y, t, col, font, anchor = "w") {
  c.font = font; c.fillStyle = col;
  c.textAlign = anchor === "w" ? "left" : anchor === "e" ? "right" : "center";
  c.textBaseline = anchor === "n" ? "top" : "middle"; c.fillText(t, x, y);
}
function gaps(c, x0, x1, y0, y1, step) {
  for (let x = x0 + step - 1; x < x1; x += step) fRect(c, x, y0, x + 1, y1 + 1, C.LCD_BG);
}

// ---- progress bars: (canvas, x0, x1, centre y, fraction, colour, edge colour, a track with a length)
const BARS = {
  classic(c, bx0, bx1, y, f, col, edge, live) {
    oRect(c, bx0, y - BAR_HALF, bx1, y + BAR_HALF, edge);
    if (live) fRect(c, bx0, y - BAR_HALF, bx0 + (bx1 - bx0) * f, y + BAR_HALF + 1, col);
  },
  leds(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, step = 7, n = Math.floor((bx1 - bx0) / step), end = bx0 + n * step;
    fRect(c, bx0, y - H, end, y + H, edge === C.LCD_DIM ? C.VU_OFF : mix(C.LCD_BG, edge, 0.3));
    const k = live ? Math.round(f * n) : 0;
    if (k) fRect(c, bx0, y - H, bx0 + k * step, y + H, col);
    gaps(c, bx0, end, y - H, y + H, step);
  },
  pixel(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, step = 9, n = Math.floor((bx1 - bx0) / step), end = bx0 + n * step;
    oRect(c, bx0 - 2, y - H - 3, end + 1, y + H + 2, edge, 2);
    if (!live) return;
    const full = Math.floor(f * n);
    if (full) { fRect(c, bx0 + 1, y - H, bx0 + full * step, y + H, col); gaps(c, bx0 + 1, bx0 + full * step, y - H, y + H, step); }
    if (full < n && Math.floor(fxNow() * 2.5) % 2 === 0) fRect(c, bx0 + full * step + 1, y - H, bx0 + full * step + step - 1, y + H, col);
  },
  neon(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    pline(c, [bx0, y, bx1, y], mix(C.LCD_BG, edge, 0.8));
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f;
    for (const [wd, k] of [[2 * H + 3, 0.16], [H + 3, 0.4], [3, 1.0]]) pline(c, [bx0, y, fx, y], mix(C.LCD_BG, col, k), wd, "round");
    oval(c, fx - H + 1, y - H + 1, fx + H - 1, y + H - 1, mix(col, "#ffffff", 0.7));
  },
  chars(c, bx0, bx1, y, f, col, edge, live) {
    const cw = Math.max(1, tw(c, F_SMALL, "0")), n = Math.max(1, Math.floor((bx1 - bx0) / cw)), k = live ? Math.floor(f * n) : 0;
    if (k < n) fxText(c, bx0 + k * cw, y, "·".repeat(n - k), edge, F_SMALL);
    if (!k) return;
    const t = fxNow() * 2.5;
    let g = "";
    for (let i = 0; i < k - 1; i++) g += MATRIX[(i * 13 + Math.floor(t + (i * 0.618) % 1) * 29) % MATRIX.length];
    for (let i = 0; i < g.length; i++) fxText(c, bx0 + i * cw, y, g[i], col, F_SMALL);
    fxText(c, bx0 + (k - 1) * cw, y, MATRIX[Math.floor(Math.random() * MATRIX.length)], mix(col, "#ffffff", 0.75), F_SMALL);
  },
  wave(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    oRect(c, bx0, y - H - 1, bx1, y + 4, edge);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f, t = fxNow() * 4, pts = [];
    for (let x = bx0; x < fx; x += 4) pts.push(x, y - H / 2 + 2.5 * Math.sin(x / 7 + t));
    pts.push(fx, y - H / 2 + 2.5 * Math.sin(fx / 7 + t), fx, y + H + 1, bx0, y + H + 1);
    poly(c, pts, col);
  },
  candy(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    oRect(c, bx0, y - H - 1, bx1, y + 4, edge);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f;
    fRect(c, bx0 + 1, y - H, fx, y + H, edge === C.LCD_DIM ? mix(col, "#ffffff", 0.85) : col);
    c.save(); c.beginPath(); c.rect(bx0 + 1, y - H, fx - bx0 - 1, 2 * H); c.clip();
    for (let s = bx0 - 14 + (fxNow() * 12) % 14; s < fx; s += 14) pline(c, [s, y + H, s + 2 * H, y - H], "#e0283a", 4);
    c.restore();
  },
  dots(c, bx0, bx1, y, f, col, edge, live) {
    const step = 8, n = Math.max(1, Math.floor((bx1 - bx0) / step)), k = live ? Math.round(f * n) : 0;
    for (let i = 0; i < n; i++) {
      const cx = bx0 + i * step + step / 2;
      if (i < k) oval(c, cx - 3, y - 3, cx + 3, y + 3, col); else oval(c, cx - 2, y - 2, cx + 2, y + 2, null, edge);
    }
  },
  slider(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    pline(c, [bx0, y, bx1, y], edge, 2);
    if (!live) return;
    const fx = bx0 + (bx1 - bx0) * f;
    pline(c, [bx0, y, fx, y], col, 3);
    oval(c, fx - H, y - H, fx + H, y + H, col, mix(col, "#ffffff", 0.6));
  },
  gradient(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    oRect(c, bx0, y - H, bx1, y + H, edge);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f;
    for (let x = bx0 + 1; x < fx; x += 4) fRect(c, x, y - H + 1, Math.min(x + 4, fx), y + H, mix(C.LCD_BG, col, 0.2 + 0.8 * (x - bx0) / Math.max(1, fx - bx0)));
  },
  steps(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, step = 6, n = Math.max(1, Math.floor((bx1 - bx0) / step)), k = live ? Math.round(f * n) : 0;
    const off = mix(C.LCD_BG, edge, 0.6);
    for (let i = 0; i < n; i++) {
      const x = bx0 + i * step, hh = 2 + (2 * H + 1) * (i + 1) / n;
      fRect(c, x, y + H + 1 - hh, x + step - 2, y + H + 1, i < k ? col : off);
    }
  },
  ecg(c, bx0, bx1, y, f, col, edge, live) {
    pline(c, [bx0, y, bx1, y], mix(C.LCD_BG, edge, 0.7));
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f, pts = [];
    for (let base = bx0; base < fx; base += 36) {
      for (const [ox, oy] of ECG) { if (base + ox > fx) break; pts.push(base + ox, y + oy); }
    }
    pts.push(fx, y);
    if (pts.length >= 4) pline(c, pts, col, 1.5);
    oval(c, fx - 2, y - 2, fx + 2, y + 2, mix(col, "#ffffff", 0.6));
  },
  ascii(c, bx0, bx1, y, f, col, edge, live) {
    const cw = Math.max(1, tw(c, F_SMALL, "0")), n = Math.max(1, Math.floor((bx1 - bx0) / cw) - 2), k = live ? Math.floor(f * n) : 0;
    fxText(c, bx0, y, "[" + "#".repeat(k), col, F_SMALL);
    fxText(c, bx0 + (k + 1) * cw, y, "-".repeat(n - k) + "]", edge, F_SMALL);
  },
  tape(c, bx0, bx1, y, f, col, edge, live) {
    const R = BAR_HALF + 2, lx = bx0 + R, rx = bx1 - R, t0 = lx + R + 3, t1 = rx - R - 3;
    const fx = t0 + (t1 - t0) * (live ? f : 0);
    pline(c, [t0, y + R - 1, t1, y + R - 1], edge);
    if (live && f > 0) pline(c, [t0, y + R - 1, fx, y + R - 1], col, 2);
    fRect(c, fx - 1, y + R - 4, fx + 1, y + R + 1, live ? col : edge);
    const a = live ? fxNow() * 3 : 0;
    for (const [cx, amount] of [[lx, 1 - f], [rx, f]]) {
      const wound = 2.5 + (R - 3.5) * Math.max(0, Math.min(1, amount));
      oval(c, cx - wound, y - wound, cx + wound, y + wound, mix(C.LCD_BG, col, 0.35));
      oval(c, cx - R, y - R, cx + R, y + R, null, edge);
      for (let k = 0; k < 3; k++) { const ang = a + k * 2.094; pline(c, [cx, y, cx + 2.5 * Math.cos(ang), y + 2.5 * Math.sin(ang)], col); }
    }
  },
  vu(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, step = 6, n = Math.max(1, Math.floor((bx1 - bx0) / step)), k = live ? Math.round(f * n) : 0;
    const off = mix(C.LCD_BG, edge, 0.45);
    for (let i = 0; i < n; i++) {
      const z = i / n, lit = z < 0.75 ? col : z < 0.92 ? C.AMBER : C.RED;
      fRect(c, bx0 + i * step, y - H, bx0 + i * step + step - 2, y + H, i < k ? lit : off);
    }
  },
  fire(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    pline(c, [bx0, y + H, bx1, y + H], edge);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f, t = fxNow() * 9;
    fRect(c, bx0, y + 1, fx, y + H, mix(C.RED, C.AMBER, 0.3));
    for (let x = bx0; x < fx; x += 5) {
      const hh = H + 1 + 3.5 * (0.5 + 0.5 * Math.sin(x * 0.9 + t)) * (0.6 + 0.4 * Math.sin(x * 0.37 - t * 0.7));
      poly(c, [x, y + 1, Math.min(fx, x + 5), y + 1, Math.min(fx, x + 2.5), y + 1 - hh],
        Math.floor(x) % 3 ? C.AMBER : mix(C.AMBER, "#ffffff", 0.45));
    }
    oval(c, fx - 3, y - 2, fx + 3, y + 4, mix(C.AMBER, "#ffffff", 0.6));
  },
  sine(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, fx = bx0 + (bx1 - bx0) * (live ? f : 0);
    pline(c, [fx, y, bx1, y], mix(C.LCD_BG, edge, 0.7));
    if (!live || f <= 0) return;
    const t = fxNow() * 5, pts = [];
    for (let x = bx0; x < fx; x += 2) pts.push(x, y + (H - 1) * Math.sin(x / 5 - t));
    pts.push(fx, y + (H - 1) * Math.sin(fx / 5 - t));
    if (pts.length >= 4) pline(c, pts, col, 1.5);
    oval(c, fx - 2, y - 2, fx + 2, y + 2, mix(col, "#ffffff", 0.6));
  },
  dash(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF;
    oRect(c, bx0, y - H, bx1, y + H, edge);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f;
    for (let x = bx0 + 2 - 10 + (fxNow() * 16) % 10; x < fx - 2; x += 10) {
      const a = Math.max(bx0 + 2, x), b = Math.min(fx - 2, x + 6);
      if (b > a) fRect(c, a, y - H + 2, b, y + H - 2, col);
    }
    pline(c, [fx, y - H, fx, y + H + 1], mix(col, "#ffffff", 0.6), 2);
  },
  blocks(c, bx0, bx1, y, f, col, edge, live) {
    const H = BAR_HALF, cw = Math.max(5, Math.floor(tw(c, F_SMALL, "0"))), n = Math.max(1, Math.floor((bx1 - bx0) / cw));
    const k8 = live ? Math.floor(f * n * 8) : 0, full = Math.floor(k8 / 8), part = k8 % 8;
    if (full < n) {
      c.globalAlpha = 0.25; fRect(c, bx0 + full * cw, y - H, bx0 + n * cw - 1, y + H, mix(C.LCD_BG, edge, 0.5)); c.globalAlpha = 1;
    }
    if (full) { fRect(c, bx0, y - H, bx0 + full * cw - 1, y + H, col); gaps(c, bx0, bx0 + full * cw, y - H, y + H, cw); }
    if (part && full < n) fRect(c, bx0 + full * cw, y - H, bx0 + full * cw + (cw - 1) * part / 8, y + H, col);
  },
  comet(c, bx0, bx1, y, f, col, edge, live) {
    pline(c, [bx0, y, bx1, y], mix(C.LCD_BG, edge, 0.5), 1, "butt", [1, 4]);
    if (!live || f <= 0) return;
    const fx = bx0 + (bx1 - bx0) * f, t = fxNow() * 6;
    for (let i = 1; i < 16; i++) {
      const x = fx - i * 6;
      if (x < bx0) break;
      const r = Math.max(0.8, 3.2 - i * 0.18), yy = y + 1.5 * Math.sin(i * 0.8 + t);
      oval(c, x - r, yy - r, x + r, yy + r, mix(C.LCD_BG, col, Math.max(0.1, 1 - i / 16)));
    }
    oval(c, fx - 4, y - 4, fx + 4, y + 4, mix(col, "#ffffff", 0.7));
  },
};

function drawBar(c, bx0, bx1, y, f, col, edge, live, style) {
  try { (BARS[style] || BARS.classic)(c, bx0, bx1, y, f, col, edge, live); } catch (e) { oRect(c, bx0, y - BAR_HALF, bx1, y + BAR_HALF, C.LCD_DIM); }
}

// ---- effects behind the display text: (canvas, width, height, on air, badge box [x0, x1])
const EFFECTS = {
  rain(c, w, h) {
    const t = fxNow(), fades = [mix(C.LCD_BG, C.LCD, 0.08), mix(C.LCD_BG, C.LCD, 0.18)], head = mix(C.LCD_BG, C.LCD, 0.5);
    particles("rain", 12, 7, (r) => [r(), r.uniform(18, 45), r.randint(30, 70), r()]).forEach(([px, speed, n, ph], i) => {
      const y = mod(ph * (h + n + 14) + speed * t, h + n + 14) - 7, x = Math.floor(6 + px * (w - 12));
      fades.forEach((col, k) => fRect(c, x - 1, y - n + k * n / 2, x + 1, y - n + (k + 1) * n / 2, col));
      fxText(c, x, y, MATRIX[(i * 7 + Math.floor(t * 3 + ph * 3) * 29) % MATRIX.length], head, F_SMALL, "n");
    });
  },
  grid(c, w, h) {
    const hz = h > BAND_Y + 20 ? BAND_Y : Math.floor(Math.max(h * 0.6, h - 52)), col = mix(C.LCD_BG, C.LCD, 0.17);
    const sx = w * 0.55, r = 26;
    c.beginPath(); c.moveTo(sx - r, hz); c.arc(sx, hz, r, Math.PI, 2 * Math.PI); c.closePath();
    c.fillStyle = mix(C.LCD_BG, C.AMBER, 0.3); c.fill();
    for (let k = 0; k < 4; k++) pline(c, [sx - r, hz - 3 - k * 6, sx + r, hz - 3 - k * 6], C.LCD_BG, 1 + Math.floor((3 - k) / 2));
    pline(c, [0, hz, w, hz], mix(C.LCD_BG, C.LCD, 0.3));
    for (let i = -12; i < 13; i++) pline(c, [w / 2 + i * w / 50, hz, w / 2 + i * w / 8, h], col);
    const s = (fxNow() * 0.35) % 1;
    for (let k = 0; k < 7; k++) { const p = (k + s) / 7, yy = hz + (h - hz) * p * p; pline(c, [0, yy, w, yy], col); }
  },
  glitch(c, w, h) {
    const r = rng(Math.floor(fxNow() * 6) * 7919);
    if (r() > 0.07) return;
    for (let n = r.randint(2, 5); n > 0; n--) {
      const y = r.uniform(0, h), x = r.uniform(0, w * 0.7), col = r.choice(["#00f0ff", "#ff2a6d", C.LCD]);
      fRect(c, x, y, x + r.uniform(40, w * 0.4), y + r.choice([1, 2, 3, 5]), mix(C.LCD_BG, col, 0.55));
    }
  },
  lamp(c, w, h, on, bb) {
    if (!on) return;
    const p = 0.5 + 0.5 * Math.sin(fxNow() * 2.2);
    for (const [d, k] of [[9, 0.10], [6, 0.2], [3, 0.35]]) fRect(c, bb[0] - d, 8 - d, bb[1] + d, 28 + d, mix(C.LCD_BG, C.RED, k * (0.5 + 0.5 * p)));
  },
  bubbles(c, w, h) {
    const t = fxNow(), col = mix(C.LCD_BG, C.LCD, 0.35);
    for (const [px, py, speed, size, ph] of particles("bubbles", 20, 11, (r) => [r(), r(), r.uniform(6, 16), r.choice([2, 3, 3, 4, 5]), r() * 6.3])) {
      const y = h + 6 - mod(py * (h + 12) + speed * t, h + 12), x = mod(px * w + Math.sin(t * 1.3 + ph) * 4, w);
      oval(c, x, y, x + size, y + size, null, col);
    }
  },
  stars(c, w, h) {
    const t = fxNow();
    for (const [px, py, speed, size, ph] of particles("stars", 40, 21, (r) => [r(), r(), r.uniform(3, 14), r.choice([1, 1, 1, 2]), r() * 6.3])) {
      const x = mod(px * w - speed * t, w), k = 0.25 + 0.25 * (1 + Math.sin(t * 2 + ph)) / 2 + speed / 40;
      fRect(c, x, py * h, x + size, py * h + size, mix(C.LCD_BG, C.LCD, Math.min(0.7, k)));
    }
  },
  scanlines(c, w, h) {
    const col = mix(C.LCD_BG, C.LCD, 0.07);
    for (let y = 0; y < h; y += 3) fRect(c, 0, y, w, y + 1, col);
    const by = (fxNow() * 25) % (h + 40) - 20;
    fRect(c, 0, by, w, by + 16, mix(C.LCD_BG, C.LCD, 0.06));
  },
  fireflies(c, w, h) {
    const t = fxNow(), glow = mix(C.AMBER, C.LCD, 0.3);
    for (const [px, py, sp, ph] of particles("fireflies", 14, 31, (r) => [r(), r(), r.uniform(0.15, 0.4), r() * 6.3])) {
      const x = mod(px * w + Math.sin(t * sp + ph) * 30, w), y = mod(py * h + Math.cos(t * sp * 1.3 + ph) * 18, h);
      const k = Math.max(0, Math.sin(t * sp * 4 + ph * 2));
      if (k < 0.05) continue;
      oval(c, x - 4, y - 4, x + 4, y + 4, mix(C.LCD_BG, glow, 0.18 * k));
      oval(c, x - 1.5, y - 1.5, x + 1.5, y + 1.5, mix(C.LCD_BG, glow, 0.85 * k));
    }
  },
  aurora(c, w, h) {
    const t = fxNow() * 0.5;
    [[C.CYAN, 0.14], [C.VIOLET, 0.11], [C.LCD, 0.10]].forEach(([col, k], i) => {
      const base = h * (0.22 + i * 0.13), pts = [];
      for (let x = -20; x < w + 40; x += 20) pts.push(x, base + 10 * Math.sin(x / 55 + t + i * 1.7) + 5 * Math.sin(x / 23 - t * 1.3 + i));
      c.beginPath(); c.moveTo(pts[0], pts[1]);
      for (let j = 2; j < pts.length - 2; j += 2) c.quadraticCurveTo(pts[j], pts[j + 1], (pts[j] + pts[j + 2]) / 2, (pts[j + 1] + pts[j + 3]) / 2);
      c.strokeStyle = mix(C.LCD_BG, col, k); c.lineWidth = 12; c.lineCap = "round"; c.stroke(); c.lineCap = "butt";
    });
  },
  notes(c, w, h, on) {
    if (!on) return;
    const t = fxNow();
    particles("notes", 10, 41, (r) => [r(), r(), r.uniform(6, 14), r() * 6.3]).forEach(([px, py, speed, ph], i) => {
      const p = mod(py + speed * t / (h + 20), 1), y = h + 10 - p * (h + 20), x = mod(px * w + Math.sin(t + ph) * 6, w);
      fxText(c, x, y, NOTES[i % NOTES.length], mix(C.LCD_BG, C.LCD, 0.05 + 0.35 * (1 - p)), F_SMALL, "c");
    });
  },
  vinyl(c, w, h, on) {
    const cx = w * 0.6, cy = h * 0.42, r = Math.min(h * 0.36, 56), groove = mix(C.LCD_BG, C.LCD, 0.09);
    oval(c, cx - r, cy - r, cx + r, cy + r, null, mix(C.LCD_BG, C.LCD, 0.16));
    for (const k of [0.85, 0.7, 0.55]) oval(c, cx - r * k, cy - r * k, cx + r * k, cy + r * k, null, groove);
    const lr = r * 0.3;
    oval(c, cx - lr, cy - lr, cx + lr, cy + lr, mix(C.LCD_BG, C.RED, 0.22));
    oval(c, cx - 2, cy - 2, cx + 2, cy + 2, C.LCD_BG);
    const a = on ? (fxNow() * 120) % 360 : 30;
    for (const start of [a, a + 180]) {  // Tk angles: degrees, counter-clockwise from 3 o'clock
      c.beginPath(); c.arc(cx, cy, r * 0.92, -(start + 25) * Math.PI / 180, -start * Math.PI / 180);
      c.strokeStyle = mix(C.LCD_BG, C.LCD, 0.3); c.lineWidth = 2; c.stroke();
    }
  },
  drops(c, w, h) {
    const t = fxNow(), col = mix(C.LCD_BG, C.CYAN, 0.3);
    for (const [px, py, speed] of particles("drops", 30, 51, (r) => [r(), r(), r.uniform(90, 160)])) {
      const y = mod(py * (h + 20) + speed * t, h + 20) - 10, x = mod(px * (w + 40) - speed * t * 0.25, w + 40) - 20;
      pline(c, [x, y, x - 2, y + 7], col);
    }
  },
  confetti(c, w, h, on) {
    if (!on) return;
    const t = fxNow();
    particles("confetti", 26, 61, (r) => [r(), r(), r.uniform(12, 28), r() * 6.3]).forEach(([px, py, speed, ph], i) => {
      const y = mod(py * (h + 10) + speed * t, h + 10) - 5, x = mod(px * w + Math.sin(t * 1.1 + ph) * 8, w);
      const s = 2.5 * Math.abs(Math.sin(t * 3 + ph));
      fRect(c, x - s, y - 1.5, x + s + 0.5, y + 1.5, mix(C.LCD_BG, CONFETTI[i % CONFETTI.length], 0.45));
    });
  },
  radiowaves(c, w, h, on, bb) {
    if (!on) return;
    const cx = (bb[0] + bb[1]) / 2, cy = 18, t = fxNow() * 0.45;
    for (let k = 0; k < 4; k++) {
      const p = (t + k / 4) % 1, r = 16 + p * 110;
      oval(c, cx - r, cy - r * 0.8, cx + r, cy + r * 0.8, null, mix(C.LCD_BG, C.LCD, 0.28 * (1 - p)));
    }
  },
  lightning(c, w, h) {
    const n = Math.floor(fxNow() * 4), r = rng((Math.floor(n / 3) + 1) * 104729);
    if (r() > 0.04 || n % 3 === 2) return;
    fRect(c, 0, 0, w, h, mix(C.LCD_BG, "#ffffff", 0.05));
    let x = r.uniform(w * 0.1, w * 0.9), y = 0;
    const pts = [x, y];
    while (y < h * 0.8) { x += r.uniform(-14, 14); y += r.uniform(8, 18); pts.push(x, y); }
    pline(c, pts, mix(C.LCD_BG, "#e8f0ff", 0.5), 2);
    pline(c, pts, mix(C.LCD_BG, "#ffffff", 0.8));
  },
  eq(c, w, h, on) {
    if (!on) return;
    const t = fxNow(), base = h > BAND_Y + 20 ? BAND_Y : h, n = 24, bw = w / n;
    for (let i = 0; i < n; i++) {
      const v = 0.5 + 0.25 * Math.sin(t * (2.1 + i * 0.37) + i) + 0.25 * Math.sin(t * 3.3 - i * 0.9);
      fRect(c, i * bw + 2, base - 4 - v * base * 0.45, (i + 1) * bw - 2, base - 2, mix(C.LCD_BG, C.LCD, 0.07 + 0.05 * v));
    }
  },
  dust(c, w, h) {
    const t = fxNow();
    for (const [px, py, sp, ph] of particles("dust", 34, 71, (r) => [r(), r(), r.uniform(2, 6), r() * 6.3])) {
      const x = mod(px * w + sp * t + Math.sin(t * 0.4 + ph) * 10, w), y = mod(py * h - sp * t * 0.5 + Math.cos(t * 0.3 + ph) * 6, h);
      fRect(c, x, y, x + 2, y + 2, mix(C.LCD_BG, C.AMBER, 0.2 + 0.3 * (0.5 + 0.5 * Math.sin(t + ph))));
    }
  },
  blizzard(c, w, h) {
    const t = fxNow();
    for (const [px, py, speed, size] of particles("blizzard", 44, 81, (r) => [r(), r(), r.uniform(40, 90), r.choice([1, 1, 2, 2, 3])])) {
      const y = mod(py * (h + 10) + speed * t, h + 10) - 5, x = mod(px * (w + 60) + speed * t * 1.6, w + 60) - 30;
      oval(c, x, y, x + size, y + size, mix(C.LCD_BG, "#e8f4ff", 0.25 + 0.12 * size));
    }
  },
  radar(c, w, h) {
    const cx = w * 0.62, cy = h * 0.42, r = Math.min(h * 0.38, 60), ring = mix(C.LCD_BG, C.LCD, 0.12);
    for (const k of [1.0, 0.66, 0.33]) oval(c, cx - r * k, cy - r * k, cx + r * k, cy + r * k, null, ring);
    pline(c, [cx - r, cy, cx + r, cy], ring);
    pline(c, [cx, cy - r, cx, cy + r], ring);
    const a = (fxNow() * 1.6) % (2 * Math.PI);
    for (let k = 0; k < 6; k++) {
      const b = a - k * 0.09;
      pline(c, [cx, cy, cx + r * Math.cos(b), cy - r * Math.sin(b)], mix(C.LCD_BG, C.LCD, 0.35 * (1 - k / 6)));
    }
    for (const [ang, dist] of particles("radar", 6, 91, (rr) => [rr() * 2 * Math.PI, rr.uniform(0.25, 0.9)])) {
      const k = Math.max(0, 1 - mod(a - ang, 2 * Math.PI) / 3.5);
      if (k > 0.03) {
        const x = cx + r * dist * Math.cos(ang), y = cy - r * dist * Math.sin(ang);
        oval(c, x - 2, y - 2, x + 2, y + 2, mix(C.LCD_BG, C.LCD, 0.6 * k));
      }
    }
  },
  sparkles(c, w, h) {
    const t = fxNow();
    for (const [px, py, sp, ph] of particles("sparkles", 16, 101, (r) => [r(), r(), r.uniform(0.5, 1.1), r()])) {
      const p = (t * sp + ph) % 1, k = Math.pow(Math.sin(p * Math.PI), 3);
      if (k < 0.05) continue;
      const cyc = Math.floor(t * sp + ph), x = ((px + cyc * 0.618) % 1) * w, y = ((py + cyc * 0.382) % 1) * h, r = 1.5 + 4 * k;
      const col = mix(C.LCD_BG, mix(C.LCD, "#ffffff", 0.5), 0.55 * k);
      pline(c, [x - r, y, x + r, y], col);
      pline(c, [x, y - r, x, y + r], col);
      oval(c, x - 1, y - 1, x + 1, y + 1, col);
    }
  },
};

function drawSnow(c, w, h) {
  const t = fxNow();
  for (const [fx, fy, speed, size, ph] of particles("snow", 45, 25, (r) => [r(), r(), r.uniform(8, 22), r.choice([1, 1, 2, 2, 3]), r() * 6.3])) {
    const y = mod(fy * (h + 10) + speed * t, h + 10) - 5, x = mod(fx * w + Math.sin(t * 0.6 + ph) * 6, w);
    oval(c, x, y, x + size, y + size, size > 1 ? "#e8f4ff" : "#9fb8c8");
  }
}

// the theme's effect and snow, View > Effects on; parts: an editor's theme instead of the one in use
function drawEffect(c, w, h, on, bb, parts) {
  const p = parts || FX;
  if (!FX.on && !parts) return;
  try {  // an effect must never cost the display
    const fn = EFFECTS[p.fx];
    if (fn) fn(c, w, h, on, bb);
    if (p.snow) drawSnow(c, w, h);
  } catch (e) { /* drawn without it */ }
}
