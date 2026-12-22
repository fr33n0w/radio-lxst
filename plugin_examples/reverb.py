"""Reverb: a smooth hall made of decaying noise, convolved in pieces of one block (no extra delay)."""
import threading

import numpy as np

NAME = "Reverb"
KIND = "dsp"
ABOUT = ("A wide, smooth hall. Size = seconds the tail takes to fade, Mix = how much of it is heard, "
         "Damping = how fast the highs fade, Pre-delay = gap before the tail.")
PARAMS = {
    "mix": (0.0, 100.0, 20.0, "%"),
    "size": (0.5, 10.0, 3.0, "s"),
    "damping": (0.0, 100.0, 50.0, "%"),
    "predelay": (0.0, 200.0, 20.0, "ms"),
    "width": (0.0, 150.0, 100.0, "%"),
}
_s = {"key": None, "H": None, "fdl": None, "pos": 0, "prev": None, "made": None}


def _impulse(rate, size, damping, predelay):
    """Stereo tail, -60 dB at size seconds (highs sooner with damping), energy 1 per channel."""
    n = int(rate * min(size * 1.1, 10.5))
    t = np.arange(n) / rate
    rng = np.random.default_rng(7)
    noise = rng.standard_normal((n, 2))
    spec = np.fft.rfft(noise, axis=0)
    f = np.fft.rfftfreq(n, 1 / rate)[:, None]
    lo = 1 / (1 + (f / 3000.0) ** 2)  # split near 3 kHz
    low = np.fft.irfft(spec * lo, n, axis=0)
    high = np.fft.irfft(spec * (1 - lo), n, axis=0)
    rt_high = size * (1 - 0.8 * damping / 100)
    ir = low * 10 ** (-3 * t / size)[:, None] + high * 10 ** (-3 * t / max(0.1, rt_high))[:, None]
    ir[: int(rate * 0.01)] *= np.linspace(0, 1, int(rate * 0.01))[:, None]  # soft onset
    ir = np.concatenate([np.zeros((int(rate * predelay / 1000), 2)), ir])
    return (ir / np.sqrt((ir ** 2).sum(axis=0))).astype(np.float32)


def _prepare(key, rate, n, size, damping, predelay):
    """The tail as spectra, in a thread of its own: it takes ~0.1 s, more than one audio frame may."""
    ir = _impulse(rate, size, damping, predelay)
    k = -(-len(ir) // n)
    parts = np.zeros((k, 2 * n, 2), np.float32)
    padded = np.zeros((k * n, 2), np.float32)
    padded[: len(ir)] = ir
    parts[:, :n] = padded.reshape(k, n, 2)
    _s["made"] = (key, np.fft.rfft(parts, axis=1))  # (k, n + 1, 2)


def init(rate, p):
    pass  # the tail is made again only when rate, block, size, damping or pre-delay change (process)


def process(block, rate, p):
    mix = p["mix"] / 100
    if mix <= 0:
        _s["key"] = None
        return block
    n = len(block)
    key = (rate, n, p["size"], p["damping"], p["predelay"])
    if key != _s["key"]:
        _s["key"], _s["H"] = key, None
        threading.Thread(target=_prepare, args=(key, rate, n, p["size"], p["damping"], p["predelay"]),
                         daemon=True).start()
    if _s["H"] is None:
        made = _s["made"]
        if not made or made[0] != key:
            return block  # dry until the tail is ready
        _s["H"] = made[1]
        _s["fdl"] = np.zeros_like(made[1])  # past input blocks, as spectra
        _s["pos"] = 0
        _s["prev"] = np.zeros((n, 2), np.float32)
    H, fdl = _s["H"], _s["fdl"]
    k = len(H)
    x = np.asarray(block, np.float32)
    _s["pos"] = (_s["pos"] + 1) % k
    fdl[_s["pos"]] = np.fft.rfft(np.concatenate([_s["prev"], x]), axis=0)
    _s["prev"] = x.copy()
    pos = _s["pos"]  # newest block meets H[0]: two reversed views of the ring, no copy
    acc = np.einsum("kfc,kfc->fc", fdl[pos::-1], H[: pos + 1])
    if pos + 1 < k:
        acc += np.einsum("kfc,kfc->fc", fdl[:pos:-1], H[pos + 1:])
    y = np.fft.irfft(acc, 2 * n, axis=0)[n:]
    w = p["width"] / 100
    mid, side = (y[:, 0] + y[:, 1]) / 2, (y[:, 0] - y[:, 1]) / 2 * w
    wet = np.stack([mid + side, mid - side], axis=1)
    return block + wet * mix
