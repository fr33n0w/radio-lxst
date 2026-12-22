"""Cover pulse: the track's cover beating with the bass, over a soft blurred copy of itself."""
import numpy as np

NAME = "Cover pulse"
KIND = "vis"
ABOUT = ("The track's cover (or the station logo) pulses with the bass and jumps on the kicks, over a blurred copy "
         "of itself. No picture: a spinning record.")
PARAMS = {"pulse": (0.0, 100.0, 50.0, "%"), "background": (0.0, 100.0, 35.0, "%"), "frame": True}
_s = {"src": None, "sq": None, "bg_key": None, "bg": None, "kick": 0.0}


def _resize(src, h, w):
    """Bilinear resize of a (sh, sw, 3) picture."""
    sh, sw = src.shape[:2]
    ys, xs = np.linspace(0, sh - 1, h), np.linspace(0, sw - 1, w)
    y0, x0 = ys.astype(int), xs.astype(int)
    y1, x1 = np.minimum(y0 + 1, sh - 1), np.minimum(x0 + 1, sw - 1)
    fy, fx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    s = src.astype(np.float32)
    top = s[y0][:, x0] * (1 - fx) + s[y0][:, x1] * fx
    bot = s[y1][:, x0] * (1 - fx) + s[y1][:, x1] * fx
    return top * (1 - fy) + bot * fy


def _square(src):
    h, w = src.shape[:2]
    m = min(h, w)
    return src[(h - m) // 2:(h - m) // 2 + m, (w - m) // 2:(w - m) // 2 + m]


def _record(size, t):
    """A black record with grooves and a turning light, when there is no picture."""
    yy, xx = np.mgrid[:size, :size] - (size - 1) / 2
    r = np.hypot(xx, yy) / (size / 2)
    ang = np.arctan2(yy, xx)
    v = 18 + 10 * (np.sin(r * 90) > 0.6) + 40 * np.clip(np.cos(ang - t * 2.0), 0, 1) ** 8 * (r > 0.38)
    out = np.stack([v, v, v], axis=-1)
    out[r < 0.35] = (200, 60, 40)
    out[r < 0.05] = (10, 10, 10)
    out[r > 1] = 0
    return out


def draw(img, a, p):
    h, w, _ = img.shape
    cover = getattr(a, "cover", None)
    if cover is not _s["src"]:
        _s["src"] = cover
        _s["sq"] = _square(np.asarray(cover)) if cover is not None and np.ndim(cover) == 3 else None
        _s["bg_key"] = None
    sq = _s["sq"]
    if a.beat:
        _s["kick"] = 1.0
    _s["kick"] *= 0.8
    if sq is not None and p["background"] > 0:
        if _s["bg_key"] != (h, w):
            tiny = _resize(sq, 12, 12)  # blur: down to a few pixels and back up
            big = _resize(tiny, max(h, w), max(h, w))
            oy, ox = (big.shape[0] - h) // 2, (big.shape[1] - w) // 2
            _s["bg"], _s["bg_key"] = big[oy:oy + h, ox:ox + w], (h, w)
        img[:] = (_s["bg"] * (p["background"] / 100) * (0.8 + 0.4 * a.level)).clip(0, 255).astype(np.uint8)
    else:
        img[:] = (img * 0.5).astype(np.uint8)
    beat = p["pulse"] / 100 * (0.10 * a.bass + 0.08 * _s["kick"])
    size = max(8, int(min(h, w) * (0.72 + beat)))
    if sq is not None:
        top = max(8, int(min(h, w) * 0.92))  # smooth copy made once, then picked from at each size
        if _s.get("base_key") != (top, id(sq)):
            _s["base"], _s["base_key"] = _resize(sq, top, top).clip(0, 255).astype(np.uint8), (top, id(sq))
        idx = np.linspace(0, top - 1, size).astype(int)
        pic = _s["base"][idx][:, idx]
    else:
        pic = _record(size, a.t)
    y0, x0 = (h - size) // 2, (w - size) // 2
    ys, xs = slice(max(0, y0), min(h, y0 + size)), slice(max(0, x0), min(w, x0 + size))
    img[ys, xs] = pic[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0].clip(0, 255).astype(np.uint8)
    if p["frame"] and sq is not None:
        glow = np.minimum(255, sq.reshape(-1, 3).mean(axis=0) * 1.6 + 60 * a.level).astype(np.uint8)
        t = max(1, size // 60)
        for s0, s1 in ((max(0, y0 - t), max(0, y0)), (min(h, y0 + size), min(h, y0 + size + t))):
            img[s0:s1, xs] = glow
        for s0, s1 in ((max(0, x0 - t), max(0, x0)), (min(w, x0 + size), min(w, x0 + size + t))):
            img[ys, s0:s1] = glow
