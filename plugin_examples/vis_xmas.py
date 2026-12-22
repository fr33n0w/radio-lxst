"""Christmas: a tree with lights on the music, falling snow, a star that flashes on the kicks."""
import numpy as np

NAME = "Christmas"
KIND = "vis"
ABOUT = "A Christmas tree: its lights follow the music, the star flashes on the kicks, the snow falls faster when it gets loud."
PARAMS = {"snow": (0.0, 400.0, 160.0, "flakes"), "lights": (10.0, 80.0, 40.0, ""), "presents": True, "greeting": True}
LIGHT_COLOURS = np.array([(255, 60, 60), (255, 200, 40), (60, 160, 255), (80, 255, 120), (255, 120, 255)], float)
_s = {"size": None}
GLYPHS = {  # 5x7 letters for the greeting
    "M": "10001 11011 10101 10101 10001 10001 10001", "E": "11111 10000 10000 11110 10000 10000 11111",
    "R": "11110 10001 10001 11110 10100 10010 10001", "Y": "10001 10001 01010 00100 00100 00100 00100",
    "C": "01110 10001 10000 10000 10000 10001 01110", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "01110 00100 00100 00100 00100 00100 01110", "S": "01111 10000 10000 01110 00001 00001 11110",
    "T": "11111 00100 00100 00100 00100 00100 00100", "A": "01110 10001 10001 11111 10001 10001 10001",
}


def _word(word, s):
    """A word as a mask, each font dot s x s pixels."""
    cols = []
    for ch in word:
        g = np.array([[c == "1" for c in row] for row in GLYPHS[ch].split()])
        cols += [g, np.zeros((7, 1), bool)]
    m = np.hstack(cols[:-1])
    ry = (np.arange(int(m.shape[0] * s)) / s).astype(int)
    rx = (np.arange(int(m.shape[1] * s)) / s).astype(int)
    return m[ry][:, rx]


def _greeting(bg, word, cx, cy, s):
    """Red letters with a gold edge, centred at cx, cy."""
    h, w = bg.shape[:2]
    m = _word(word, s)
    o = max(1, int(s * 0.45))
    mh, mw = m.shape
    big = np.zeros((mh + 2 * o, mw + 2 * o), bool)
    for dy in range(-o, o + 1):
        for dx in range(-o, o + 1):
            if dx * dx + dy * dy <= o * o + 1:
                big[o + dy:o + dy + mh, o + dx:o + dx + mw] |= m
    y0, x0 = int(cy - big.shape[0] / 2), int(cx - big.shape[1] / 2)
    y1, x1 = min(h, y0 + big.shape[0]), min(w, x0 + big.shape[1])
    if y0 < 0 or x0 < 0 or y1 <= y0 or x1 <= x0:
        return
    edge = big[:y1 - y0, :x1 - x0]
    fill = np.zeros_like(big)
    fill[o:o + mh, o:o + mw] = m
    fill = fill[:y1 - y0, :x1 - x0]
    area = bg[y0:y1, x0:x1]
    area[edge] = (245, 195, 60)
    shade = np.linspace(1.0, 0.65, area.shape[0])[:, None, None] * np.ones((1, area.shape[1], 1))
    red = np.array([225, 30, 40], np.float32) * shade
    area[fill] = red[fill]
_sprites = {}


def _sprite(r):
    """A round light: bright centre, soft glow to the edge."""
    if r not in _sprites:
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        d = np.sqrt(xx * xx + yy * yy) / r
        _sprites[r] = np.clip(np.exp(-d * d * 4) + (d < 0.3) * 0.6, 0, 1.2).astype(np.float32)
    return _sprites[r]


def _add(img, y, x, r, colour, k):
    """Add a glowing dot (float picture)."""
    h, w = img.shape[:2]
    spr = _sprite(r)
    y0, x0 = y - r, x - r
    ys, xs = slice(max(0, y0), min(h, y0 + 2 * r + 1)), slice(max(0, x0), min(w, x0 + 2 * r + 1))
    if ys.start < ys.stop and xs.start < xs.stop:
        img[ys, xs] += colour * k * spr[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0, None]


def _setup(h, w, p):
    rng = np.random.default_rng(7)
    _s["size"] = (h, w, int(p["lights"]), bool(p["presents"]), bool(p["greeting"]))
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    _s["rows"] = ys.astype(int)
    # sky, stars, moon
    bg = np.dstack([4 + 10 * ys / h, 10 + 30 * ys / h, 30 + 55 * ys / h]).astype(np.float32)
    for _ in range(int(w * h / 900)):
        y, x = int(rng.uniform(0, h * 0.6)), int(rng.uniform(0, w))
        bg[y, x] += rng.uniform(60, 180)
    S = min(h * 0.80, w * 0.9 / 0.78)  # tree height: same shape in a window or in a wide display
    mr = max(3.0, S * 0.07)
    mx, my = w * 0.85 if w > h * 2.2 else w * 0.82, h * 0.16
    d = np.hypot(xs - mx, ys - my)
    bg += np.clip(1 - (d - mr) / 2, 0, 1)[..., None] * (np.array([235, 235, 210]) - bg)
    bg += (np.exp(-(d / (mr * 3)) ** 2) * 25)[..., None]
    # snowy hills
    hill = h * 0.80 + np.sin(xs[0] / w * 7 + 1) * h * 0.04 + np.sin(xs[0] / w * 17) * h * 0.02
    far = ys >= (hill[None, :] - h * 0.07)
    bg[far] = bg[far] * 0.35 + np.array([150, 165, 195]) * 0.65
    near = ys >= hill[None, :]
    bg[near] = (200 + 20 * (ys[near] - hill[xs[near].astype(int)]) / h)[:, None] * np.array([1.0, 1.03, 1.1])
    # the tree: five tiers with drooping tips, light on the right, shadow under each tier
    cx, base = w / 2, h * 0.86
    trunk_h = S * 0.08
    bottom, top = base - trunk_h, base - S
    tree = np.zeros((h, w), bool)
    shade = np.zeros((h, w), np.float32)
    n = 5
    tiers = []
    for i in range(n):
        t0 = top + (bottom - top) * (i / n) * 0.82
        t1 = top + (bottom - top) * ((i + 1) / n)
        half_b = S * 0.39 * (0.30 + 0.70 * (i + 1) / n)
        rel = np.clip((ys - t0) / (t1 - t0), 0, None)
        half = half_b * rel ** 0.85
        u = (xs - cx) / max(half_b, 1)
        edge = t1 + (t1 - t0) * 0.12 * np.cos(u * np.pi * (3 + i)) ** 2 * (1 - abs(u))  # scalloped hem
        m = (ys >= t0) & (ys <= edge) & (abs(xs - cx) <= half)
        shade[m] = 0.55 + 0.30 * np.clip(rel[m], 0, 1) + 0.25 * (xs[m] - cx) / max(half_b, 1)
        tree |= m
        tiers.append((t0, t1, half_b))
    needles = rng.uniform(0.82, 1.18, (h, w)).astype(np.float32)
    green = np.array([18, 100, 42], np.float32)
    tcol = green * (shade * needles)[..., None]
    trunk = (ys >= bottom - 2) & (ys <= base) & (abs(xs - cx) <= S * 0.045)
    bg[trunk] = np.array([95, 60, 30]) * (0.8 + 0.4 * ((xs[trunk] - cx) / (S * 0.045) + 1) / 2)[:, None]
    # garlands and baubles drawn on the tree, lights placed on the garlands
    gold = np.array([240, 200, 90], np.float32)
    spots = []
    for t0, t1, hb in tiers[1:]:
        for frac in (0.45, 0.85):
            y_line = t0 + (t1 - t0) * frac
            hw = hb * frac ** 0.85 * 0.92
            gx = np.linspace(cx - hw, cx + hw, max(8, int(hw * 2)))
            gy = y_line + (t1 - t0) * 0.10 * np.sin((gx - cx) / max(hw, 1) * np.pi * 1.5) ** 2
            for x, y in zip(gx.astype(int), gy.astype(int)):
                if 0 <= y < h and 0 <= x < w and tree[y, x]:
                    tcol[y, x] = gold * (0.8 + 0.2 * rng.random())
            spots += list(zip(gy, gx))
    br = max(1, int(S * 0.018))
    for _ in range(int(n * 3)):
        y, x = spots[rng.integers(len(spots))]
        y = int(y + br * 2)
        x = int(x)
        col = np.array([(200, 30, 40), (220, 180, 60), (90, 120, 230), (210, 210, 220)][rng.integers(4)], np.float32)
        m = (np.hypot(xs - x, ys - y) <= br) & tree
        tcol[m] = col * (0.7 + 0.5 * np.clip(1 - np.hypot(xs[m] - x + br * 0.4, ys[m] - y + br * 0.4) / br, 0, 1))[:, None]
    bg[tree] = tcol[tree]
    # presents
    if p["presents"]:
        bw = S * 0.13
        for k, (dx, col, rib) in enumerate(((-0.33, (180, 30, 40), (240, 210, 90)), (0.22, (40, 90, 180), (230, 230, 240)),
                                             (0.36, (200, 160, 40), (170, 30, 40)))):
            x0, sz = cx + dx * S, bw * (1.0 - 0.15 * k)
            m = (xs >= x0 - sz / 2) & (xs <= x0 + sz / 2) & (ys >= base - sz) & (ys <= base)
            bg[m] = np.array(col) * (0.85 + 0.3 * (xs[m] - x0 + sz / 2) / sz)[:, None]
            r = (m & ((abs(xs - x0) <= max(1, sz * 0.07)) | (abs(ys - (base - sz / 2)) <= max(1, sz * 0.07))))
            bg[r] = rib
    if p["greeting"]:
        side = cx - S * 0.39 - 4  # room left and right of the tree
        s = min(side * 0.92 / 54, h * 0.2 / 7)  # CHRISTMAS is 53 dots wide
        if s >= 1:
            cy = h * 0.45 if h > 150 else h * 0.42
            _greeting(bg, "MERRY", side / 2, cy, s)
            _greeting(bg, "CHRISTMAS", w - side / 2, cy, s)
    _s["bg"] = np.clip(bg, 0, 255).astype(np.uint8)
    _s["tree"], _s["tree_rgb"] = tree, bg[tree].astype(np.float32)
    nl = int(p["lights"])
    pick = rng.choice(len(spots), size=min(nl, len(spots)), replace=False)
    _s["lights"] = np.array([spots[i] for i in pick]).astype(int).reshape(-1, 2)
    _s["lband"] = rng.integers(0, 32, len(pick))
    _s["lcol"] = LIGHT_COLOURS[rng.integers(0, len(LIGHT_COLOURS), len(pick))]
    _s["lr"] = max(1.0, S / 70)
    # five-point star
    sr, sy = max(3.0, S * 0.06), top - S * 0.01
    ang = np.arctan2(xs - cx, -(ys - sy))
    rr = np.hypot(xs - cx, ys - sy)
    lim = sr * (0.45 + 0.55 * np.abs(np.cos(ang * 2.5)) ** 3)
    _s["star"] = rr <= lim
    _s["star_at"] = (int(sy), int(cx), int(sr))
    _s["flakes"] = np.stack([rng.uniform(0, h, 400), rng.uniform(0, w, 400), rng.uniform(0.4, 1.4, 400)], axis=1)
    _s["ground"] = np.zeros(w)


def draw(img, a, p):
    h, w, _ = img.shape
    if _s["size"] != (h, w, int(p["lights"]), bool(p["presents"]), bool(p["greeting"])):
        _setup(h, w, p)
    img[:] = _s["bg"]
    g = _s["ground"]
    img[_s["rows"] >= (h - 1 - g)[None, :]] = (225, 230, 240)  # snow piling up
    img[_s["tree"]] = np.minimum(255, _s["tree_rgb"] * (0.9 + 0.3 * a.bass)).astype(np.uint8)
    out = img.astype(np.float32)
    lr = _s["lr"]
    for (y, x), b, c in zip(_s["lights"], _s["lband"], _s["lcol"]):
        v = 0.2 + 0.8 * float(a.bands[b])
        _add(out, y, x, max(2, int(lr * (2 + v * 3))), c, v * 1.6)
    sy, sx, sr = _s["star_at"]
    glow = 1.0 + (1.5 if a.beat else 0.4 * a.level)
    _add(out, sy, sx, max(3, int(sr * 1.8 * glow)), np.array([255, 220, 120], np.float32), 0.5 * glow)
    out[_s["star"]] = (255, 255, 210) if a.beat else (255, 215, 60)
    img[:] = np.minimum(255, out).astype(np.uint8)
    f = _s["flakes"]
    fl = f[:int(p["snow"])]
    fl[:, 0] += fl[:, 2] * (0.6 + a.level * 2.5) * h / 270
    fl[:, 1] += np.sin(a.t * 1.3 + fl[:, 2] * 7) * 0.4
    landed = fl[:, 0] >= h - 1 - g[np.clip(fl[:, 1], 0, w - 1).astype(int)]
    for x in fl[landed, 1].astype(int) % w:
        if g[x] < h * 0.06:
            g[max(0, x - 1):x + 2] += 0.15
    fl[landed, 0] = 0
    fl[landed, 1] = np.random.uniform(0, w, landed.sum())
    yi, xi = np.clip(fl[:, 0], 0, h - 1).astype(int), (fl[:, 1] % w).astype(int)
    img[yi, xi] = (255, 255, 255)
