"""3 band EQ: low, mid, high, linear phase."""
import numpy as np

NAME = "EQ 3 bands"
KIND = "dsp"
ABOUT = "Low under 250 Hz, high over 4 kHz, mid in between. Linear phase, about 10 ms of delay."
PARAMS = {
    "low": (-12.0, 12.0, 0.0, "dB"),
    "mid": (-12.0, 12.0, 0.0, "dB"),
    "high": (-12.0, 12.0, 0.0, "dB"),
}
TAPS = 1023
_state = {"key": None, "fir": None, "tail": None}


def _design(rate, low, mid, high):
    n = 4096
    f = np.fft.rfftfreq(n, 1 / rate)
    lf = np.log10(np.maximum(f, 1.0))
    lo = 1 / (1 + np.exp((lf - np.log10(250)) * 12))   # 1 under 250 Hz, 0 over it
    hi = 1 / (1 + np.exp(-(lf - np.log10(4000)) * 12))  # 1 over 4 kHz
    db = low * lo + high * hi + mid * (1 - lo - hi).clip(0)
    h = np.fft.irfft(10 ** (db / 20), n)
    h = np.roll(h, TAPS // 2)[:TAPS] * np.hanning(TAPS)
    return h.astype(np.float32)


def init(rate, p):
    _state["key"] = None


def process(block, rate, p):
    key = (rate, p["low"], p["mid"], p["high"])
    if key != _state["key"]:
        _state["key"] = key
        _state["fir"] = None if not any(key[1:]) else _design(*key)
    fir = _state["fir"]
    if fir is None:
        _state["tail"] = None
        return block
    n = len(block)
    size = 1 << int(np.ceil(np.log2(n + TAPS - 1)))
    out = np.fft.irfft(np.fft.rfft(block, size, axis=0) * np.fft.rfft(fir, size)[:, None], size, axis=0)
    tail = _state["tail"]
    if tail is not None and len(tail) == TAPS - 1:
        out[:TAPS - 1] += tail
    _state["tail"] = out[n:n + TAPS - 1].copy()
    return out[:n]
