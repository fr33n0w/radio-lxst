"""Stars: flying through a star field, faster with the music, a jump on each kick."""
import numpy as np

NAME = "Stars"
KIND = "vis"
ABOUT = "A star field rushing at you: faster when the music is louder, a jump forward on each kick."
PARAMS = {"stars": (100.0, 3000.0, 1200.0, ""), "speed": (0.2, 3.0, 1.0, "x"), "colours": ["white", "warm", "cool", "rainbow"],
          "trails": (0.0, 90.0, 55.0, "%")}
_s = {"n": 0, "x": None, "y": None, "z": None, "hue": None, "boost": 0.0}
RNG = np.random.default_rng()


def _spawn(n, far=True):
    z = np.ones(n) if far else RNG.uniform(0.05, 1.0, n)
    return RNG.uniform(-1, 1, n), RNG.uniform(-1, 1, n), z


def _colours(name, hue, bright):
    if name == "warm":
        c = np.stack([np.full_like(hue, 255), 200 + 40 * hue, 140 + 60 * hue], axis=1)
    elif name == "cool":
        c = np.stack([150 + 60 * hue, 200 + 40 * hue, np.full_like(hue, 255)], axis=1)
    elif name == "rainbow":
        c = np.stack([255 * np.abs(np.sin(np.pi * (hue + k / 3))) for k in range(3)], axis=1)
    else:
        c = np.full((len(hue), 3), 255.0)
    return (c * bright[:, None]).astype(np.uint8)


def draw(img, a, p):
    h, w, _ = img.shape
    n = int(p["stars"])
    if n != _s["n"]:
        _s["n"] = n
        _s["x"], _s["y"], _s["z"] = _spawn(n, far=False)
        _s["hue"] = RNG.random(n)
    if a.beat:
        _s["boost"] = 1.0
    _s["boost"] *= 0.85
    step = (0.004 + a.level * 0.03 + _s["boost"] * 0.04) * p["speed"]
    z = _s["z"] = _s["z"] - step
    gone = z <= 0.02
    if gone.any():
        _s["x"][gone], _s["y"][gone], z[gone] = _spawn(int(gone.sum()))
    img[:] = (img * (p["trails"] / 100)).astype(np.uint8)
    cx, cy, k = w / 2, h / 2, max(w, h) * 0.5
    sx = (cx + _s["x"] / z * k).astype(int)
    sy = (cy + _s["y"] / z * k).astype(int)
    ok = (sx >= 0) & (sx < w - 1) & (sy >= 0) & (sy < h - 1)
    bright = np.clip((1 - z) * 2.2 + 0.15, 0, 1)[ok]
    col = _colours(p["colours"], _s["hue"][ok], bright)
    sx, sy, near = sx[ok], sy[ok], (z[ok] < 0.35)
    img[sy, sx] = col
    img[sy[near] + 1, sx[near]] = col[near]  # near stars a bit bigger
    img[sy[near], sx[near] + 1] = col[near]
    img[sy[near] + 1, sx[near] + 1] = col[near]
