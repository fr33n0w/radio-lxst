"""Spectrum bars with falling peaks."""
import numpy as np

NAME = "Bars"
KIND = "vis"
ABOUT = "Spectrum bars with falling peaks, in the colours of a classic LCD or a rainbow."
PARAMS = {"colours": ["green", "rainbow", "fire"], "bars": (8.0, 64.0, 32.0, ""), "peaks": True}
_peaks = {"v": None, "hold": None}


def _colour(name, i, n, y):
    if name == "rainbow":
        h = i / n
        return np.array([255 * abs(np.sin(np.pi * (h + k / 3))) for k in range(3)])
    if name == "fire":
        return np.array([255, 60 + 195 * y, 30 * y])
    return np.array([44 + 120 * y, 255, 74])


def draw(img, a, p):
    h, w, _ = img.shape
    img[:] = (img * 0.35).astype(np.uint8)  # short trail
    n = int(p["bars"])
    vals = np.interp(np.linspace(0, len(a.bands) - 1, n), np.arange(len(a.bands)), a.bands)
    pk = _peaks["v"]
    if pk is None or len(pk) != n:
        pk = _peaks["v"] = np.zeros(n)
    pk[:] = np.maximum(vals, pk - 0.012)
    bw = w / n
    gap = max(1, int(bw * 0.2))
    for i, v in enumerate(vals):
        x0, x1 = int(i * bw), int((i + 1) * bw) - gap
        top = int(h - 2 - v * (h - 6))
        for y in range(top, h - 2, 3):  # LCD segments
            img[y:y + 2, x0:x1] = _colour(p["colours"], i, n, 1 - y / h)
        if p["peaks"]:
            py = int(h - 3 - pk[i] * (h - 6))
            img[py:py + 2, x0:x1] = (255, 255, 255)
