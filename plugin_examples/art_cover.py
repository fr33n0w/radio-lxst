"""Cover maker: station logo and track covers drawn from the names, for a station without pictures."""
import colorsys
import hashlib
import re

import numpy as np

NAME = "Cover maker"
KIND = "art"
ABOUT = ("Logo and track covers drawn from the names: same name, same picture. Fill tracks without cover "
         "saves the ones drawn on air. Apply puts it on air, Keep saves the good ones.")
STYLES = ["Gradient", "Bauhaus", "Synthwave", "Waves", "Marble", "Mosaic", "Vinyl", "Rings",
          "Aurora", "Peaks", "Galaxy", "Plasma", "Stripes", "Contour", "Spiral", "Tiles", "Kaleido", "Skyline",
          "Equaliser", "Halftone", "Sunburst", "Glitch"]
PALETTES = {  # the first is the ground, the darkest
    "Sunset": "2b1040 ff5e62 ff9966 ffd56b 8e3b8f", "Ocean": "04202c 0a7e8c 39c0c8 c9f2ee 145374",
    "Forest": "10231a 2f6b3f 7fb069 e6d690 a45a2a", "Fire": "1c0503 d7263d f46036 ffc53a 7a1010",
    "Ice": "0c1b33 5fb4e5 b8e3ff f2fbff 3a6ea5", "Gold": "17120a c9982f f3d477 fff3cf 7a5518",
    "Earth": "2a1d15 a4633a d9a566 efe0c2 5e6b4a", "Candy": "3b1c4a ff6fb5 ffd1e8 8be8e0 ffe66d",
    "Vaporwave": "1a0b3b ff71ce 01cdfe b967ff fffb96", "Night": "05060f 27306b 5a6fd6 c3ccff 3b1f5e",
    "Retro": "26231f e4572e f3a712 a8c686 669bbc", "Tropical": "06302b ff6b6b ffd93d 1ecbb1 ff9f68",
    "Coffee": "1d130e 6f4a32 b98b63 ecdcc4 3f2a1d", "Matrix": "020a04 0f7a2c 39ff6a c8ffd2 0a3d18",
}
PARAMS = {
    "draw": ["Logo and covers", "Logo only", "Covers only"],
    "use_on": ["Missing pictures", "Every picture"],
    "fill_tracks_without_cover": False,
    "style": ["Random"] + STYLES,
    "colours": ["From the name", "Warm", "Cool", "Neon", "Pastel", "Mono"] + list(PALETTES),
    "one_cover_per": ["Folder", "Track", "Station"],
    "logo_text": True,
    "cover_text": ["Title", "Folder", "Station", "None"],
    "font": ["DejaVu Sans Mono", "Pixel"],
    "text_size": (6.0, 30.0, 14.0, "%"),
    "text_place": ["Middle", "Bottom", "Top"],
    "frame": ["Random", "None", "Box", "Rounded", "Circle", "Banner", "Ribbon", "Brackets", "Underline",
              "Stamp", "Double", "Hexagon", "Ticket", "Neon tube", "Film", "Plaque"],
    "finish": ["Random", "None", "Vignette", "Scanlines", "Light leak", "Dots", "Worn", "Duotone"],
    "grain": (0.0, 100.0, 20.0, "%"),
    "seed": (0.0, 9999.0, 0.0, ""),
}
HUES = {"Warm": (-0.08, 0.14), "Cool": (0.45, 0.75), "Neon": (0.0, 1.0), "Pastel": (0.0, 1.0), "Mono": (0.0, 1.0)}


def _rng(*parts):
    h = hashlib.sha256("|".join(str(x) for x in parts).encode("utf-8")).digest()
    return np.random.default_rng(int.from_bytes(h[:8], "big"))


def _palette(rng, kind, n=5):
    """n colours (0..1) that go together: one hue family, light and dark ones."""
    if kind == "From the name":
        kinds = list(HUES) + list(PALETTES)
        kind = kinds[int(rng.integers(len(kinds)))]
    if kind in PALETTES:
        c = np.array([[int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] for h in PALETTES[kind].split()], np.float32)
        c = np.clip(c * (0.92 + 0.16 * rng.random((n, 1))), 0, 1).astype(np.float32)
        return c[[0] + [1 + int(k) for k in rng.permutation(n - 1)]]
    lo, hi = HUES.get(kind, (0.0, 1.0))
    base = lo + rng.random() * (hi - lo)
    out = []
    for i in range(n):
        if kind == "Mono":
            h, s, v = base, 0.25 + 0.2 * rng.random(), 0.15 + 0.8 * i / (n - 1)
        else:
            step = [0, 0.06, -0.06, 0.5, 0.33][i] if kind != "Neon" else [0, 0.5, 0.25, 0.75, 0.12][i]
            h = base + step * (0.4 if kind in ("Warm", "Cool") else 1)
            s = {"Pastel": 0.3, "Neon": 0.95}.get(kind, 0.75) + 0.1 * rng.random() - 0.05
            v = {"Pastel": 0.95, "Neon": 1.0}.get(kind, 0.9) - [0.65, 0.0, 0.3, 0.1, 0.45][i] * (0.5 if kind == "Pastel" else 1)
        out.append(colorsys.hsv_to_rgb(h % 1.0, min(1, max(0, s)), min(1, max(0.05, v))))
    rng.shuffle(out[1:])  # the first stays the darkest: background
    return np.array(out, np.float32)


def _grid(px):
    y, x = np.mgrid[0:px, 0:px].astype(np.float32)
    return x / px, y / px


def _noise(rng, px, cells):
    """Smooth value noise 0..1."""
    g = rng.random((cells + 1, cells + 1)).astype(np.float32)
    t = np.linspace(0, cells, px, endpoint=False)
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    a = g[i][:, i] * (1 - f[None, :]) + g[i][:, i + 1] * f[None, :]
    b = g[i + 1][:, i] * (1 - f[None, :]) + g[i + 1][:, i + 1] * f[None, :]
    return a * (1 - f[:, None]) + b * f[:, None]


def _ramp(pal, t):
    """Colours along t (0..1) through the palette."""
    t = np.clip(t, 0, 1) * (len(pal) - 1)
    i = np.minimum(t.astype(int), len(pal) - 2)
    f = (t - i)[..., None]
    return pal[i] * (1 - f) + pal[i + 1] * f


def _gradient(rng, pal, px):
    x, y = _grid(px)
    a = rng.random() * np.pi * 2
    t = (x - 0.5) * np.cos(a) + (y - 0.5) * np.sin(a) + 0.5
    if rng.random() < 0.5:
        cx, cy = rng.random(2)
        t = np.hypot(x - cx, y - cy) * 1.2
    return _ramp(pal[[0, 3, 1, 4]], t)


def _bauhaus(rng, pal, px):
    x, y = _grid(px)
    img = np.empty((px, px, 3), np.float32)
    img[:] = pal[0] * 0.6 + 0.4 * np.array([0.93, 0.9, 0.84])
    for _ in range(int(rng.integers(4, 8))):
        c = pal[int(rng.integers(1, len(pal)))]
        cx, cy, r = rng.random(), rng.random(), 0.12 + 0.3 * rng.random()
        k = int(rng.integers(4))
        if k == 0:
            m = np.hypot(x - cx, y - cy) < r
        elif k == 1:
            m = (np.hypot(x - cx, y - cy) < r) & ((y - cy) * (1 if rng.random() < 0.5 else -1) > 0)
        elif k == 2:
            m = (abs(x - cx) < r * 0.8) & (abs(y - cy) < r * 0.5)
        else:
            m = (y - cy > -r) & (abs(x - cx) < (y - cy + r) * 0.6) & (y - cy < r)
        img[m] = c
    return img


def _synthwave(rng, pal, px):
    x, y = _grid(px)
    sky = _ramp(np.array([pal[0] * 0.5, pal[0], pal[3], pal[1]]), y / 0.62)
    img = sky.copy()
    r = 0.24 + 0.06 * rng.random()
    d = np.hypot(x - 0.5, y - 0.5)
    sun = (d < r) & (y < 0.62)
    below = (y - 0.5) / r  # the lower half of the sun cut by gaps that grow downwards
    stripes = (y > 0.5) & ((below * 7) % 1 < below * 0.7)
    img[sun & ~stripes] = _ramp(pal[[1, 4]], (y - 0.5 + r) / (2 * r))[sun & ~stripes]
    img[sun & stripes] = pal[0] * 0.5
    ground = y >= 0.62
    img[ground] = pal[0] * 0.35
    gy = (y - 0.6) / 0.4
    with np.errstate(divide="ignore", invalid="ignore"):
        z = 1 / np.maximum(gy, 1e-3)
        lines_h = np.abs(((z * 0.9) % 1) - 0.5) < 0.06 * z ** 0.3
        lines_v = np.abs((((x - 0.5) * z * 4) % 1) - 0.5) < 0.05 * z ** 0.5
    img[ground & (lines_h | lines_v)] = pal[4] if rng.random() < 0.5 else pal[2]
    return img


def _waves(rng, pal, px):
    x, y = _grid(px)
    img = np.empty((px, px, 3), np.float32)
    img[:] = pal[0]
    n = int(rng.integers(4, 7))
    for i in range(n):
        base = 0.2 + 0.75 * i / n
        f, ph, amp = 1 + 3 * rng.random(), rng.random() * 6.3, 0.03 + 0.06 * rng.random()
        m = y > base + amp * np.sin(x * f * 6.283 + ph)
        img[m] = pal[1 + i % (len(pal) - 1)] * (0.6 + 0.4 * i / n)
    return img


def _marble(rng, pal, px):
    x, y = _grid(px)
    n = _noise(rng, px, 3) + 0.5 * _noise(rng, px, 7) + 0.25 * _noise(rng, px, 15)
    t = np.sin((x * 3 + y * 2 + n * 4) * np.pi) * 0.5 + 0.5
    return _ramp(pal[[0, 2, 1, 3, 4]], t)


def _mosaic(rng, pal, px):
    x, y = _grid(px)
    n = int(rng.integers(4, 9))
    cx, cy = (x * n).astype(int), (y * n).astype(int)
    fx, fy = x * n - cx, y * n - cy
    pick = rng.integers(0, len(pal), (n, n, 2))
    turn = rng.integers(0, 2, (n, n))
    a, b, tr = pick[cy, cx, 0], pick[cy, cx, 1], turn[cy, cx]
    upper = np.where(tr == 1, fx > fy, fx + fy < 1)
    return np.where(upper[..., None], pal[a], pal[b]) * (0.85 + 0.15 * (1 - fy))[..., None]


def _vinyl(rng, pal, px):
    x, y = _grid(px)
    img = _ramp(pal[[0, 3]], y) * 0.5
    r = np.hypot(x - 0.5, y - 0.5) / 0.47
    disc = r < 1
    img[disc] = (0.06 + 0.03 * (np.sin(r * 140) > 0))[disc, None]
    shine = disc & (np.abs(np.arctan2(y - 0.5, x - 0.5) - 0.8) < 0.25)
    img[shine] += 0.08
    img[r < 0.38] = pal[1]
    img[(r < 0.38) & (r > 0.33)] = pal[4]
    img[r < 0.03] = 0.02
    return img


def _rings(rng, pal, px):
    x, y = _grid(px)
    cx, cy = 0.2 + 0.6 * rng.random(2)
    d = np.hypot(x - cx, y - cy)
    k = 6 + 10 * rng.random()
    return pal[((d * k).astype(int)) % len(pal)] * (1 - 0.3 * d)[..., None]


def _mix(img, m, colour):
    """Colour over img where m (0..1)."""
    m = np.clip(m, 0, 1)[..., None]
    return img * (1 - m) + np.asarray(colour, np.float32) * m


def _curve(rng, x, terms=4):
    """A smooth random line over x, about -1..1."""
    y = 0
    for i in range(terms):
        y = y + np.sin(x * (1.2 + 1.7 * i + rng.random()) * 6.283 + rng.random() * 6.3) / (1 + i)
    return y / 1.8


def _dots(px, xs, ys, rs):
    """Soft round dots at (xs, ys) with radius rs, all in 0..1: their mask."""
    m = np.zeros((px, px), np.float32)
    for x, y, r in zip(xs * px, ys * px, rs * px):
        r = max(r, 0.5)
        x0, x1, y0, y1 = (int(max(0, v)) for v in (x - r - 1, x + r + 2, y - r - 1, y + r + 2))
        yy, xx = np.mgrid[y0:min(y1, px), x0:min(x1, px)].astype(np.float32) + 0.5
        m[y0:y1, x0:x1] = np.maximum(m[y0:y1, x0:x1], np.clip(r + 0.5 - np.hypot(xx - x, yy - y), 0, 1))
    return m


def _aurora(rng, pal, px):
    x, y = _grid(px)
    img = _ramp(np.array([pal[0] * 0.3, pal[0] * 0.7, pal[0]]), y)
    n = 60
    img = _mix(img, _dots(px, rng.random(n), rng.random(n) * 0.8, 0.002 + 0.003 * rng.random(n)) * 0.7, (1, 1, 1))
    for i in range(3 + int(rng.integers(2))):
        d = 0.35 + 0.45 * rng.random() + 0.12 * _curve(rng, x) - y  # height over the curtain's lower edge
        rays = 0.65 + 0.35 * np.sin(x * (40 + 50 * rng.random()) + 4 * _curve(rng, x))
        glow = np.where(d > 0, np.exp(-d * (4 + 3 * rng.random())), np.exp(d * 45)) * rays
        img = img + pal[1 + i % 4] * (glow * 0.75)[..., None]
    return img


def _peaks(rng, pal, px):
    x, y = _grid(px)
    img = _ramp(np.array([pal[0], pal[1], pal[3]]) * 0.9 + 0.05, y / 0.75)
    img = _mix(img, _dots(px, 0.2 + 0.6 * rng.random(1), 0.18 + 0.2 * rng.random(1), 0.07 + 0.06 * rng.random(1)), pal[3] * 0.4 + 0.6)
    n = 5
    for i in range(n):
        ridge = 0.42 + 0.12 * i + (0.10 - 0.012 * i) * _curve(rng, x, 4)
        ridge = ridge + 0.02 * np.abs(((x * (7 + 5 * rng.random()) + rng.random()) % 1) - 0.5)
        img = _mix(img, (y - ridge) * px + 0.5, pal[2] * (0.75 - 0.75 * i / (n - 1)) + pal[0] * (0.25 + 0.25 * i / (n - 1)))
    return img


def _galaxy(rng, pal, px):
    x, y = _grid(px)
    img = np.empty((px, px, 3), np.float32)
    img[:] = pal[0] * 0.25
    for i in range(3):
        n = (0.6 * _noise(rng, px, 3 + i) + 0.27 * _noise(rng, px, 7 + i) + 0.13 * _noise(rng, px, 15 + i)) ** 2
        img = img + pal[1 + i] * (np.clip(n - 0.12, 0, 1) * 1.7)[..., None]
    n = 150
    img = _mix(img, _dots(px, rng.random(n), rng.random(n), 0.0015 + 0.005 * rng.random(n) ** 4), (1, 1, 1))
    if rng.random() < 0.6:  # a planet, lit from one side
        cx, cy, r, a = 0.2 + 0.6 * rng.random(), 0.2 + 0.6 * rng.random(), 0.09 + 0.14 * rng.random(), rng.random() * 6.3
        lit = np.clip(0.55 + ((x - cx) * np.cos(a) + (y - cy) * np.sin(a)) / r * 0.6, 0.06, 1)
        ball = _ramp(pal[[1, 3, 2]], (y - cy) / r * 0.5 + 0.5 + 0.1 * _noise(rng, px, 8)) * lit[..., None]
        m = np.clip((r - np.hypot(x - cx, y - cy)) * px + 0.5, 0, 1)[..., None]
        img = img * (1 - m) + ball * m
    return img


def _plasma(rng, pal, px):
    x, y = _grid(px)
    f = 2 + 4 * rng.random(4)
    ph = rng.random(4) * 6.3
    v = (np.sin(x * f[0] * 2 + ph[0]) + np.sin(y * f[1] * 2 + ph[1]) + np.sin((x + y) * f[2] * 1.6 + ph[2])
         + np.sin(np.hypot(x - 0.3, y - 0.6) * f[3] * 4 + ph[3]))
    return _ramp(pal, np.sin(v * 1.6) * 0.5 + 0.5)


def _stripes(rng, pal, px):
    x, y = _grid(px)
    a = [0, np.pi / 4, -np.pi / 4, np.pi / 2, np.pi / 6][int(rng.integers(5))]
    t = (x - 0.5) * np.cos(a) + (y - 0.5) * np.sin(a) + 0.75
    if rng.random() < 0.35:
        t = t + 0.03 * np.sin(((x - 0.5) * np.sin(a) - (y - 0.5) * np.cos(a)) * 25)
    img = np.empty((px, px, 3), np.float32)
    img[:] = pal[0]
    at, last = 0.0, 0
    while at < 1.6:
        k = int(rng.integers(len(pal) - 1))
        last = (last + 1 + k) % len(pal)  # never the same colour twice in a row
        img = _mix(img, (t - at) * px + 0.5, pal[last])
        at += 0.02 + 0.13 * rng.random() ** 1.5
    return img


def _contour(rng, pal, px):
    x, y = _grid(px)
    n = _noise(rng, px, 3) + 0.35 * _noise(rng, px, 7)
    k = 9 + int(rng.integers(8))
    v = n / 1.35 * k
    gy, gx = np.gradient(v)
    line = np.clip(px * 0.007 + 0.5 - np.abs(((v + 0.5) % 1) - 0.5) / np.maximum(np.hypot(gx, gy), 1e-4), 0, 1)
    ground = _ramp(np.array([pal[0] * 0.6, pal[0], pal[2] * 0.6]), np.floor(v) / k)
    return _mix(ground, line, pal[3] * 0.8 + 0.2)


def _spiral(rng, pal, px):
    x, y = _grid(px)
    cx, cy = 0.35 + 0.3 * rng.random(2)
    r, a = np.hypot(x - cx, y - cy) + 1e-3, np.arctan2(y - cy, x - cx)
    arms, twist = 2 + int(rng.integers(5)), (2 + 5 * rng.random()) * (1 if rng.random() < 0.5 else -1)
    v = np.sin(a * arms + np.log(r) * twist * 1.5)
    img = _ramp(pal[[0, 2, 1]], r * 1.3)
    img = _mix(img, v * r * px / 5 + 0.5, pal[3])
    return _mix(img, (np.sin(a * arms + np.log(r) * twist * 1.5 + 1.2) - 0.75) * r * px / 5 + 0.5, pal[4])


def _tiles(rng, pal, px):
    x, y = _grid(px)
    n = int(rng.integers(4, 9))
    cx, cy = (x * n).astype(int), (y * n).astype(int)
    fx, fy = x * n - cx, y * n - cy
    fx = np.where(rng.integers(0, 2, (n, n))[cy, cx] == 1, 1 - fx, fx)
    d = np.minimum(np.abs(np.hypot(fx, fy) - 0.5), np.abs(np.hypot(1 - fx, 1 - fy) - 0.5))
    img = np.where(((cx + cy) % 2 == 0)[..., None], pal[0], pal[0] * 0.8 + pal[2] * 0.2).astype(np.float32)
    s = px / n
    img = _mix(img, (0.17 - d) * s + 0.5, pal[1])
    return _mix(img, (0.07 - d) * s + 0.5, pal[3])


def _kaleido(rng, pal, px):
    x, y = _grid(px)
    r, a = np.hypot(x - 0.5, y - 0.5), np.arctan2(y - 0.5, x - 0.5)
    k = [6, 8, 10, 12][int(rng.integers(4))]
    w = np.pi / k
    a = np.abs((a + rng.random() * w) % (2 * w) - w)
    u, v = r * np.cos(a), r * np.sin(a)
    f = 8 + 14 * rng.random(3)
    t = np.sin(u * f[0] * 2 + rng.random() * 6) + np.sin(v * f[1] * 3 + rng.random() * 6) + np.sin((u - v) * f[2] * 2)
    return _ramp(pal[[0, 1, 4, 2, 3]], t / 6 + 0.5) * (1.1 - 0.7 * r)[..., None]


def _skyline(rng, pal, px):
    x, y = _grid(px)
    img = _ramp(np.array([pal[0] * 0.5, pal[0], pal[1]]), y / 0.9)
    img = _mix(img, _dots(px, 0.2 + 0.6 * rng.random(1), 0.2 + 0.15 * rng.random(1), 0.08 + 0.07 * rng.random(1)), pal[3])
    for layer in range(3):
        at, dark = -0.02, pal[0] * (0.75 - 0.3 * layer) + pal[1] * (0.25 - 0.12 * layer)
        while at < 1:
            w, top = 0.05 + 0.09 * rng.random(), 0.36 + 0.15 * layer + 0.2 * rng.random()
            lit = rng.random((40, 8)) < 0.4
            m = (x >= at) & (x < at + w) & (y > top)
            img[m] = dark
            if layer:
                wx, wy = (x - at) / 0.018, (y - top) / 0.026
                win = m & (wx % 1 > 0.3) & (wy % 1 > 0.4) & (x > at + 0.006) & (x < at + w - 0.006)
                ix, iy = np.clip(wx.astype(int), 0, 7), np.clip(wy.astype(int), 0, 39)
                img[win & lit[iy, ix]] = pal[3 if layer == 1 else 2] * 0.85 + 0.1
            at += w + 0.012 * rng.random()
    return img


def _equaliser(rng, pal, px):
    x, y = _grid(px)
    img = _ramp(np.array([pal[0] * 0.4, pal[0]]), y)
    n = [12, 16, 24][int(rng.integers(3))]
    t = np.linspace(0, 1, n, endpoint=False)
    high = np.clip(0.42 + 0.28 * _curve(rng, t) + 0.14 * (rng.random(n) - 0.5), 0.06, 0.85)
    i = (x * n).astype(int)
    mirror = rng.random() < 0.5
    h = np.abs(y - 0.5) * 2 if mirror else 1 - y
    on = (h < high[i]) & (np.abs(x * n - i - 0.5) < 0.38)
    if rng.random() < 0.6:
        on &= (h * (18 if mirror else 30)) % 1 > 0.25  # LED segments
    col = _ramp(pal[[1, 3, 2]], h / 0.85)
    return np.where(on[..., None], col, img)


def _halftone(rng, pal, px):
    x, y = _grid(px)
    n = 12 + int(rng.integers(12))
    a = 0.3 + rng.random()
    u, v = ((x * np.cos(a) + y * np.sin(a)) * n), ((y * np.cos(a) - x * np.sin(a)) * n)
    cx, cy = rng.random(2)
    big = np.clip(1.05 - np.hypot(x - cx, y - cy) * (0.9 + 0.4 * rng.random()), 0.05, 1)
    d = np.hypot(u % 1 - 0.5, v % 1 - 0.5)
    ground = _ramp(pal[[0, 2]], (x + y) / 2 * 0.8)
    return _mix(ground, (big * 0.62 - d) * px / n + 0.5, pal[3] if rng.random() < 0.5 else pal[1])


def _sunburst(rng, pal, px):
    x, y = _grid(px)
    cx, cy = [(0.5, 0.5), (0.5, 0.95), (0.05, 0.95), (0.5, 0.7)][int(rng.integers(4))]
    r, a = np.hypot(x - cx, y - cy), np.arctan2(y - cy, x - cx)
    n = [8, 10, 12, 16][int(rng.integers(4))]
    v = np.sin(a * n + rng.random() * 6.3 + (r * 3 if rng.random() < 0.3 else 0))
    img = _mix(np.ones((px, px, 3), np.float32) * pal[1], v * r * px / n * 1.2 + 0.5, pal[3])
    img = img * (1 - 0.45 * np.clip(r, 0, 1))[..., None]
    rad = 0.12 + 0.1 * rng.random()
    img = _mix(img, (rad * 1.18 - r) * px + 0.5, pal[0])
    return _mix(img, (rad - r) * px + 0.5, pal[2])


def _glitch(rng, pal, px):
    x, y = _grid(px)
    base = _ramp(pal[[0, 2, 1, 3]], _noise(rng, px, 2) * 0.6 + y * 0.5)
    n = 26
    cut = np.sort(rng.random(n))
    move = (rng.random(n + 1) - 0.5) * (rng.random(n + 1) < 0.55) * 0.35
    ink = rng.random(n + 1) < 0.16
    band = np.searchsorted(cut, y[:, 0])
    out = base.copy()
    for row in range(px):
        s = int(round(move[band[row]] * px))
        out[row, :, 0] = np.roll(base[row, :, 0], s + int(0.02 * px))
        out[row, :, 1] = np.roll(base[row, :, 1], s)
        out[row, :, 2] = np.roll(base[row, :, 2], s - int(0.02 * px))
        if ink[band[row]]:
            out[row] = out[row] * 0.35 + pal[1 + band[row] % 4] * 0.65
    return out * (0.9 + 0.1 * (np.sin(y * 6.283 * 60) > 0))[..., None]


def _finish(img, kind, rng, pal, px):
    """A last touch over the whole picture, under the text."""
    x, y = _grid(px)
    r = np.hypot(x - 0.5, y - 0.5)
    if kind == "Vignette":
        return img * (1 - 0.75 * np.clip(r * 1.5 - 0.35, 0, 1))[..., None]
    if kind == "Scanlines":
        return img * (0.82 + 0.18 * np.sin(y * 6.283 * 32))[..., None]
    if kind == "Light leak":
        a, side = rng.random() * 6.3, 0.35 + 0.25 * rng.random()
        t = np.clip(((x - 0.5) * np.cos(a) + (y - 0.5) * np.sin(a) + 0.7 - side) * 1.6, 0, 1) ** 2
        return 1 - (1 - np.clip(img, 0, 1)) * (1 - np.array([1.0, 0.55, 0.25], np.float32) * t[..., None] * 0.8)
    if kind == "Dots":
        d = np.hypot((x * 32) % 1 - 0.5, (y * 32) % 1 - 0.5)
        return img * (1 - 0.35 * np.clip((d - 0.38) * 6, 0, 1))[..., None]
    if kind == "Worn":
        n = _noise(rng, px, 90) * 0.4 + _noise(rng, px, 23) * 0.3 + _noise(rng, px, 6) * 0.3
        ring = np.abs(r - 0.46) < 0.006
        img = _mix(img, np.clip((n - 0.6) * 7, 0, 1) * 0.4, (0.9, 0.87, 0.8))
        return _mix(img, ring * n * 0.5, (0.9, 0.87, 0.8))
    if kind == "Duotone":
        lum = np.clip(img, 0, 1) @ np.array([0.3, 0.59, 0.11], np.float32)
        lo, hi = np.percentile(lum, (2, 98))
        lum = (lum - lo) / max(hi - lo, 0.05)
        light = pal[1 + int(np.argmax([c.sum() for c in pal[1:]]))]
        return _ramp(np.array([pal[0] * 0.6, light * 0.75 + 0.25], np.float32), lum)
    return img


FINISHES = ["None", "None", "Vignette", "Scanlines", "Light leak", "Dots", "Worn", "Duotone"]  # Random: often none


DRAW = {"Gradient": _gradient, "Bauhaus": _bauhaus, "Synthwave": _synthwave, "Waves": _waves, "Marble": _marble,
        "Mosaic": _mosaic, "Vinyl": _vinyl, "Rings": _rings, "Aurora": _aurora, "Peaks": _peaks, "Galaxy": _galaxy,
        "Plasma": _plasma, "Stripes": _stripes, "Contour": _contour, "Spiral": _spiral, "Tiles": _tiles,
        "Kaleido": _kaleido, "Skyline": _skyline, "Equaliser": _equaliser, "Halftone": _halftone,
        "Sunburst": _sunburst, "Glitch": _glitch}


FRAMES = ["Box", "Rounded", "Circle", "Banner", "Ribbon", "Brackets", "Underline", "Stamp",
          "Double", "Hexagon", "Ticket", "Neon tube", "Film", "Plaque"]


def _paint(img, alpha, colour):
    a = np.clip(alpha, 0, 1)[..., None]
    return img * (1 - a) + np.asarray(colour, np.float32) * a


def _rect_d(px, cx, cy, hw, hh, r=0.0):
    """Distance in pixels from a (rounded) rectangle's edge, negative inside."""
    y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
    qx, qy = np.abs(x - cx) - hw + r, np.abs(y - cy) - hh + r
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def _circle_d(px, cx, cy, r):
    y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
    return np.hypot(x - cx, y - cy) - r


def _fill(d):
    return np.clip(0.5 - d, 0, 1)


def _line(d, t):
    return np.clip(0.5 - (np.abs(d) - t / 2), 0, 1)


def _frame(img, frame, box, px, pal):
    """A frame around the text box: (picture, colour under the text or None)."""
    if not box or frame == "None":
        return img, None
    x0, y0, x1, y1 = box
    pad = max(3.0, px * 0.04)
    t = max(1.0, px * 0.012)  # line width
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hw, hh = (x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad * 0.8
    sat = [max(c) - min(c) for c in pal[1:]]
    accent = pal[1 + int(np.argmax(sat))] * 0.8 + 0.2
    ground = pal[0] * 0.55
    if frame in ("Box", "Rounded"):
        r = hh if frame == "Rounded" else 0.0
        d = _rect_d(px, cx, cy, hw, hh, r)
        img = _paint(img, _fill(d) * 0.78, ground)
        img = _paint(img, _line(d, t), accent)
        if frame == "Box":
            img = _paint(img, _line(_rect_d(px, cx, cy, hw + 3 * t, hh + 3 * t), t * 0.6), accent)
        return img, ground
    if frame in ("Circle", "Stamp"):
        r = min(px * 0.47, np.hypot(hw, hh))
        d = _circle_d(px, cx, cy, r)
        img = _paint(img, _fill(d) * 0.82, ground)
        img = _paint(img, _line(d, t * 1.4), accent)
        if frame == "Circle":
            img = _paint(img, _line(d + 3 * t, t * 0.6), accent)
        else:  # stamp: a ring of dots inside the edge
            n = 28
            for i in range(n):
                a = i / n * 2 * np.pi
                img = _paint(img, _fill(_circle_d(px, cx + np.cos(a) * (r - 4 * t), cy + np.sin(a) * (r - 4 * t), t)), accent)
        return img, ground
    if frame == "Banner":
        d = _rect_d(px, px / 2, cy, px, hh)
        img = _paint(img, _fill(d) * 0.75, ground)
        for off in (hh + 2 * t, -hh - 2 * t):
            img = _paint(img, _line(_rect_d(px, px / 2, cy + off, px, 0), t * 0.8), accent)
        return img, ground
    if frame == "Ribbon":
        y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
        n = hh * 0.9  # notch depth
        left, right = cx - hw - n, cx + hw + n
        inside = (np.abs(y - cy) <= hh) & (x >= left) & (x <= right)
        notch = (np.abs(y - cy) < hh * (1 - (x - left) / n)) | (np.abs(y - cy) < hh * (1 - (right - x) / n))
        img = _paint(img, (inside & ~notch).astype(np.float32) * 0.85, accent * 0.6)
        img = _paint(img, _line(_rect_d(px, cx, cy, hw - t * 2, hh - t * 2), t * 0.6), pal[0] * 0.3 + 0.7)
        return img, accent * 0.6
    if frame == "Brackets":
        d = _rect_d(px, cx, cy, hw, hh)
        y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
        corner = (np.abs(x - cx) > hw * 0.6) & (np.abs(y - cy) > hh * 0.35)
        img = _paint(img, _fill(d) * 0.45, ground)
        img = _paint(img, _line(d, t * 1.6) * corner, accent)
        return img, None
    if frame == "Underline":
        ly = y1 + pad * 0.7
        img = _paint(img, _line(_rect_d(px, cx, ly, hw * 0.9, 0), t * 1.2), accent)
        y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
        dia = np.abs(x - cx) + np.abs(y - ly) - pad * 0.7
        img = _paint(img, _fill(dia), accent)
        img = _paint(img, _line(_rect_d(px, cx, y0 - pad * 0.7, hw * 0.4, 0), t * 0.7), accent)
        return img, None
    y, x = np.mgrid[0:px, 0:px].astype(np.float32) + 0.5
    if frame == "Double":  # a solid label with a light line inside
        d = _rect_d(px, cx, cy, hw + 2 * t, hh + 2 * t, pad * 0.5)
        img = _paint(img, _fill(d), accent * 0.55)
        return _paint(img, _line(d + 3 * t, t * 0.8), accent * 0.4 + 0.6), accent * 0.55
    if frame == "Hexagon":
        w = min(px * 0.49, hw + hh * 0.7)
        d = np.maximum(np.abs(y - cy) - hh, (np.abs(x - cx) - w + np.abs(y - cy) * 0.58) * 0.865)
        img = _paint(img, _fill(d) * 0.82, ground)
        return _paint(img, _line(d, t * 1.4), accent), ground
    if frame == "Ticket":
        w = min(px * 0.48, hw + pad)
        paper = accent * 0.35 + 0.62
        d = _rect_d(px, cx, cy, w, hh + t)
        for sx in (-1, 1):  # a bite on each side
            d = np.maximum(d, -_circle_d(px, cx + sx * w, cy, min(hh, pad) * 0.8))
        img = _paint(img, _fill(d), paper)
        dash = (np.floor(y / max(2.0, t * 2)) % 2 == 0) & (np.abs(y - cy) < hh)
        for sx in (-1, 1):
            img = _paint(img, _line(x - (cx + sx * (w - pad * 1.1)), t * 0.8) * dash, pal[0] * 0.6)
        return img, paper
    if frame == "Neon tube":
        d = _rect_d(px, cx, cy, hw, hh, min(hh, pad))
        img = _paint(img, _fill(d) * 0.6, ground)
        img = img + (accent * 1.1) * np.exp(-np.abs(d) / (px * 0.022))[..., None] * 0.8
        return _paint(img, _line(d, t), accent * 0.3 + 0.7), ground
    if frame == "Film":
        d = np.abs(y - cy) - hh - pad
        img = _paint(img, _fill(d) * 0.92, (0.04, 0.04, 0.05))
        n = 14
        fx = np.abs((x / px * n) % 1 - 0.5) * px / n
        for off in (hh + pad * 0.45, -hh - pad * 0.45):
            hole = np.maximum(fx - px / n * 0.27, np.abs(y - cy - off) - pad * 0.26)
            img = _paint(img, _fill(hole), pal[3] * 0.4 + 0.55)
        return img, np.array([0.04, 0.04, 0.05], np.float32)
    if frame == "Plaque":  # metal plate with a screw in each corner
        w, h = min(px * 0.48, hw + pad * 0.6), hh + pad * 0.4
        d = _rect_d(px, cx, cy, w, h, pad * 0.4)
        shade = 0.62 + 0.22 * np.cos((y - cy) / h * 2.6) + 0.03 * np.sin(y / px * 6.283 * 45)
        a = np.clip(_fill(d), 0, 1)[..., None]
        img = img * (1 - a) + (accent * 0.25 + 0.7) * shade[..., None] * a
        img = _paint(img, _line(d, t), pal[0] * 0.4)
        for sx in (-1, 1):
            for sy in (-1, 1):
                img = _paint(img, _fill(_circle_d(px, cx + sx * (w - pad * 0.55), cy + sy * (h - pad * 0.55), t * 1.3)), pal[0] * 0.4)
        return img, (accent * 0.25 + 0.7) * 0.8
    return img, None


def _picture(key, px, p, text, place=None):
    rng = _rng(int(p["seed"]), key)
    style = p["style"] if p["style"] in DRAW else STYLES[int(rng.integers(len(STYLES)))]
    pal = _palette(rng, p["colours"])
    frame = p.get("frame", "None")
    if frame == "Random":  # every choice before drawing: the same picture at every size
        frame = FRAMES[int(rng.integers(len(FRAMES)))]
    img = DRAW[style](rng, pal, px)
    finish = p.get("finish", "None")
    fr = _rng(int(p["seed"]), key, "finish")
    if finish == "Random":
        finish = FINISHES[int(fr.integers(len(FINISHES)))]
    if finish != "None":
        img = _finish(img, finish, fr, pal, px)
    g = p["grain"] / 100.0
    if g:
        grain = _rng(int(p["seed"]), key, "grain").random((px, px, 1), np.float32)
        img = img + (grain - 0.5) * 0.12 * g
    out = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    if text:
        y = {"Middle": 0.5, "Bottom": 0.82, "Top": 0.18}[place or p["text_place"]]
        on_label = style == "Vinyl" and y == 0.5
        size = p["text_size"] / 100.0 * (0.6 if on_label else 1)
        if on_label:
            frame = "None"  # the record's label is the frame
        width = 0.62 if frame in ("Circle", "Stamp", "Hexagon") else 0.7 if frame in ("Ticket", "Plaque") else 0.8 if frame != "None" else 0.9
        font = "pixel" if p["font"] == "Pixel" else ""
        box = text_box(out, text, size=size, y=y, font=font, width=width)  # noqa: F821  given by radio-lxst
        img, ground = _frame(img, frame, box, px, pal)
        out = (np.clip(img, 0, 1) * 255).astype(np.uint8)
        if ground is None:
            ground = img[int(px * max(0, y - 0.15)):int(px * min(1, y + 0.15))]
        dark = float((np.asarray(ground, np.float32) @ np.array([0.3, 0.59, 0.11], np.float32)).mean()) < 0.6
        out = draw_text(out, text, size=size, y=y, width=width,  # noqa: F821  given by radio-lxst
                        colour=(250, 250, 250) if dark else (15, 15, 15), shadow=dark, outline=True, font=font)
    return out


def _clean(title):
    """'03 - Artist - Song.flac' -> 'Artist - Song'."""
    return re.sub(r"^\s*\d{1,3}\s*[-._)]\s*", "", title or "").replace("_", " ").strip()


def logo(name, px, p):
    if p["draw"] == "Covers only":
        return None  # the station keeps its usual logo
    return _picture(("logo", name), px, p, name if p["logo_text"] else "")


def cover(info, px, p):
    if p["draw"] == "Logo only":
        return None
    by = p["one_cover_per"]
    key = (info.get("station") if by == "Station" else info.get("id") or info.get("title") or info.get("folder") if by == "Track"
           else info.get("folder"))
    text = {"Title": _clean(info.get("title")) or info.get("folder"), "Folder": info.get("folder"),
            "Station": info.get("station"), "None": ""}[p["cover_text"]]
    return _picture(("cover", key), px, p, text)


def fill(info, p):
    """Fill tracks without cover: the cover drawn on air is saved for the track or its whole folder."""
    if not p.get("fill_tracks_without_cover") or p["draw"] == "Logo only":
        return None
    per_track = p["one_cover_per"] == "Track" or p["cover_text"] == "Title" and info.get("title")
    return "track" if per_track and info.get("id") else "folder"
