"""Vinyl: record noise (crackle, hiss, rumble) in the silences, or always under the music."""
import numpy as np

NAME = "Vinyl noise"
KIND = "dsp"
ABOUT = ("Record noise between tracks: crackle, hiss, rumble and a pop at every turn (33 rpm). "
         "Threshold = level under which it is silence, Wait = how long before the noise comes in.")
PARAMS = {
    "mode": ["Silences only", "Always"],
    "crackle": (0.0, 100.0, 40.0, "%"),
    "hiss": (0.0, 100.0, 30.0, "%"),
    "rumble": (0.0, 100.0, 20.0, "%"),
    "scratch": (0.0, 100.0, 0.0, "%"),
    "threshold": (-70.0, -20.0, -45.0, "dB"),
    "wait": (0.0, 3000.0, 300.0, "ms"),
    "fade": (50.0, 3000.0, 800.0, "ms"),
}
LOOP_S = 8.0           # hiss and rumble are loops: circular filtering, no seam
TURN_S = 60 / (100 / 3)  # one turn at 33 1/3 rpm
_s = {"rate": None}


def _shaped(rate, n, gain_of_f, seed):
    """Stereo noise of n samples shaped in frequency, periodic in n, RMS 1 per channel."""
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal((n, 2)), axis=0)
    f = np.fft.rfftfreq(n, 1 / rate)[:, None]
    x = np.fft.irfft(spec * gain_of_f(f), n, axis=0)
    return (x / np.sqrt(np.mean(x * x, axis=0))).astype(np.float32)


def _clicks(rate, seed):
    """A few short click shapes: a burst that dies in a fraction of a millisecond, no DC."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(24):
        n = int(rate * rng.uniform(0.0004, 0.003))
        t = np.arange(n)
        c = rng.standard_normal(n) * np.exp(-t / (n / 4))
        c -= c.mean()
        out.append((c / np.abs(c).max()).astype(np.float32))
    return out


def init(rate, p):
    if _s["rate"] == rate:
        return
    n = int(rate * LOOP_S)
    f0 = 1.0 / LOOP_S
    _s["hiss"] = _shaped(rate, n, lambda f: np.where(f > 0, 1 / np.sqrt(np.maximum(f, f0)), 0)  # pink
                         * (f / 200) ** 2 / (1 + (f / 200) ** 2)  # no lows
                         / (1 + (f / 9000) ** 4), 11)             # soft top
    rum = _shaped(rate, n, lambda f: np.exp(-((f - 18) / 10) ** 2) + 0.4 * np.exp(-((f - 50) / 6) ** 2), 12)
    _s["rumble"] = rum * np.float32(0.8) + rum[:, ::-1] * np.float32(0.2)  # mostly mono
    _s["shapes"] = _clicks(rate, 13)
    _s["rng"] = np.random.default_rng()
    _s["pos"] = 0
    _s["tail"] = np.zeros((int(rate * 0.004), 2), np.float32)
    _s["gain"] = 0.0
    _s["quiet"] = 0.0
    _s["turn"] = 0.0
    _s["rate"] = rate


def _loop(buf, pos, n):
    idx = (pos + np.arange(n)) % len(buf)
    return buf[idx]


def _crackle(n, rate, amount, scratch):
    """Random clicks for this block, long ones spill into the next block."""
    rng = _s["rng"]
    out = np.zeros((n + len(_s["tail"]), 2), np.float32)
    out[: len(_s["tail"])] += _s["tail"]
    hits = []
    if amount > 0:
        k = rng.poisson(n / rate * (4 + 60 * amount))
        for _ in range(k):
            a = 0.25 * amount * min(1.0, rng.pareto(3.0) * 0.3 + 0.05)  # mostly soft, now and then a pop
            hits.append((int(rng.integers(n)), a))
    t_end = _s["turn"] + n / rate  # time into this turn
    if t_end >= TURN_S:
        if scratch > 0:
            hits.append((min(n - 1, int((TURN_S - _s["turn"]) * rate)), 0.35 * scratch))
        t_end -= TURN_S
    _s["turn"] = t_end
    shapes = _s["shapes"]
    for at, a in hits:
        c = shapes[int(rng.integers(len(shapes)))]
        pan = rng.uniform(0.3, 1.0)
        left = rng.random() < 0.5
        out[at: at + len(c), 0] += c * a * (pan if left else 1.0)
        out[at: at + len(c), 1] += c * a * (1.0 if left else pan)
    _s["tail"] = out[n:].copy()
    return out[:n]


def process(block, rate, p):
    if _s["rate"] != rate:
        init(rate, p)
    n = len(block)
    crackle, hiss, rumble, scratch = (p[k] / 100 for k in ("crackle", "hiss", "rumble", "scratch"))

    # silence: the block under the threshold for longer than wait
    rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float32))))
    if p["mode"] == "Always":
        target = 1.0
    else:
        quiet = rms < 10 ** (p["threshold"] / 20)
        _s["quiet"] = _s["quiet"] + n / rate * 1000 if quiet else 0.0
        target = 1.0 if quiet and _s["quiet"] >= p["wait"] else 0.0
    g0 = _s["gain"]
    fade = p["fade"] if target > g0 else p["fade"] / 4  # the music back: the noise leaves sooner
    step = n / rate * 1000 / fade
    g1 = min(target, g0 + step) if target > g0 else max(target, g0 - step)
    _s["gain"] = g1

    noise = _crackle(n, rate, crackle, scratch)  # always run: clicks spill over blocks
    if g0 == 0 and g1 == 0:
        _s["pos"] = (_s["pos"] + n) % len(_s["hiss"])
        return block
    pos = _s["pos"]
    if hiss > 0:
        noise = noise + _loop(_s["hiss"], pos, n) * np.float32(0.02 * hiss ** 1.5)  # -34 dB RMS at full
    if rumble > 0:
        noise = noise + _loop(_s["rumble"], pos, n) * np.float32(0.02 * rumble ** 1.5)
    _s["pos"] = (pos + n) % len(_s["hiss"])
    env = np.linspace(g0, g1, n, endpoint=False, dtype=np.float32)[:, None]
    return block + noise * env
