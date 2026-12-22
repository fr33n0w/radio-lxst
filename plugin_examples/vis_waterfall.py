"""Waterfall: the spectrum scrolling down, like a spectrogram."""
import numpy as np

NAME = "Waterfall"
KIND = "vis"
ABOUT = "Spectrogram: the spectrum scrolls down, low notes on the left, high on the right, louder = brighter."
PARAMS = {"colours": ["inferno", "green", "ice", "rainbow"], "speed": (1.0, 6.0, 2.0, "px")}
STOPS = {
    "inferno": [(0, 0, 4), (60, 12, 100), (150, 40, 100), (230, 90, 40), (250, 180, 30), (252, 255, 164)],
    "green": [(0, 0, 0), (0, 50, 10), (20, 140, 40), (44, 255, 74), (200, 255, 200)],
    "ice": [(0, 0, 8), (10, 30, 90), (40, 110, 200), (139, 227, 255), (255, 255, 255)],
}
_luts = {}


def _lut(name):
    if name not in _luts:
        x = np.linspace(0, 1, 256)
        if name == "rainbow":
            hue = x * 0.8
            rgb = np.stack([np.abs(np.sin(np.pi * (hue + k / 3))) for k in range(3)], axis=1) * 255
            rgb *= np.minimum(1, x * 3)[:, None]
        else:
            s = np.array(STOPS.get(name, STOPS["inferno"]), float)
            pos = np.linspace(0, 1, len(s))
            rgb = np.stack([np.interp(x, pos, s[:, c]) for c in range(3)], axis=1)
        _luts[name] = rgb.astype(np.uint8)
    return _luts[name]


def draw(img, a, p):
    h, w, _ = img.shape
    s = max(1, min(h - 1, int(p["speed"])))
    img[s:] = img[:-s].copy()
    row = np.interp(np.linspace(0, len(a.bands) - 1, w), np.arange(len(a.bands)), a.bands)
    img[:s] = _lut(p["colours"])[(np.clip(row, 0, 1) ** 1.4 * 255).astype(int)]
