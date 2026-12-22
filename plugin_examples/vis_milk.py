"""Milk: each picture is the last one zoomed, turned and faded, with the waveform drawn on top (Milkdrop style)."""
import numpy as np

NAME = "Milk"
KIND = "vis"
ABOUT = "A tunnel of trails: the last picture zoomed and turned a little, the waveform on top in shifting colours."
PARAMS = {"zoom": (0.0, 6.0, 2.5, "%"), "turn": (-3.0, 3.0, 0.6, "deg"), "fade": (80.0, 99.0, 94.0, "%")}
_m = {"key": None}


def _map(h, w, zoom, turn):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2
    s = 1 / (1 + zoom / 100)
    c, si = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    dx, dy = (xx - cx) * s, (yy - cy) * s
    sx = np.clip(cx + dx * c - dy * si, 0, w - 1).astype(np.int32)
    sy = np.clip(cy + dx * si + dy * c, 0, h - 1).astype(np.int32)
    return sy, sx


def draw(img, a, p):
    h, w, _ = img.shape
    zoom = p["zoom"] * (1.8 if a.beat else 1.0)
    key = (h, w, round(zoom, 2), p["turn"])
    if _m["key"] != key:
        _m["key"] = key
        _m["sy"], _m["sx"] = _map(h, w, zoom, p["turn"])
    prev = img[_m["sy"], _m["sx"]].astype(np.float32) * (p["fade"] / 100)
    t = a.t
    col = np.array([128 + 127 * np.sin(t * 0.7), 128 + 127 * np.sin(t * 0.9 + 2), 128 + 127 * np.sin(t * 1.1 + 4)])
    xs = np.arange(int(w * 0.1), int(w * 0.9))
    wave = np.convolve(a.wave, np.ones(6) / 6, mode="same")  # smoother line, the trails make it rich anyway
    y = np.clip(h / 2 + np.interp(xs, np.linspace(xs[0], xs[-1], len(wave)), wave) * h * 0.35, 0, h - 1)
    y2 = np.append(y[1:], y[-1])
    lo, hi = np.minimum(y, y2).astype(int), np.maximum(y, y2).astype(int) + 2
    mask = (np.arange(h)[:, None] >= lo[None, :]) & (np.arange(h)[:, None] < np.minimum(hi, h)[None, :])
    sub = prev[:, xs]
    sub[mask] = col
    prev[:, xs] = sub
    if a.beat:
        r = int(min(h, w) * (0.05 + a.bass * 0.1))
        prev[h // 2 - r:h // 2 + r, w // 2 - r:w // 2 + r] += col * 0.25
    img[:] = np.clip(prev, 0, 255).astype(np.uint8)
