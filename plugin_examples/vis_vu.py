"""VU meters: two analog meters with needles, left and right."""
import numpy as np

NAME = "VU meters"
KIND = "vis"
ABOUT = "Two analog VU meters, left and right, with needles that swing like real ones (0 VU = -18 dBFS)."
PARAMS = {"face": ["classic", "night", "blue"], "speed": (0.2, 2.0, 1.0, "x"), "peak": True}
FACES = {  # panel, scale, red zone, needle, glow
    "classic": ((238, 224, 178), (40, 34, 26), (200, 30, 20), (20, 16, 12), None),
    "night": ((18, 20, 18), (120, 230, 120), (255, 70, 50), (240, 240, 240), (44, 255, 74)),
    "blue": ((14, 30, 60), (170, 210, 255), (255, 90, 70), (255, 255, 255), (139, 227, 255)),
}
MARKS = (-20, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3)
SPAN = np.radians(48)
GLYPHS = {"V": "101 101 101 101 010", "U": "101 101 101 101 111", "L": "100 100 100 100 111",
          "R": "110 101 110 101 101"}
_s = {"key": None, "bg": None, "val": [-20.0, -20.0], "peak": [0.0, 0.0]}


def _frac(db):
    lo, hi = 10 ** (-20 / 20), 10 ** (3 / 20)
    return (10 ** (np.clip(db, -22, 4) / 20) - lo) / (hi - lo)


def _geometry(w, h):
    mw = w // 2
    r = min(mw * 0.6, h * 0.84)
    return mw, r, h * 0.95


def _text(img, x, y, word, size, colour):
    for i, ch in enumerate(word):
        rows = GLYPHS[ch].split()
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit == "1":
                    x0, y0 = int(x + (i * 4 + rx) * size), int(y + ry * size)
                    img[y0:y0 + size, x0:x0 + size] = colour


def _background(w, h, face):
    panel, scale, red, _, glow = FACES[face]
    bg = np.zeros((h, w, 3), np.uint8)
    mw, r, py = _geometry(w, h)
    for m in range(2):
        x0 = m * mw
        bg[:, x0 + 2:x0 + mw - 2] = panel
        cx = x0 + mw / 2
        for rr in np.arange(r * 0.96, r * 1.0, 0.5):  # the scale arc, red from 0 VU
            ang = np.linspace(-SPAN, SPAN, int(rr * 3) + 8)
            zero = -SPAN + 2 * SPAN * _frac(0)
            xs = (cx + rr * np.sin(ang)).astype(int)
            ys = (py - rr * np.cos(ang)).astype(int)
            ok = (ys >= 0) & (ys < h) & (xs >= 0) & (xs < w)
            bg[ys[ok], xs[ok]] = np.where((ang[ok] >= zero)[:, None], red, scale)
        for db in MARKS:
            ang = -SPAN + 2 * SPAN * _frac(db)
            long = db in (-20, -10, -5, 0, 3)
            for rr in np.arange(r * (0.86 if long else 0.91), r * 0.96, 0.5):
                for d in (-0.4, 0, 0.4):
                    x, y = int(cx + rr * np.sin(ang) + d), int(py - rr * np.cos(ang))
                    if 0 <= y < h and 0 <= x < w:
                        bg[y, x] = red if db > 0 else scale
        size = max(1, int(r / 22))
        _text(bg, cx - size * 3.5, py - r * 0.45, "VU", size, scale)
        _text(bg, x0 + 6, 4, "LR"[m], size, glow or scale)
        pv = max(2, int(r / 14))  # pivot
        yy, xx = np.ogrid[:h, :w]
        bg[(xx - cx) ** 2 + (yy - py) ** 2 <= pv * pv] = scale
    return bg


def draw(img, a, p):
    h, w, _ = img.shape
    key = (h, w, p["face"])
    if key != _s["key"]:
        _s["key"], _s["bg"] = key, _background(w, h, p["face"])
    img[:] = _s["bg"]
    _, _, _, needle, glow = FACES[p["face"]]
    mw, r, py = _geometry(w, h)
    blk = a.block if len(a.block) else np.zeros((1, 2), np.float32)
    for m in range(2):
        x = blk[:, m] if blk.ndim == 2 and blk.shape[1] > m else blk.ravel()
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        target = 20 * np.log10(rms + 1e-6) + 18
        k = min(1.0, 0.22 * p["speed"])
        _s["val"][m] += (target - _s["val"][m]) * k
        pk = float(np.abs(x).max()) if len(x) else 0.0
        _s["peak"][m] = 1.0 if pk > 0.7 else _s["peak"][m] * 0.9
        cx = m * mw + mw / 2
        ang = -SPAN + 2 * SPAN * float(np.clip(_frac(_s["val"][m]), -0.03, 1.04))  # stops at the pegs
        n = int(r * 2)
        t = np.linspace(0.12, 1.0, n)
        th = max(2, int(r / 45))
        for d in range(th):
            xs = (cx + d + t * r * np.sin(ang)).astype(int)
            ys = (py - t * r * np.cos(ang)).astype(int)
            ok = (ys >= 0) & (ys < h) & (xs >= 0) & (xs < w)
            img[ys[ok], xs[ok]] = needle
        if p["peak"] and _s["peak"][m] > 0.3:
            sz = max(2, int(r / 16))
            px, py0 = int(m * mw + mw - 6 - sz), 4
            img[py0:py0 + sz, px:px + sz] = (255, 40, 30)
        if glow is not None and a.level > 0.05:  # night faces glow with the music
            img[h - 2:h, m * mw + 2:m * mw + mw - 2] = np.array(glow) * min(1.0, a.level * 1.5)
