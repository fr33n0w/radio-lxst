"""Oscilloscope with a glowing trail."""
import numpy as np

NAME = "Scope"
KIND = "vis"
ABOUT = "The waveform as an oscilloscope, with a trail that glows on the kicks."
PARAMS = {"trail": (0.0, 95.0, 70.0, "%"), "colour": ["cyan", "green", "amber", "violet"], "thick": (1.0, 4.0, 2.0, "px")}
COLOURS = {"cyan": (139, 227, 255), "green": (44, 255, 74), "amber": (255, 176, 32), "violet": (180, 140, 255)}


def wave_line(img, wave, x0, x1, mid, amp, colour, thick=1):
    """The wave as one joined line: every column filled from this point to the next."""
    h = img.shape[0]
    xs = np.arange(int(x0), int(x1))
    y = mid - np.interp(xs, np.linspace(x0, x1 - 1, len(wave)), wave) * amp
    y = np.clip(y, 0, h - 1)
    y2 = np.append(y[1:], y[-1])
    lo = np.minimum(y, y2).astype(int)
    hi = np.maximum(y, y2).astype(int) + int(thick)
    rows = np.arange(h)[:, None]
    mask = (rows >= lo[None, :]) & (rows < np.minimum(hi, h)[None, :])
    sub = img[:, xs]
    sub[mask] = colour
    img[:, xs] = sub


def draw(img, a, p):
    h, w, _ = img.shape
    img[:] = (img * (p["trail"] / 100)).astype(np.uint8)
    c = np.array(COLOURS.get(p["colour"], COLOURS["cyan"]), float)
    if a.beat:
        c = np.minimum(255, c * 1.3 + 40)
    wave_line(img, a.wave, 0, w, h / 2, h * 0.45, c.astype(np.uint8), p["thick"])
