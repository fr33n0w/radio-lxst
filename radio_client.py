#!/usr/bin/env python3
# radio-lxst client: tunes in to a radio-lxst station (or any LXST phone) and plays it with a deep buffer.

import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import sys
import json
import math
import time
import types
import argparse
import threading
from collections import deque

import numpy as np
import RNS
import bpm as bpmdet
from RNS.vendor import umsgpack as mp

try:
    import pycodec2  # noqa: F401
except Exception:
    sys.modules["pycodec2"] = types.ModuleType("pycodec2")

from LXST.Codecs import Opus

__version__ = "1.1"


def official_version(v):
    """radio-lxst versions are plain numbers (0.9, 1.0); empty = older station or a phone app. Anything else
    (0.9.0-rs) is an unofficial build."""
    v = str(v or "")
    return not v or all(p.isdigit() for p in v.split("."))

# Windows and macOS: RNS makes announce stamps on one core inside this process and the GUI freezes for minutes
STAMP_IN_CHILD = sys.platform in ("win32", "darwin")
_stamp_locks = {}
_stamp_locks_lock = threading.Lock()


def stamp_in_child(dest_hash, material, value):
    """Announce stamp made by a child process at low priority and stored where RNS loads it; once per address."""
    from RNS.Stamps import load_destination_stamp, store_destination_stamp
    with _stamp_locks_lock:
        lock = _stamp_locks.setdefault(dest_hash, threading.Lock())
    with lock:
        if load_destination_stamp(dest_hash, material, value) is not None:
            return
        out = _stamp_race(material, value)
        store_destination_stamp(dest_hash, bytes.fromhex(out[-2]), float(out[-1]))


def _stamp_race(material, value):
    """Windows and macOS: RNS hashes on one core, so half the cores run a child each (random search, the first
    stamp found wins, the others stop). Linux: one child, RNS itself uses all cores there."""
    import subprocess
    import launch
    n = max(1, (os.cpu_count() or 2) // 2) if sys.platform in ("win32", "darwin") else 1
    flags = 0x00004008 if sys.platform == "win32" else 0  # below normal priority, no console
    nice = (lambda: os.nice(10)) if sys.platform != "win32" else None
    kids = [subprocess.Popen(launch.cmd("stamp", material.hex(), str(value)), stdout=subprocess.PIPE,
                             stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
                             creationflags=flags, preexec_fn=nice) for _ in range(n)]
    found, done = [], threading.Event()

    def read(p):
        out = p.stdout.read().split()
        p.wait()
        if len(out) >= 2 and p.returncode == 0:
            found.append(out)
            done.set()
        elif all(k.poll() is not None for k in kids):
            done.set()
    for p in kids:
        threading.Thread(target=read, args=(p,), daemon=True).start()
    try:
        done.wait(6 * 3600)
    finally:
        for p in kids:
            if p.poll() is None:
                p.kill()
    if not found:
        raise RuntimeError("no stamp from the stamp workers")
    return found[0]


def _stamps_to_child():
    # RNS announces each new address by itself (path response) and would make its stamp here
    orig = getattr(RNS.Destination, "_await_stamp", None)
    if not STAMP_IN_CHILD or orig is None or getattr(orig, "_in_child", False):
        return

    def _await_stamp(d):
        if d.stamp is None:
            try:
                stamp_in_child(d.hash, d.stamp_material(), d.target_value)
            except Exception as e:
                RNS.log(f"Stamp child failed, made here: {e}", RNS.LOG_WARNING)
        return orig(d)
    _await_stamp._in_child = True
    RNS.Destination._await_stamp = _await_stamp


_stamps_to_child()


def _gentle_link_stamps():
    """Link stamps are made in this process, one per status request: without pauses the audio thread waits for the
    GIL and the sound card runs dry. Same search as RNS, 1 ms of rest every ~2; without rests when the player is
    stopped (a new call must not wait)."""
    from RNS import Stamps
    orig = getattr(Stamps, "job_simple", None)
    if orig is None or not hasattr(Stamps, "_loop_key") or getattr(orig, "_gentle", False):
        return
    # Windows before Python 3.11 sleeps 15 ms at least: longer turns there
    turn = 0.015 if sys.platform == "win32" and sys.version_info < (3, 11) else 0.002

    def job_simple(stamp_cost, workblock, message_id, size, mode=Stamps.MODE_STAMP):
        if mode != Stamps.MODE_KEYSTAMP:
            return orig(stamp_cost, workblock, message_id, size, mode)
        target = Stamps.target_from_fp(stamp_cost)
        jobs, total, pair, found = Stamps.active_jobs, 0, None, False
        jobs[message_id] = False
        each, start = 20, time.monotonic()
        try:
            while not found and not jobs[message_id]:
                t = time.perf_counter()
                pair, n, found = Stamps._loop_key(workblock, target, lambda: jobs[message_id], each)
                total += n
                # as many keys as fit a turn: a phone makes far fewer than a PC
                each = max(4, min(400, int(each * turn / max(1e-5, time.perf_counter() - t))))
                if len(_players) == 1 or any(p.running for p in _players[1:]):
                    time.sleep(0.001)
            return (None if jobs[message_id] else pair), total
        finally:
            took = time.monotonic() - start
            if LOG_STALLS[0] and took > 1:
                RNS.log(f"Link stamp took {took:.1f} s" + ("" if found else ", not found"), RNS.LOG_NOTICE)
            jobs.pop(message_id, None)
    job_simple._gentle = True
    Stamps.job_simple = job_simple


_gentle_link_stamps()

STATION_ASPECT = "radiolxst.station"
FIELD_SIGNALLING = 0x00
FIELD_FRAMES = 0x01
FIELD_META = "radiolxst"  # station info inside the call, ignored by plain LXST phones
FIELD_LISTENER = "radiolxst_listener"  # our name, sent to the station inside the call
FIELD_SEQ = "q"  # packet counter 0-255 (stations 0.9+): a gap = lost packets
CONCEAL_MAX_MS = 2000  # longer gaps are not filled: the buffer covers them, or it is an outage
STATUS_BUSY, STATUS_REJECTED, STATUS_AVAILABLE, STATUS_RINGING = 0x00, 0x01, 0x03, 0x04
STATUS_CONNECTING, STATUS_ESTABLISHED = 0x05, 0x06
PREFERRED_MODE, PREFERRED_PROFILE = 0xF0, 0xFF
STEADY_MS = 120
LORA_MS = 360  # LORA: 3 Opus frames of 120 ms (8 kHz mono, ~6 kbit/s) in one packet, few packets for a slow radio
MODE_HALF_DUPLEX = 0x02
SAMPLE_RATE = 48000
CHANNELS = 2

# STEADY: SHQ in 120 ms packets, asked to the station (it can send High to the others)
# LORA: experimental, ULBW asked as LoRa packets (an older station sends plain ULBW)
PROFILES = {"SHQ": 0x60, "STEADY": 0x60, "HQ": 0x50, "MQ": 0x40, "LBW": 0x30, "VLBW": 0x20, "ULBW": 0x10,
            "LORA": 0x10}
QUALITY_TAGS = {"HQ": "HQST", "MQ": "BLST"}  # the same Opus as the LXST stream modes of that name (Sideband)


def quality_label(key):
    return f"{key} ({QUALITY_TAGS[key]})" if key in QUALITY_TAGS else key


def quality_key(label):
    return str(label).split(" (")[0]

CARD_BUFFER_S = 0.5             # sound card buffer: covers the 150-200 ms the audio thread waits for the GIL during a stamp
MAC_MAX_BLOCK = 512             # macOS CoreAudio refuses larger blocks


def card_block(samples):
    return min(samples, MAC_MAX_BLOCK) if sys.platform == "darwin" else samples

CARD_KEEP_S = 30                # card left open (silent) this long after Stop
CARD_DRY_S = 0.015              # card silent longer than this = a gap heard (counted as CARD)
STALL_LOG_S = 0.08              # client process frozen longer than this: logged with the time
DRIFT_RATE = 0.002              # frames played this much shorter/longer to follow the card clock (inaudible)
DRIFT_MARGIN_S = 0.5            # starts when the buffer is this far from the chosen size
DRIFT_STOP_S = 0.1              # stops when back this close
PATH_WAIT = 20                  # seconds for a path answer
ANSWER_WAIT = 30                # seconds for the station to answer
DIAL_TRIES = 2                  # second try drops the path first: the first one can be stale
RETRY_WAITS = (15, 30, 60, 120)  # pauses before redialing after a drop while playing
HANGUP_WAITS = (15, 30, 60)     # same after the station hung up, if reconnect is on
NO_AUDIO_S = 20                 # playing but no audio this long = lost (RNS notices a dead link much later)
STEADY_S = 60                   # this much good listening resets the retry count
STATUS_EVERY = 1200             # seconds between status requests to one station
STATUS_BACKOFF_MAX = 3          # no reply: the wait doubles up to this many times STATUS_EVERY (path requests flood)
STATUS_MIN_GAP = 15             # Refresh button: not more often than this per station
STATUS_WINDOW = 6 * 3600        # stations silent longer (no announce or answer): asked once, off ("no reply") if no answer
STATUS_PARALLEL = 1             # status requests at once: parallel path/link stamps paused the audio 80-150 ms
STATUS_TIMEOUT = 25             # path + link + answer
NO_ANSWER = "no answer"


def drop_path(dh):
    """Forget a path here and in the shared rnsd (like rnpath -d), so the next request gets a fresh one."""
    try:
        RNS.Reticulum.get_instance().drop_path(dh)
    except Exception:
        pass
    try:
        if RNS.Transport.expire_path(dh):
            t = time.time()
            while RNS.Transport.has_path(dh) and time.time() - t < 2:
                time.sleep(0.1)  # gone at the next table clean-up (250 ms)
    except Exception:
        pass



def station_room(meta):
    """(hub hash, room) of the station's RRC room from its status, None when it has none."""
    import re
    h, r = str(meta.get("rh") or ""), str(meta.get("rr") or "")
    if re.fullmatch(r"[0-9a-f]{32}", h) and re.fullmatch(r"[^\s#]\S{0,31}", r):
        return h, r
    return None


def plain(s, n=200):
    """Text from afar for one line: no control or direction characters (fake log lines, reversed text), at most n."""
    import unicodedata
    s = "".join(" " if c in "\r\n\t" else c for c in str(s if s is not None else "")[:n * 4]
                if c in "\r\n\t‍" or unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    return s.strip()[:n]


META_TEXT = {"np": 200, "t": 200, "n": 48, "sn": 48, "v": 16, "tk": 16, "lg": 16, "cv": 16, "rh": 32, "rr": 32,
             "x": 16, "ly": 16, "al": 64, "yr": 8, "gn": 32}


def info_text(m):
    """'Album (Year) - Genre' from a meta's al / yr / gn, the parts present; '' for none."""
    al, yr, gn = (m.get(k) if isinstance(m.get(k), str) else "" for k in ("al", "yr", "gn"))
    s = f"{al} ({yr})" if al and yr else al or yr
    return f"{s} - {gn}" if s and gn else s or gn


def clean_meta(meta):
    """A station's meta as this player uses it: known keys only, numbers as numbers, texts cut and cleaned."""
    out = {}
    for k, v in meta.items():
        if not isinstance(k, str) or len(k) > 4:
            continue
        if isinstance(v, bool) or v is None:
            out[k] = v
        elif isinstance(v, int):
            out[k] = max(-10 ** 12, min(10 ** 12, v))
        elif isinstance(v, float):
            if math.isfinite(v):
                out[k] = v
        elif isinstance(v, str):
            out[k] = plain(v, META_TEXT.get(k, 64))
        elif isinstance(v, list) and len(v) <= 4 and all(isinstance(x, int) and not isinstance(x, bool) for x in v):
            out[k] = [max(0, min(10 ** 9, x)) for x in v]  # likes / dislikes
    return out


def clean_comment(x):
    """One comment record from afar, or None: fields of the right type, texts as the station keeps them."""
    if not isinstance(x, dict) or not isinstance(x.get("i"), int) or isinstance(x.get("i"), bool):
        return None
    r = {"i": x["i"]}
    for k in ("ts", "at"):
        v = x.get(k)
        r[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else 0.0
    r["w"], r["tn"] = plain(x.get("w") or "", 32), plain(x.get("tn") or "", 112)
    tx = str(x.get("tx") or "")[:2000].replace("\r\n", "\n").replace("\r", "\n")
    lines = [plain(l, 300) for l in tx.split("\n")][:8]
    r["tx"] = "\n".join(lines).strip()[:300]
    if x.get("x"):
        r["x"] = 1
    return r


def _num(v):
    """A count or rate from afar: a finite number, else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 10 ** 9:
        return None
    return v


def _reply(r):
    """A station's reply: its error text is shown to the user, so cleaned; the rest is checked where it is used."""
    if "err" in r:
        r = dict(r, err=plain(r["err"], 120))
    return r


def fix_text(s):
    """Titles that older stations read with the wrong charset: UTF-8 seen as Latin-1 ("CafÃ©") or Russian
    Windows-1251 seen as Latin-1 ("Ïîëåò"). Anything else comes back as it is."""
    if not isinstance(s, str) or not any("À" <= ch <= "ÿ" for ch in s):
        return s
    try:
        b = s.encode("cp1252")
    except UnicodeEncodeError:
        try:
            b = s.encode("latin-1")
        except UnicodeEncodeError:
            return s
    try:
        u = b.decode("utf-8")
        if u != s:
            return u
    except UnicodeDecodeError:
        pass
    letters = [ch for ch in s if ch.isalpha()]
    high = sum(1 for ch in letters if "À" <= ch <= "ÿ")
    if high >= 3 and high > len(letters) * 0.5:
        return b.decode("cp1251", "replace")
    return s


def no_onair(np_):
    """Track text without the "ON AIR: " of stations before 0.8 (and the charset fixed)."""
    return fix_text(np_[8:] if np_.startswith("ON AIR: ") else np_)

class _Sink:
    channels = CHANNELS
    samplerate = SAMPLE_RATE


_com_patched = False


def _com_patch(soundcard):
    """LXST sets COM up on a thread after a WMI query (platform.win32_ver, COM itself on Python 3.12) and shuts it
    down at every player close: both crashed the process now and then. The version comes without COM, COM stays up."""
    global _com_patched
    if _com_patched:
        return
    _com_patched = True
    import types
    ver = (str(sys.getwindowsversion().major), "", "", "")
    soundcard.platform = types.SimpleNamespace(win32_ver=lambda: ver)
    soundcard._com.release_com = lambda: None
    soundcard._Player.play = _safe_play
    soundcard._PropVariant = _PropVariant


class _PropVariant:
    """LXST allocates 16 bytes but a PROPVARIANT is 24 on 64-bit: each device name read wrote past it into the heap."""

    def __init__(self):
        from LXST.Platforms.windows import soundcard
        soundcard._com.init_com()
        self._sc = soundcard
        self._buf = soundcard._ffi.new("char[]", 32)  # zeroed, freed with the object
        self.ptr = soundcard._ffi.cast("PROPVARIANT *", self._buf)

    def __del__(self):
        self._sc._ole32.PropVariantClear(self.ptr)


def _safe_play(self, data):
    """LXST's play() releases all the free card space even when the data is shorter: the rest is played as
    garbage (a click per frame not a multiple of the card period, a long gap after any pause). Write only our data."""
    import numpy
    data = numpy.ascontiguousarray(data, dtype="float32")
    if data.ndim == 1:
        data = data[:, None]
    nch = len(set(self.channelmap))
    if data.shape[1] == 1 and nch != 1:
        data = numpy.tile(data, [1, nch])
    data = data[:, sorted(range(len(self.channelmap)), key=lambda k: self.channelmap[k])]
    if data.shape[1] != nch:
        raise TypeError(f"second dimension of data must be equal to the number of channels, not {data.shape[1]}")
    from LXST.Platforms.windows.soundcard import _ffi
    room = min(2400, max(1, self.buffersize // 2))
    while len(data):
        # wait for room for 50 ms (or the rest): every card call gives up the GIL, few calls = few waits for it
        free = self._render_available_frames()
        if free < min(len(data), room):
            time.sleep(0.005)
            continue
        towrite = min(free, len(data))
        raw = numpy.ascontiguousarray(data[:towrite]).tobytes()
        buffer = self._render_buffer(towrite)
        _ffi.memmove(buffer[0], raw, len(raw))
        self._render_release(towrite)
        data = data[towrite:]


def _com_init():
    # LXST's Windows backend only sets up COM in the thread that imports it first
    if sys.platform == "win32":
        from LXST.Platforms.windows import soundcard
        _com_patch(soundcard)
        soundcard._com.init_com()


class _AudioLock:
    """LXST's Windows soundcard crashes if two threads enumerate or open devices at once, also station and client
    opening the same card from two processes: a thread lock plus a Windows mutex shared by our processes."""

    def __init__(self):
        self._lock = threading.RLock()
        self._owned = []  # per nested enter, only touched with _lock held
        self._mutex = None
        if sys.platform == "win32":
            try:
                import ctypes
                self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                self._k32.CreateMutexW.restype = ctypes.c_void_p
                self._k32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
                self._k32.ReleaseMutex.argtypes = (ctypes.c_void_p,)
                self._mutex = self._k32.CreateMutexW(None, False, "Local\\radio-lxst-audio")
            except Exception:
                self._mutex = None

    def __enter__(self):
        self._lock.acquire()
        owned = False
        if self._mutex:
            # 0 = ours, 0x80 = left by a process that died with it: ours too; on timeout go on unlocked
            owned = self._k32.WaitForSingleObject(self._mutex, 5000) in (0, 0x80)
        self._owned.append(owned)
        return self

    def __exit__(self, *exc):
        if self._owned.pop():
            self._k32.ReleaseMutex(self._mutex)
        self._lock.release()


AUDIO_LOCK = _AudioLock()


class locked_audio:
    """Create, enter and exit an LXST player/recorder under AUDIO_LOCK; play/record stay unlocked."""

    def __init__(self, make):
        self.make = make

    def __enter__(self):
        with AUDIO_LOCK:
            _com_init()
            self.cm = self.make()
            return self.cm.__enter__()

    def __exit__(self, *exc):
        with AUDIO_LOCK:
            return self.cm.__exit__(*exc)


_com_jobs = None


def com_call(fn, timeout=5):
    """Run fn on one long-lived audio thread: keeps COM alive on Windows, the GUI thread never touches it."""
    global _com_jobs
    if _com_jobs is None:
        import queue
        _com_jobs = queue.Queue()

        def worker():
            _com_init()
            while True:
                f, box, done = _com_jobs.get()
                try:
                    with AUDIO_LOCK:
                        box.append(f())
                except Exception as e:
                    RNS.log(f"Audio device error: {e}", RNS.LOG_WARNING)
                done.set()

        threading.Thread(target=worker, daemon=True).start()
    box, done = [], threading.Event()
    _com_jobs.put((fn, box, done))
    done.wait(timeout)
    return box[0] if box else None


def list_devices():
    """Output device names."""
    def job():
        from LXST.Sinks import Backend
        return [s.name for s in Backend().all_speakers()]
    return com_call(job) or []


def fit_channels(f, ch):
    """Stereo frame -> device channel count (mono sink = average, surround = L/R on the front pair)."""
    ch = ch if isinstance(ch, int) else len(ch)
    if ch == f.shape[1]:
        return f
    if ch == 1:
        return f.mean(axis=1, keepdims=True)
    out = np.zeros((f.shape[0], ch), dtype=f.dtype)
    n = min(ch, f.shape[1])
    out[:, :n] = f[:, :n]
    return out


_players = [None]  # [watch started] + Players, for the stall watch
LOG_STALLS = [False]  # "Client paused" lines in the Log (the CARD count runs anyway)


def stall_watch():
    """Logs when the whole process froze (GIL held, PC busy), with the time to match a click heard. Longer than
    the card buffer while playing = the card ran dry: counted as CARD (the card's own padding is not exact enough)."""
    if _players[0]:
        return
    _players[0] = True

    def run():
        while True:
            t = time.perf_counter()
            time.sleep(0.01)
            late = time.perf_counter() - t - 0.01
            if late > STALL_LOG_S:
                heard = [p for p in _players[1:] if p.state == "playing" and late - p.card_s > CARD_DRY_S]
                dry = late - min((p.card_s for p in heard), default=CARD_BUFFER_S)
                for p in heard:
                    p.card_gaps += 1
                if LOG_STALLS[0]:
                    RNS.log(f"Client paused {late * 1000:.0f} ms" + (f", sound card silent ~{dry * 1000:.0f} ms"
                                                                     if heard else ""), RNS.LOG_WARNING)

    threading.Thread(target=run, daemon=True).start()


class _Resampler:
    """Windowed-sinc resampler that keeps its phase across frames (per-frame linear interpolation wobbled the treble)."""
    HALF = 12
    PHASES = 512
    _table = None

    def __init__(self, channels):
        self.channels = channels
        self.buf = np.zeros((self.HALF, channels), dtype=np.float32)
        self.pos = float(self.HALF)  # input index of the next output sample
        self.taps = np.arange(-self.HALF + 1, self.HALF + 1)
        if _Resampler._table is None:
            d = (np.arange(self.PHASES + 1) / self.PHASES)[:, None] - self.taps[None, :]
            w = np.sinc(d) * (0.42 + 0.5 * np.cos(np.pi * d / self.HALF) + 0.08 * np.cos(2 * np.pi * d / self.HALF))
            _Resampler._table = (w / w.sum(axis=1, keepdims=True)).astype(np.float32)

    def run(self, f, step):
        self.buf = np.concatenate([self.buf, f.astype(np.float32)])
        last = len(self.buf) - self.HALF  # an output sample needs HALF input samples after it
        k = max(0, int(np.ceil((last - self.pos) / step)))
        p = self.pos + step * np.arange(k)
        p = p[p < last]
        base = np.floor(p).astype(int)
        w = self._table[np.rint((p - base) * self.PHASES).astype(int)]
        idx = base[:, None] + self.taps[None, :]
        out = np.stack([(w * self.buf[:, c][idx]).sum(axis=1) for c in range(self.channels)], axis=1)
        self.pos = (p[-1] + step) if len(p) else self.pos
        drop = int(np.floor(self.pos)) - self.HALF
        if drop > 0:
            self.buf = self.buf[drop:]
            self.pos -= drop
        return out


LEVEL_TARGET = -16.0   # LUFS every station is brought to by the leveler
LEVEL_MAX_DB = 12.0    # most the leveler adds or takes away
LEVEL_GATE = -45.0     # quieter frames (pauses, fades) do not move it
LEVEL_WINDOW_S = 6.0   # loudness averaged over about this long
LEVEL_RATE_DB = 1.5    # dB/s the gain moves at most (6x in the first seconds of a station)
LEVEL_CEIL = 0.97      # peaks held under this after the gain
LEVEL_RELEASE_DB = 6.0  # dB/s the peak guard lets go
LEVEL_PEAK_FALL_DB = 0.5  # dB/s the remembered peak falls: the gain never boosts into peaks of the last seconds


class Leveler:
    """Same loudness for every station: slow gain from the K-weighted loudness of the last seconds,
    plus a peak guard so a boost never clips. Gains ramp inside each frame: no steps heard."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.power = None
        self.gain_db = 0.0
        self.guard_db = 0.0
        self.heard_s = 0.0
        self.peak_hold = 0.0

    def process(self, f, kp):
        dur = len(f) / SAMPLE_RATE
        lu = bpmdet.lufs_of(kp)
        if lu is not None and lu > LEVEL_GATE:
            self.heard_s += dur
            a = min(1.0, dur / LEVEL_WINDOW_S)
            self.power = kp if self.power is None else self.power + (kp - self.power) * a
        peak = float(np.abs(f).max())
        self.peak_hold = max(peak, self.peak_hold * 10 ** (-LEVEL_PEAK_FALL_DB * dur / 20))
        gain = self.gain_db
        if self.power is not None:
            want = max(-LEVEL_MAX_DB, min(LEVEL_MAX_DB, LEVEL_TARGET - bpmdet.lufs_of(self.power)))
            if self.peak_hold > 1e-6:
                want = min(want, 20 * math.log10(LEVEL_CEIL / self.peak_hold))  # no boost into the recent peaks
            step = LEVEL_RATE_DB * dur * (6 if self.heard_s < 3 else 1)
            gain += max(-step, min(step, want - gain))
        guard = min(0.0, self.guard_db + LEVEL_RELEASE_DB * dur)
        if peak > 1e-6:
            guard = min(guard, 20 * math.log10(LEVEL_CEIL / peak) - gain)
        g0, g1 = 10 ** ((self.gain_db + self.guard_db) / 20), 10 ** ((gain + guard) / 20)
        if peak * g0 > LEVEL_CEIL:
            g0 = g1  # a peak in this frame: no ramp down from a gain that would clip it
        self.gain_db, self.guard_db = gain, guard
        ramp = np.linspace(g0, g1, len(f), dtype=np.float32)[:, None]
        return f * ramp, g1


class Player:
    """Jitter buffer + sound card output. Starts after `prefill` seconds of audio, rebuffers on underrun."""

    def __init__(self, prefill=2.0, device=None, max_extra=4.0):
        self.prefill = prefill
        self.max_extra = max_extra
        self.device = device
        self.volume_db = 0.0
        self.muted = False
        self.leveler = Leveler()
        self.level_on = False
        self.plugins = None  # plugins.Host of the player window: its audio plugins change what this player hears
        self.frames = deque()
        self.buffered = 0
        self.lock = threading.Lock()
        self.state = "idle"
        self.underruns = 0
        self.card_gaps = 0  # sound card ran dry while our buffer had audio (CPU busy): heard, not a network drop
        self.overflows = 0  # frames thrown away because the buffer was full
        self.drift_s = 0.0  # s taken out (+) or added (-) to follow the card's clock
        self._step = 1.0
        self._rs = None
        self.levels = (0.0, 0.0)
        self.spec_frame = None  # last frame played, for the display's analyser
        self.card_s = CARD_BUFFER_S
        self.meter = deque(maxlen=400)  # per chunk played: (time, peak L, peak R, samples, K energy), for VU and OUT
        self.running = False
        self._run_id = 0
        self._wake = threading.Event()
        self._thread = None

    @property
    def out_db(self):
        """K-weighted loudness of the last 3 s played (LUFS short-term, ungated), None when not playing."""
        if self.state != "playing":
            return None
        rows = self.recent(3.0)
        n = sum(r[3] for r in rows)
        return bpmdet.lufs_of(sum(r[4] for r in rows) / n) if n else None

    def out_peak(self, seconds=2.0):
        """Highest L/R peak played in the last seconds, dBFS; None when not playing or silent."""
        if self.state != "playing":
            return None
        pk = max((max(r[1], r[2]) for r in self.recent(seconds)), default=0.0)
        return 20 * math.log10(pk) if pk > 1e-6 else None

    def recent(self, seconds):
        """Meter rows (time, peak L, peak R, samples, K energy) of the last seconds, oldest first."""
        rows = list(self.meter)
        cut = time.monotonic() - seconds
        i = len(rows)
        while i and rows[i - 1][0] >= cut:
            i -= 1
        return rows[i:]

    @property
    def buffer_s(self):
        return self.buffered / SAMPLE_RATE

    def push(self, frame):
        # resampled here, not in the audio thread: its many numpy calls each wait for the GIL while a stamp runs
        frame = self._follow_clock(frame)
        with self.lock:
            self.frames.append(frame)
            self.buffered += len(frame)
            limit = (self.prefill + self.max_extra) * SAMPLE_RATE
            while self.buffered > limit and len(self.frames) > 1:
                self.buffered -= len(self.frames.popleft())
                self.overflows += 1  # audio thrown away: heard as a jump

    def _follow_clock(self, f):
        """The card's clock is never the station's: the buffer creeps up (or down) for hours. While it is off the
        chosen size, play DRIFT_RATE faster (slower) through a continuous sinc resampler: no jump, treble intact."""
        off = self.buffer_s - self.prefill if self.state == "playing" else 0.0
        if abs(off) > DRIFT_MARGIN_S:
            self._step = 1 + DRIFT_RATE if off > 0 else 1 - DRIFT_RATE
        elif abs(off) < DRIFT_STOP_S:
            self._step = 1.0
        if self._rs is None or self._rs.channels != f.shape[1]:
            if self._step == 1.0:
                return f
            self._rs = _Resampler(f.shape[1])
        out = self._rs.run(f, self._step)
        self.drift_s += (len(f) - len(out)) / SAMPLE_RATE
        return out.astype(f.dtype)

    def start(self):
        if self.running:
            return
        self.state = "buffering"
        self._step, self._rs = 1.0, None
        self.leveler.reset()  # a new station: its own loudness
        self._run_id += 1
        self.running = True
        if self._thread is None:
            stall_watch()
            _players.append(self)
            self._thread = threading.Thread(target=self._worker, daemon=True)
            self._thread.start()
        self._wake.set()

    def _worker(self):
        # one audio thread for the whole life: no overlapping players, no reused COM thread ids
        _com_init()
        while True:
            self._wake.wait()
            self._wake.clear()
            if self.running:
                self._run()

    def stop(self):
        self.running = False
        with self.lock:
            self.frames.clear()
            self.buffered = 0
        self.state = "idle"
        self.levels = (0.0, 0.0)

    def _pop(self):
        with self.lock:
            if not self.frames:
                return None
            f = self.frames.popleft()
            self.buffered -= len(f)
            return f

    @staticmethod
    def _card_empty(player):
        try:
            return player.currentpadding == 0  # Windows only: samples still queued in the card
        except Exception:
            return False

    def _run(self):
        device = self.device
        try:
            from LXST.Sinks import Backend
            with AUDIO_LOCK:
                backend = Backend(preferred_device=device)
        except Exception as e:
            RNS.log(f"No audio output: {e}", RNS.LOG_ERROR)
            self.state = "no audio output"
            return
        # sound card buffer: at 20 ms a busy PC let it run dry (clicks with a full jitter buffer)
        with locked_audio(lambda: backend.get_player(samples_per_frame=card_block(int(SAMPLE_RATE * self.card_s)))) as player:
            while True:
                self._play(player, self._run_id)
                # the card stays open a while: closing and opening it again soon after crashed LXST on Windows
                idle = time.monotonic()
                while not self.running and time.monotonic() - idle < CARD_KEEP_S:
                    self._wake.wait(0.5)
                if not self.running or self.device != device:
                    break
                self._wake.clear()
        if self.running:
            self._wake.set()  # another device: the worker opens it

    def _play(self, player, run_id):
        target = self.prefill
        fed = False
        while self.running and run_id == self._run_id:
            if self.state == "buffering":
                if self.buffer_s >= target:
                    self.state = "playing"
                else:
                    time.sleep(0.05)
                    continue
            f = self._pop()
            if f is None:
                self.underruns += 1
                self.state = "buffering"
                self.levels = (0.0, 0.0)
                target = max(0.5, self.prefill / 2)  # refill faster after a dropout
                fed = False  # the card empties while we refill: not a card gap
                continue
            pg = self.plugins
            if pg is not None and pg.chain:
                f = pg.process(f if f.shape[1] == 2 else np.repeat(f[:, :1], 2, axis=1))
            kp = bpmdet.k_power(f)  # one analysis for the leveler and the meter
            if self.level_on:
                f, g = self.leveler.process(f, kp)
                kp *= g * g
            if self.muted:
                f = np.zeros_like(f)  # still paced and consumed: unmute is live, no delay
                kp = 0.0
            elif self.volume_db:
                f = np.clip(f * 10 ** (self.volume_db / 20), -1.0, 1.0)
                kp *= 10 ** (self.volume_db / 10)
            peak = np.abs(f).max(axis=0)
            self.levels = (float(peak[0]), float(peak[-1]))
            self.spec_frame = f  # the display's analyser takes it from here
            self.meter.append((time.monotonic(), self.levels[0], self.levels[1], len(f), kp * len(f)))
            if fed and self._card_empty(player):
                self.card_gaps += 1
            player.play(fit_channels(f, getattr(player, "channels", CHANNELS)).astype(np.float32))
            fed = True


_monitor = None


def monitor_player(device=None):
    """The station's monitor, one Player reused: a new one per toggle opened the card while the old one closed it."""
    global _monitor
    if _monitor is None:
        _monitor = Player(prefill=0.3, device=device, max_extra=0.5)
        _monitor.card_s = 0.2  # the station's monitor: low delay
    _monitor.device = device
    return _monitor


TUNING = {"searching": "Searching...", "connecting": "Connecting...", "ringing": "Ringing...",
          "buffering": "Buffering...", "retrying": "Retrying..."}


def tuning_text(snap):
    """What the station list shows for the station being tuned in (not playing yet), "" otherwise."""
    st = snap.get("state")
    if st not in TUNING or not snap.get("call_id"):
        return ""
    m = snap.get("message") or ""
    return m[:1].upper() + m[1:] if st == "retrying" and m.startswith("retry") else TUNING[st]


def announce_emitted(destination_hash):
    """Emission time of the announce just received (signed by the station, repeaters cannot change it), 0 if unknown."""
    try:
        blobs = RNS.Transport.path_table[destination_hash][4]  # IDX_PT_RANDBLOBS
        return int.from_bytes(blobs[-1][5:10], "big") if blobs else 0
    except Exception:
        return 0


class Station:
    def __init__(self, call_id, name="", listeners=None, now_playing="", kbps=None, on_air=True):
        self.call_id, self.name, self.listeners = call_id, name, listeners
        self.now_playing, self.kbps, self.on_air = now_playing, kbps, on_air
        self.slots = 0  # 0 = no limit or unknown
        self.emitted = 0  # when the station sent its last announce (its own clock)
        self.legacy = False  # before 0.4 the state came in the announce, newer stations answer a status request
        self.checked = 0  # last status request (answered or not)
        self.fails = 0  # status requests in a row without a reply
        self.version = ""  # radio-lxst version the station sent (announce or status)
        self.fav = False  # starred by the user: listed first
        self.heard = time.time()
        self.off_since = None  # when we first saw it off air or silent (None = on air or not known yet)
        self.no_answer = 0  # last call that failed; cleared by a call that plays or a new announce

    @property
    def air_text(self):
        """ON, ON - No reply (on air by its status, but our last call got nothing), off."""
        if not self.on_air:
            return "off"
        return "ON - No reply" if self.no_answer else "ON"

    def set_air(self, on):
        if on:
            self.off_since = None
        elif self.off_since is None:
            self.off_since = time.time()

    @property
    def listeners_text(self):
        if self.listeners is None:
            return ""
        return f"{self.listeners}/{self.slots}" if self.slots else str(self.listeners)

    @property
    def quality(self):
        # what the station streams: High 60 ms packets (56 kbit/s max), Steady 120 ms (28)
        if not self.kbps:
            return ""
        return "High" if self.kbps >= 56 else "Steady"

    @property
    def hops(self):
        dh = RNS.Destination.hash_from_name_and_identity("lxst.telephony", bytes.fromhex(self.call_id))
        return RNS.Transport.hops_to(dh) if RNS.Transport.has_path(dh) else None

    def to_dict(self):
        return {"call_id": self.call_id, "name": self.name, "listeners": self.listeners,
                "now_playing": self.now_playing, "kbps": self.kbps, "on_air": self.on_air, "heard": self.heard,
                "slots": self.slots, "emitted": self.emitted, "legacy": self.legacy, "checked": self.checked,
                "version": self.version, "fav": self.fav, "off_since": self.off_since, "no_answer": self.no_answer}


class Directory:
    """Stations heard through radiolxst.station announces, kept on disk between runs."""

    aspect_filter = STATION_ASPECT

    def __init__(self, path):
        self.path = path
        self.stations = {}
        self.on_change = None
        self.on_heard = None  # (call_id): a station really spoke (new announce)
        self._busy = set()
        self._busy_lock = threading.Lock()
        self._force = set()  # asked even if not heard for STATUS_WINDOW (silent check)
        self.round = None  # Refresh going on: {"todo", "total", "done", "now", "on", "off", "silent"}
        self.note = ("", 0)  # how the last Refresh ended, until when it is shown
        try:
            with open(path, encoding="utf-8") as f:
                for d in json.load(f):
                    s = Station(d["call_id"], d.get("name", ""), d.get("listeners"), d.get("now_playing", ""),
                                d.get("kbps"), d.get("on_air", True))
                    s.heard = d.get("heard", 0)
                    s.slots = d.get("slots", 0) or 0
                    s.emitted = d.get("emitted", 0) or 0
                    s.legacy = bool(d.get("legacy", False))
                    s.checked = d.get("checked", 0) or 0
                    s.version = str(d.get("version") or "")
                    s.fav = bool(d.get("fav", False))
                    s.off_since = d.get("off_since")
                    s.no_answer = d.get("no_answer", 0) or 0
                    if s.off_since is None and not s.on_air:
                        s.off_since = time.time()  # list from an older version: counted from now
                    self.stations[s.call_id] = s
        except Exception:
            pass
        self.expire_silent()
        RNS.Transport.register_announce_handler(self)

    def expire_silent(self):
        """Stations shown on air but not heard for STATUS_WINDOW: asked once more, off ("no reply") only if they
        do not answer. The player may have been closed or offline, so silence alone is not proof."""
        now = time.time()
        for s in list(self.stations.values()):
            if (s.on_air or s.now_playing == "not heard") and not s.legacy and now - s.heard > STATUS_WINDOW:
                self._force.add(s.call_id)

    def received_announce(self, destination_hash, announced_identity, app_data):
        try:
            cid = announced_identity.hash.hex()
            emitted = announce_emitted(destination_hash)
            old = self.stations.get(cid)
            if emitted and old and emitted <= old.emitted:
                # a repeater replaying an announce we already had: the station did not speak again
                RNS.log(f"Ignored replayed announce of {old.name or cid} "
                        f"(sent {time.strftime('%d/%m %H:%M', time.localtime(emitted))})", RNS.LOG_INFO)
                return
            if not app_data:
                # path response without data: only refresh, never wipe what we know
                if old:
                    old.heard, old.emitted = time.time(), max(old.emitted, emitted)
                return
            info = mp.unpackb(app_data)
            if not isinstance(info, dict):
                return
            if "air" in info:
                # station before 0.4: its state is in the announce
                s = Station(cid, plain(info.get("n", ""), 48), _num(info.get("l")), no_onair(plain(info.get("np", ""), 112)),
                            _num(info.get("kb")), bool(info.get("air", True)))
                s.slots = _num(info.get("s")) or 0
                s.fav = bool(old and old.fav)
                s.legacy = True
                s.off_since = old.off_since if old else None
                s.set_air(s.on_air)
                RNS.log(f"Heard station {s.name or cid} ({'on air' if s.on_air else 'off air'})", RNS.LOG_NOTICE)
            else:
                # stations announce while on air: no link needed, track and listeners come with the next round
                s = old or Station(cid)
                if old is None:
                    s.checked = time.time()
                elif not s.on_air:
                    s.listeners, s.now_playing = None, ""
                s.on_air = True
                s.set_air(True)
                s.name, s.kbps, s.legacy, s.heard = plain(info.get("n", ""), 48), _num(info.get("kb")), False, time.time()
                s.fails = 0
                s.no_answer = 0  # it spoke again (maybe restarted): worth a new try
                RNS.log(f"Heard station {s.name or cid}", RNS.LOG_NOTICE)
            s.emitted = emitted
            s.version = plain(info.get("v") or s.version, 16)
            self.stations[cid] = s
            self.save()
            if callable(self.on_change):
                self.on_change()
            if callable(self.on_heard):
                self.on_heard(cid)
        except Exception as e:
            RNS.log(f"Bad station announce: {e}", RNS.LOG_DEBUG)

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump([s.to_dict() for s in list(self.stations.values())], f, indent=1)
        except OSError:
            pass

    # live state: asked to the station (GET "status" over a Link), never put in announces
    def poll(self, skip=()):
        """Ask the stations heard lately for their state, a few at a time, each every STATUS_EVERY s."""
        self.expire_silent()
        now = time.time()
        with self._busy_lock:
            r = self.round
            if r and r["done"] < r["total"]:  # a Refresh first, the usual checks after it
                while r["todo"] and len(self._busy) < STATUS_PARALLEL:
                    s = self.stations.get(r["todo"].pop(0))
                    if s is None or s.call_id in skip:  # forgotten or tuned in meanwhile
                        r["done"] += 1
                        continue
                    self._busy.add(s.call_id)
                    s.checked, s.fails, r["now"] = now, 0, s.call_id
                    threading.Thread(target=self._check, args=(s, r), daemon=True).start()
                return
            for s in sorted(list(self.stations.values()), key=lambda s: s.checked):
                if len(self._busy) >= STATUS_PARALLEL:
                    break
                wait = STATUS_EVERY * min(2 ** s.fails, STATUS_BACKOFF_MAX)
                if s.legacy or s.call_id in skip or s.call_id in self._busy or now - s.checked < wait \
                        or (now - s.heard > STATUS_WINDOW and s.call_id not in self._force):
                    continue
                self._busy.add(s.call_id)
                s.checked = now
                threading.Thread(target=self._check, args=(s,), daemon=True).start()

    def refresh(self, skip=()):
        """Refresh button: ask every station again now, silent ones too (not more than once every STATUS_MIN_GAP s
        per station): favourites, on air, off air, then those that did not reply. Returns how many."""
        now = time.time()
        todo = sorted((s for s in list(self.stations.values())
                       if not s.legacy and s.call_id not in skip and now - s.checked >= STATUS_MIN_GAP),
                      key=lambda s: (s.now_playing == "no reply", not s.fav, not s.on_air, (s.name or "?").casefold()))
        with self._busy_lock:
            self.round = {"todo": [s.call_id for s in todo], "total": len(todo), "done": 0, "now": "",
                          "on": 0, "off": 0, "silent": 0} if todo else None
        self.note = ("", 0) if todo else ("Already up to date", time.monotonic() + 8)
        self.poll(skip)
        return len(todo)

    def stop_refresh(self, note="Refresh stopped"):
        """The one being asked ends by itself."""
        with self._busy_lock:
            self.round = None
        self.note = (note, time.monotonic() + 8)

    def refresh_state(self):
        """For the window: (text or "", share done 0..1 or None when no Refresh is going on, Call ID being asked)."""
        r = self.round
        if r and r["done"] >= r["total"]:
            parts = [f"{r[k]} {t}" for k, t in (("on", "on air"), ("off", "off air"), ("silent", "no reply")) if r[k]]
            self.stop_refresh("Done: " + (", ".join(parts) or "nothing to ask"))
            r = None
        if r:
            now = self.stations.get(r["now"])
            return (f"Checking {min(r['done'] + 1, r['total'])}/{r['total']}" + (f": {now.name or now.call_id}" if now else ""),
                    r["done"] / r["total"], r["now"])
        return (self.note[0] if time.monotonic() < self.note[1] else ""), None, ""

    def _check(self, s, r=None):
        try:
            # first failure only: later tries already ask a fresh path, no extra path requests for dead stations
            st = ask_status(s.call_id, drop_stale=s.now_playing != "no reply")
            if st == NO_ANSWER:
                # link up, request not answered: a station before 0.4 (or busy), keep what we know
                RNS.log(f"Station {s.name or s.call_id}: link ok, no status answer", RNS.LOG_INFO)
            elif st is None:
                if s.on_air or s.listeners or s.now_playing != "no reply":
                    RNS.log(f"Station {s.name or s.call_id}: no reply to status", RNS.LOG_INFO)
                silent = s.on_air and s.heard and time.time() - s.heard > STATUS_WINDOW
                s.on_air, s.listeners, s.now_playing = False, None, "no reply"
                s.set_air(False)
                if silent:
                    s.off_since = s.heard  # off since last heard: Forget stations off air drops it in time
                s.fails += 1
            else:
                s.on_air, s.listeners = bool(st.get("air")), _num(st.get("l"))
                s.set_air(s.on_air)
                s.now_playing = no_onair(plain(st.get("np") or "", 112)) if s.on_air else "off air"
                s.slots = _num(st.get("s")) or 0
                s.kbps = _num(st.get("kb", s.kbps))
                s.name = plain(st.get("n") or s.name, 48)
                s.heard, s.fails = time.time(), 0
                s.version = plain(st.get("v") or s.version, 16)
            self.save()
            if callable(self.on_change):
                self.on_change()
        finally:
            with self._busy_lock:
                self._busy.discard(s.call_id)
                self._force.discard(s.call_id)
                if r:
                    r["done"] += 1
                    r["now"] = ""
                    r["on" if s.on_air else "silent" if s.now_playing == "no reply" else "off"] += 1

    def add(self, call_id):
        """A Call ID typed in (seen on a map, announce never heard here): listed now, name and state asked at once.
        Returns False if it is not a Call ID, None if already listed."""
        cid = call_id.strip().lower()
        if len(cid) != 32 or any(ch not in "0123456789abcdef" for ch in cid):
            return False
        if cid in self.stations:
            return None
        s = self.stations[cid] = Station(cid, on_air=False)
        s.now_playing, s.checked = "asking...", 0
        self.save()
        if callable(self.on_change):
            self.on_change()
        return True

    def mark_no_reply(self, call_id):
        """Tuning in failed: shown off ("no reply") and its state asked again at the next round, so a station
        that is really on air comes back by itself."""
        s = self.stations.get(call_id)
        if s:
            s.no_answer = time.time()  # if its status still says on air: shown "ON - No reply"
        if s and (s.on_air or s.now_playing != "no reply"):
            s.on_air, s.listeners, s.now_playing = False, None, "no reply"
            s.set_air(False)
            s.checked, s.fails = 0, 0
            self.save()

    def mark_off(self, call_id):
        """The station hung up or refused us: show it off air until it announces again."""
        s = self.stations.get(call_id)
        if s and (s.on_air or s.listeners or s.now_playing != "offline"):
            s.on_air, s.listeners, s.now_playing = False, 0, "offline"
            s.set_air(False)
            self.save()

    def forget_off(self, hours, keep=()):
        """Drop stations off air (or silent) for more than hours, favourites and keep excepted: no more status
        or path requests for them. A new announce lists them again. Returns the names dropped."""
        now, gone = time.time(), []
        for s in list(self.stations.values()):
            if s.fav or s.call_id in keep or s.on_air or s.off_since is None:
                continue
            if now - s.off_since > hours * 3600:
                self.stations.pop(s.call_id, None)
                gone.append(s.name or s.call_id)
        if gone:
            self.save()
            if callable(self.on_change):
                self.on_change()
        return gone

    def name_of(self, call_id):
        s = self.stations.get(call_id)
        return s.name if s else ""


def ask_status(call_id, timeout=STATUS_TIMEOUT, drop_stale=False):
    """The station's live state (dict of the in-call info), NO_ANSWER if the link came up but the request
    was not answered, None if the station cannot be reached (drop_stale: then forget the path, it may be old)."""
    try:
        ident_hash = bytes.fromhex(call_id)
        dh = RNS.Destination.hash_from_name_and_identity(STATION_ASPECT, ident_hash)
    except ValueError:
        return None
    end = time.time() + timeout
    if not RNS.Transport.has_path(dh):
        RNS.Transport.request_path(dh)
        while not RNS.Transport.has_path(dh) and time.time() < end:
            time.sleep(0.25)
    ident = RNS.Identity.recall(dh)
    if ident is None or ident.hash != ident_hash:
        return None
    dest = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, *STATION_ASPECT.split("."))
    box, done = [], threading.Event()
    link = RNS.Link(dest)
    try:
        while link.status != RNS.Link.ACTIVE and link.status != RNS.Link.CLOSED and time.time() < end:
            time.sleep(0.1)
        if link.status != RNS.Link.ACTIVE:
            if drop_stale:
                drop_path(dh)
            return None
        link.request("status", None, response_callback=lambda r: (box.append(r.response), done.set()),
                     failed_callback=lambda r: done.set(), timeout=max(1.0, end - time.time()))
        done.wait(max(0.5, end - time.time()) + 1)
        return box[0] if box and isinstance(box[0], dict) else NO_ANSWER
    finally:
        try:
            link.teardown()
        except Exception:
            pass


def default_listener_name(identity):
    return f"Radio-LXST Client #{identity.hash.hex()[:4]}" if identity else "Radio-LXST Client"


class CommentBook:
    """Comments of the station on now, as the station sent them: only what changed is asked again."""
    PAGES = 20  # pages of changes at most per refresh

    def __init__(self):
        self.lock = threading.Lock()
        self.cid = ""
        self.rows = {}    # id -> record (deleted ones kept as a mark: a relay passes them on)
        self.cur = 0.0    # the station's change time of the newest record we have
        self.busy = False
        self.err = ""
        self.at = 0.0     # last refresh done (monotonic)

    def reset(self, cid):
        with self.lock:
            if cid != self.cid:
                self.cid, self.rows, self.cur, self.err, self.at = cid, {}, 0.0, "", 0.0

    def merge(self, r, first=False):
        """One reply {"c": [...], "more": bool, "cn": newest}; True when more pages wait."""
        with self.lock:
            for x in (r.get("c") if isinstance(r.get("c"), list) else [])[:200]:
                x = clean_comment(x)
                if x is None:
                    continue
                self.rows[x["i"]] = x
                ts = x.get("ts")
                if isinstance(ts, (int, float)) and ts > self.cur:
                    self.cur = float(ts)
            cn, more = r.get("cn"), bool(r.get("more"))
            if (first or not more) and isinstance(cn, (int, float)) and math.isfinite(cn) and cn > self.cur:
                self.cur = float(cn)  # all changes up to cn are here (the first page: only the latest)
            while len(self.rows) > 3000:
                self.rows.pop(min(self.rows))
        return more

    def list(self):
        """Records, oldest first."""
        with self.lock:
            return [self.rows[i] for i in sorted(self.rows) if not self.rows[i].get("x")]

    def since(self, ts, first_page=100, page=40):
        """As the station answers: the latest when ts is 0, else what changed after ts (a relay's listeners)."""
        with self.lock:
            if not ts:
                rows = [self.rows[i] for i in sorted(self.rows) if not self.rows[i].get("x")][-first_page:]
                return {"c": rows, "more": False, "cn": self.cur}
            rows = sorted((x for x in self.rows.values() if x.get("ts", 0) > ts), key=lambda x: x["ts"])
            return {"c": rows[:page], "more": len(rows) > page, "cn": self.cur}


class Client:
    def __init__(self, identity, prefill=3.0, device=None, nick=""):
        self.identity = identity
        self.nick = nick
        self.player = Player(prefill, device)
        self.link = None
        self.state = "idle"
        self.message = ""
        self.call_id = None
        self.station_name = ""
        self.profile = PROFILES["SHQ"]
        self.steady = False  # quality STEADY: 120 ms packets
        self.lora = False    # quality LORA: LORA_MS packets, no pictures or lyrics asked
        self.started = None
        self.bytes = 0
        self.frames = 0
        self.concealed = 0  # lost packets filled by the Opus decoder (stations 0.9+)
        self._seq = None
        self._seq_t = 0.0
        self._pkt_ms = 60
        self.decoder = None
        self._gen = 0
        self.meta = {}
        self.retries = 0
        self.waits = RETRY_WAITS
        self.reconnect = False  # station hung up: try HANGUP_WAITS times before calling it offline
        self._back = 0.0  # when the station spoke again while we retry after its hang up: try now
        self.last_audio = 0.0
        self._retry_lock = threading.Lock()
        self._lock = threading.RLock()  # tune/hangup vs packets of the old link
        self.cover_dir = None  # logo and covers kept on disk by hash (the GUI player sets it)
        self._pics = {}        # hash -> packed picture, the last ones
        self._pic_wait = {}    # hash -> time asked (or failed): not asked again for a while
        self.book = CommentBook()
        self.hearted = None    # (call id, heart, count, when): our last heart, newer than the meta maybe

    @property
    def listener_name(self):
        return (self.nick or "").strip()[:32] or default_listener_name(self.identity)

    def set_nick(self, nick):
        """The name the station shows for us; sent now if a call is on."""
        if (nick or "").strip() == (self.nick or "").strip():
            return
        self.nick = nick
        link = self.link
        if link is not None and self.state == "playing":
            self._send_name(link)

    def _send_name(self, link):
        try:
            info = {"n": self.listener_name, "ms": LORA_MS if self.lora else STEADY_MS if self.steady else 0, "a": "radio-lxst", "v": __version__}
            if getattr(self, "relay", False):
                info.update(relay=1, a="radio-lxst relay")  # the station decides whether relays may take it
            RNS.Packet(link, mp.packb({FIELD_LISTENER: info}), create_receipt=False).send()
        except Exception:
            pass

    def tune(self, call_id, profile=None, name="", why=""):
        self.hangup()
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.call_id = call_id.strip().lower()
            self.station_name = name
            self.meta = {}
            self.prev_meta = ({}, 0)
            self.np_heard_at = 0
        RNS.log(f"Tuning to {self.call_id}" + (f" ({why})" if why else ""), RNS.LOG_NOTICE)
        if profile is not None:
            self.profile = profile
        self.retries, self.waits, self._back = 0, RETRY_WAITS, 0.0
        self.state, self.message = "searching", "looking for a path"
        threading.Thread(target=self._dial, args=(gen,), daemon=True).start()

    def _dial(self, gen):
        try:
            ident_hash = bytes.fromhex(self.call_id)
            if len(ident_hash) != RNS.Reticulum.TRUNCATED_HASHLENGTH // 8:
                raise ValueError
        except ValueError:
            self._fail("invalid Call ID")
            return
        dh = RNS.Destination.hash_from_name_and_identity("lxst.telephony", ident_hash)
        why = None
        hung = self.retries and self.waits is HANGUP_WAITS  # one try per retry, fresh path from the second
        for i in range(1 if hung else DIAL_TRIES):
            why = self._attempt(gen, dh, fresh=i > 0 or (hung and self.retries > 1))
            if why == "station off air":
                break  # after a hang up: off air now, maybe back on air in a moment
            if why in (None, "ok", "rejected"):
                return
        if self.retries:
            self._schedule_retry(gen, why)
        else:
            self._fail(why)

    def _attempt(self, gen, dh, fresh):
        """One try: path (a fresh one if asked) + call. Returns ok, rejected, a failure reason, or None if cancelled."""
        self._back = 0.0
        if fresh:
            self.state, self.message = "searching", "asking for a fresh path"
            drop_path(dh)
        if not RNS.Transport.has_path(dh):
            RNS.Transport.request_path(dh)
            t = time.time()
            while not RNS.Transport.has_path(dh) and time.time() - t < PATH_WAIT:
                if gen != self._gen:
                    return None
                time.sleep(0.2)
        remote = RNS.Identity.recall(dh)
        if gen != self._gen:
            return None
        if not remote:
            return "no path to the station"
        if remote.hash.hex() != self.call_id:
            RNS.log(f"Path for {self.call_id} gave identity {remote.hash.hex()}", RNS.LOG_WARNING)
            return "wrong identity on the path"
        self.state, self.message = "connecting", (f"{RNS.Transport.hops_to(dh)} hops"
                                                  if RNS.Transport.has_path(dh) else "")
        dest = RNS.Destination(remote, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxst", "telephony")
        self.decoder = Opus()
        self.decoder.sink = _Sink()
        self.bytes = self.frames = self.concealed = 0
        self._seq = None
        link = RNS.Link(dest, closed_callback=lambda l: self._closed(l, gen))
        link.set_packet_callback(lambda data, packet: self._packet(link, data, gen))
        self.link = link
        t = time.time()
        while gen == self._gen and self.state in ("connecting", "ringing") and time.time() - t < ANSWER_WAIT \
                and link.status != RNS.Link.CLOSED:
            if self.state == "connecting" and self._back > t:
                RNS.log("The station is back: trying again now", RNS.LOG_NOTICE)
                break  # this link went out on the old path, the station just spoke on a new one
            time.sleep(0.2)
        if gen != self._gen:
            return None
        if self.state == "playing":
            return "ok"
        if self.state == "failed":
            return "rejected"
        off_air = self.state == "retrying" and self.message == "station off air"
        self.link = None
        try:
            link.teardown()
        except Exception:
            pass
        return "station off air" if off_air else "no answer"

    def _signal(self, link, signals):
        RNS.Packet(link, mp.packb({FIELD_SIGNALLING: signals}), create_receipt=False).send()

    def set_quality(self, name):
        """Quality by name (PROFILES): Opus profile and, for STEADY / LORA, the longer packets."""
        name = quality_key(name)
        steady, lora = name == "STEADY", name == "LORA"
        if (steady, lora) != (self.steady, self.lora):
            self.steady, self.lora = steady, lora
            link = self.link
            if self.state == "playing" and link is not None and link.status == RNS.Link.ACTIVE:
                self._send_name(link)
                what = "Steady" if steady else "LoRa" if lora else "Station"
                RNS.log(f"{what} packets asked to the station", RNS.LOG_NOTICE)
        self.set_profile(PROFILES.get(name, 0x60))

    def set_profile(self, profile):
        """New quality: kept for the next tune, and asked on the open call (the station switches codec)."""
        if profile == self.profile:
            return
        self.profile = profile
        link = self.link
        if self.state == "playing" and link is not None and link.status == RNS.Link.ACTIVE:
            try:
                self._signal(link, [PREFERRED_PROFILE + profile])
                RNS.log(f"Quality {profile:#04x} asked to the station", RNS.LOG_NOTICE)
            except Exception as e:
                RNS.log(f"Quality change failed: {e}", RNS.LOG_WARNING)

    def _packet(self, link, data, gen):
        if gen != self._gen:
            return
        try:
            msg = mp.unpackb(data)
        except Exception:
            return
        if not isinstance(msg, dict):
            return
        with self._lock:
            if gen == self._gen and link is self.link:
                self._handle(link, msg, gen, len(data))

    def _handle(self, link, msg, gen, size):
        for s in msg.get(FIELD_SIGNALLING, []) if isinstance(msg.get(FIELD_SIGNALLING), list) else []:
            if s == STATUS_AVAILABLE:
                link.identify(self.identity)
            elif s == STATUS_RINGING:
                self.state, self.message = "ringing", ""
                self._signal(link, [PREFERRED_PROFILE + self.profile, PREFERRED_MODE + MODE_HALF_DUPLEX])
            elif s == STATUS_ESTABLISHED:
                self.state, self.message = "playing", ""
                self.started = self.last_audio = time.time()
                self.player.start()
                self._send_name(link)
                threading.Thread(target=self._watch, args=(gen, link), daemon=True).start()
                RNS.log(f"Tuned in to {self.station_name or self.call_id}", RNS.LOG_NOTICE)
        meta = msg.get(FIELD_META)
        if isinstance(meta, dict):
            meta = {k: fix_text(v) if k in ("np", "t", "n", "sn") else v for k, v in clean_meta(meta).items()}
            if meta.get("np") != self.meta.get("np"):
                self.prev_meta = (self.meta, getattr(self, "meta_t", 0))  # still heard until the buffer plays out
                try:
                    late = max(0.0, -float(meta.get("tp") or 0))  # the new track starts later at the station
                except (TypeError, ValueError):
                    late = 0.0
                self.np_heard_at = time.monotonic() + self.player.buffer_s + late
            self.meta, self.meta_t = meta, time.monotonic()
            if meta.get("n"):
                self.station_name = str(meta["n"])[:48]
        for s in msg.get(FIELD_SIGNALLING, []) if isinstance(msg.get(FIELD_SIGNALLING), list) else []:
            if s == STATUS_BUSY:
                m = self.meta
                if m.get("x") in ("kicked", "banned"):
                    self._fail("removed by the station" if m["x"] == "kicked" else "banned by the station")
                    continue
                if m.get("x") == "norelay":
                    self._fail("station relay not allowed")
                    continue
                full = f" ({m['l']}/{m['s']})" if m.get("s") and m.get("l") is not None else ""
                self._fail(f"station full{full}, try later")
            elif s == STATUS_REJECTED:
                if self.retries and self.waits is HANGUP_WAITS:
                    self.state, self.message = "retrying", "station off air"  # keep trying after a hang up
                else:
                    self._fail("station off air")
        frames = msg.get(FIELD_FRAMES)
        if frames is not None:
            if not self._check_seq(msg.get(FIELD_SEQ)):
                return
            got = 0  # samples in this packet (LoRa packets carry several frames)
            for f in frames if isinstance(frames, list) else [frames]:
                if not f or f[0] != 0x01:
                    continue  # only Opus
                try:
                    pcm = self.decoder.decode(f[1:])
                    self.player.push(pcm)
                    got += len(pcm)
                    self.last_audio = time.time()
                    self.frames += 1
                except Exception as e:
                    RNS.log(f"Decode error: {e}", RNS.LOG_DEBUG)
            if got:
                self._pkt_ms = round(got * 1000 / SAMPLE_RATE)
                self.bytes += size

    def _check_seq(self, seq):
        """False for a packet already played. Lost packets before this one become Opus concealment:
        the buffer keeps its size instead of losing their length for good."""
        if not isinstance(seq, int):
            return True  # station before 0.9
        now, last, last_t = time.monotonic(), self._seq, self._seq_t
        d = (seq - last) & 0xFF if last is not None else 1
        if d == 0 or (d > 128 and now - last_t < 2):
            return False  # duplicate or late: its place was already played (a long silence restarts the count)
        self._seq, self._seq_t = seq, now
        missing = d - 1
        if 0 < missing <= 128 and missing * self._pkt_ms <= CONCEAL_MAX_MS and now - last_t < CONCEAL_MAX_MS / 1000 + 1 \
                and self.decoder.decoder_configured:
            self._conceal(missing)
        return True

    def _conceal(self, packets):
        try:
            dec = self.decoder
            for _ in range(packets * self._pkt_ms // 60):
                raw = dec.opus_decoder.decode_missing_packet(60)
                pcm = np.frombuffer(raw, dtype="int16") / dec.TYPE_MAP_FACTOR
                self.player.push(pcm.reshape(len(pcm) // dec.channels, dec.channels))
            self.concealed += packets
        except Exception as e:
            RNS.log(f"Concealment error: {e}", RNS.LOG_DEBUG)

    def _closed(self, link, gen):
        if gen != self._gen or link is not self.link:
            return
        if self.state != "playing":
            return  # while connecting, _attempt sees the closed link
        self.player.stop()
        if link.teardown_reason == RNS.Link.TIMEOUT:
            RNS.log("Lost the station (network)", RNS.LOG_NOTICE)
            self._schedule_retry(gen, "lost the station", link)
            return
        RNS.log("Station closed the link", RNS.LOG_NOTICE)
        if self.reconnect:
            self.retries, self.waits = 0, HANGUP_WAITS
            self._schedule_retry(gen, "the station hung up", link)
            return
        self.state, self.message = "ended", "the station hung up"

    def _watch(self, gen, link):
        while gen == self._gen and self.link is link and self.state == "playing":
            time.sleep(1)
            if gen != self._gen or self.link is not link or self.state != "playing":
                return  # dropped while asleep: the retry count is not ours to reset any more
            now = time.time()
            if self.retries and now - self.started > STEADY_S:
                self.retries, self.waits = 0, RETRY_WAITS
            if now - self.last_audio > NO_AUDIO_S and gen == self._gen and self.link is link:
                RNS.log(f"No audio for {NO_AUDIO_S} s", RNS.LOG_NOTICE)
                self._schedule_retry(gen, "no audio from the station", link)
                return

    def _schedule_retry(self, gen, why, dropped=None):
        """After a drop while playing: try again with growing pauses, then give up."""
        with self._retry_lock:
            if gen != self._gen or (dropped is not None and dropped is not self.link):
                return  # cancelled, or this drop is already being handled
            if self.retries >= len(self.waits) and not self._back:
                if self.waits is HANGUP_WAITS:
                    # tried enough: say what the station really is now
                    self._fail("station off air" if why == "station off air" else "station offline")
                else:
                    self._fail(f"{why}, gave up after {len(self.waits)} retries")
                return
            if self.retries >= len(self.waits):
                wait = 0  # out of retries, but the station just spoke: one more, now
            else:
                wait = self.waits[self.retries]
                self.retries += 1
            link, self.link = self.link, None
            self.state = "retrying"
        if link:
            try:
                link.teardown()
            except Exception:
                pass
        self.player.stop()
        self.state = "retrying"
        RNS.log(f"{why}: retry {self.retries}/{len(self.waits)} in {wait} s", RNS.LOG_NOTICE)
        threading.Thread(target=self._retry, args=(gen, wait), daemon=True).start()

    def station_back(self, call_id):
        """An announce or on-air message from the station we retry after its hang up: no more waiting."""
        if self.reconnect and self.waits is HANGUP_WAITS and self.retries and call_id == self.call_id \
                and self.state in ("retrying", "searching", "connecting"):
            self._back = time.time()

    def _retry(self, gen, wait):
        end = time.time() + wait
        while time.time() < end and not self._back:
            if gen != self._gen:
                return
            self.message = f"retry {self.retries}/{len(self.waits)} in {end - time.time():.0f} s"
            time.sleep(0.5)
        if gen != self._gen:
            return
        self.state, self.message = "searching", f"retry {self.retries}/{len(self.waits)}"
        self._dial(gen)

    def _fail(self, why):
        self.state, self.message = "failed", why
        RNS.log(f"Tune failed: {why}", RNS.LOG_WARNING)
        self.player.stop()
        if self.link:
            try:
                self.link.teardown()
            except Exception:
                pass

    def hangup(self):
        with self._lock:
            self._gen += 1
        if self.link:
            try:
                self.link.teardown()
            except Exception:
                pass
            self.link = None
        self.player.stop()
        if self.state not in ("idle", "failed"):
            self.state, self.message = "idle", ""

    def _heard(self, meta, meta_t):
        # raw position of a meta's track at the speaker: the station sends it buffer_s earlier
        try:
            tp, td = float(meta["tp"]), float(meta["td"])
        except (KeyError, TypeError, ValueError):
            return None
        return (tp + time.monotonic() - meta_t - self.player.buffer_s, td) if td > 0 else None

    def shown_meta(self, meta):
        """(meta, received at) of what is heard now: the old track or source until the new one reaches the speaker."""
        prev, prev_t = getattr(self, "prev_meta", ({}, 0))
        if prev.get("np") and time.monotonic() < getattr(self, "np_heard_at", 0):
            return prev, prev_t
        return meta, getattr(self, "meta_t", 0)

    def heard_track(self, meta, meta_t):
        """(track name, (position, length) or None) as heard here."""
        cur = self._heard(meta, meta_t)
        if self.state != "playing" or not cur:
            return str(meta.get("np") or ""), None
        return str(meta.get("np") or ""), (max(0.0, min(cur[1], cur[0])), cur[1])

    def live_text(self, meta):
        """Moving text for a live station (stream or line input), "" for files or when not playing."""
        np_ = str(meta.get("np") or "")
        if self.state != "playing" or not (np_ == "Live streaming" or np_.startswith("Live streaming - ")):
            return ""
        sn = str(meta.get("sn") or "").strip()[:64]
        title = np_[len("Live streaming - "):].strip()
        return (f"LIVE STREAMING: {sn}" if sn else "LIVE STREAMING") + (f" - {title}" if title else "")

    def ask_lyrics(self, text, timeout=20):
        """The station's lyrics reply for this track, over our listening link; None when it sends none."""
        link = self.link
        if not link or self.state != "playing" or not self.meta.get("ly") or link.status != RNS.Link.ACTIVE                 or self.lora:
            return None
        box, done = [], threading.Event()
        link.request("lyrics", str(text)[:200], response_callback=lambda r: (box.append(r.response), done.set()),
                     failed_callback=lambda r: done.set(), timeout=timeout)
        done.wait(timeout + 1)
        return box[0] if box and isinstance(box[0], dict) else None

    def picture(self, h):
        """A logo / cover the station sent, by hash: from memory or disk, else asked once in the background (None now)."""
        return self._picture(h, "cover", ".pic", 60, 400)

    def picture_hd(self, h):
        """The big version (zoom window) of a picture, by the small one's hash: asked every few s until it comes
        (the station makes it when asked), None until then."""
        return self._picture(h, "cover_hd", ".hd", 4, 60)

    def _picture(self, h, req, ext, again, keep):
        if not isinstance(h, str) or not 8 <= len(h) <= 16 or not all(c in "0123456789abcdef" for c in h):
            return None
        key = h if req == "cover" else "hd:" + h
        d = self._pics.get(key)
        if d is not None:
            return d
        path = os.path.join(self.cover_dir, h + ext) if self.cover_dir else None
        if path and os.path.isfile(path):
            try:
                with open(path, "rb") as f:
                    d = mp.unpackb(f.read())
                if isinstance(d, dict) and "f" in d:
                    self._keep_pic(key, d)
                    return d
            except Exception:
                pass
        busy = self.__dict__.setdefault("_pic_busy", set())
        if key in busy or time.time() - self._pic_wait.get(key, 0) < again or self.lora:  # LoRa: no room for pictures
            return None  # one request at a time: an HD answer can take a while on a slow path
        link = self.link
        if not link or link.status != RNS.Link.ACTIVE:
            return None
        self._pic_wait[key] = time.time()
        busy.add(key)

        def failed(r=None):
            busy.discard(key)

        def got(r):
            busy.discard(key)
            d = r.response
            if not isinstance(d, dict) or "f" not in d:
                if req == "cover_hd":  # still being made: asked again 1 s from now
                    self._pic_wait[key] = time.time() - again + 1
                return
            import covers
            try:
                if req == "cover" and covers.pic_hash(d) != h:
                    return
            except (KeyError, TypeError):
                return
            self._keep_pic(key, d)
            if path:
                try:
                    os.makedirs(self.cover_dir, exist_ok=True)
                    with open(path, "wb") as f:
                        f.write(mp.packb(d))
                    old = sorted((e for e in os.scandir(self.cover_dir) if e.name.endswith(ext)),
                                 key=lambda e: e.stat().st_mtime)
                    for e in old[:-keep]:  # the last ones are kept
                        os.remove(e.path)
                except OSError:
                    pass
        try:
            link.request(req, h, response_callback=got, failed_callback=failed, timeout=60)
        except Exception:
            busy.discard(key)
        return None

    def _keep_pic(self, h, d):
        self._pics[h] = d
        self._pic_wait.pop(h, None)
        while len(self._pics) > 40:
            self._pics.pop(next(iter(self._pics)))

    def picture_id(self, h):
        """The hash when the picture is here, else None (and it is asked for)."""
        return h if self.picture(h) is not None else None

    def vote(self, track, v, timeout=15, by=None, nm=""):
        """Like (1), dislike (-1) or take back (0) the track heard now; the station's reply, or {"err": ...}.
        by / nm: a relay passing on the vote of one of its listeners (identity hash hex, name)."""
        link = self.link
        if not link or self.state != "playing" or link.status != RNS.Link.ACTIVE:
            return {"err": "not listening"}
        box, done = [], threading.Event()
        data = {"t": str(track)[:112], "v": int(v)}
        if by:
            data.update(by=by, nm=str(nm or "")[:32])
        link.request("vote", data,
                     response_callback=lambda r: (box.append(r.response), done.set()),
                     failed_callback=lambda r: done.set(), timeout=timeout)
        done.wait(timeout + 1)
        r = _reply(box[0]) if box and isinstance(box[0], dict) else {"err": "no answer (station older than 1.0?)"}
        if "lk" in r and not by:
            with self._lock:
                self.voted = (str(track)[:112], r.get("my", 0), r["lk"], time.monotonic())
        return r

    def _ask(self, path, data, timeout):
        """A request over the listening link; the station's reply dict, or {"err": ...}."""
        link = self.link
        if not link or self.state != "playing" or link.status != RNS.Link.ACTIVE:
            return {"err": "not listening"}
        box, done = [], threading.Event()
        link.request(path, data, response_callback=lambda r: (box.append(r.response), done.set()),
                     failed_callback=lambda r: done.set(), timeout=timeout)
        done.wait(timeout + 1)
        return _reply(box[0]) if box and isinstance(box[0], dict) else {"err": "no answer"}

    def heart(self, on, timeout=15, by=None, nm=""):
        """Heart to the station on (1) / off (0); by / nm: a relay passing it on (None = ask how it is)."""
        cid = self.call_id
        data = {"v": None if on is None else int(bool(on))}
        if by:
            data.update(by=by, nm=str(nm or "")[:32])
        r = self._ask("heart", data, timeout)
        if "hc" in r and not by:
            self.hearted = (cid, int(r.get("mh") or 0), int(r["hc"]), time.monotonic())
        return r

    def comments(self, since, timeout=30):
        """One page of the comments changed after since (0 = the latest ones)."""
        return self._ask("comments", {"since": since or 0}, timeout)

    def page(self, timeout=20):
        """The station's NomadNet page: {"mu": micron text} | {"off": 1} | {"wait": 1} (relay, ask again) | {"err"}.
        Over the listening link; a station without that request: from its NomadNet node (same identity)."""
        r = self._ask("page", {}, timeout)
        if r.get("err") == "no answer":
            r = self.page_node()
        if "mu" in r:
            return dict(r, mu=r["mu"][:32768]) if isinstance(r["mu"], str) else {"err": "bad page"}
        return {k: r[k] for k in ("off", "wait", "err") if k in r} or {"err": "no answer"}

    def page_node(self, timeout=30):
        """The page asked to the station's own NomadNet node, as NomadNet does: {"off": 1} when it has none."""
        link = self.link
        ident = getattr(getattr(link, "destination", None), "identity", None)
        if ident is None:
            return {"err": "not listening"}
        dest = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, "nomadnetwork", "node")
        end = time.time() + timeout
        if not RNS.Transport.has_path(dest.hash):
            RNS.Transport.request_path(dest.hash)
            wait = min(end, time.time() + 15)
            while not RNS.Transport.has_path(dest.hash) and time.time() < wait:
                time.sleep(0.25)
            if not RNS.Transport.has_path(dest.hash):
                return {"off": 1}  # no node on that identity, or not announced
        box, done = [], threading.Event()
        nl = RNS.Link(dest)
        try:
            while nl.status not in (RNS.Link.ACTIVE, RNS.Link.CLOSED) and time.time() < end:
                time.sleep(0.1)
            if nl.status != RNS.Link.ACTIVE:
                return {"err": "the NomadNet node does not answer"}
            nl.request("/page/index.mu", None, response_callback=lambda r: (box.append(r.response), done.set()),
                       failed_callback=lambda r: done.set(), timeout=max(1.0, end - time.time()))
            done.wait(max(0.5, end - time.time()) + 1)
        finally:
            try:
                nl.teardown()
            except Exception:
                pass
        if not box or not isinstance(box[0], (bytes, str)):
            return {"off": 1} if box else {"err": "the NomadNet node does not answer"}
        mu = box[0].decode("utf-8", "replace") if isinstance(box[0], bytes) else box[0] if isinstance(box[0], str) else ""
        return {"mu": mu[:32768], "node": dest.hash.hex()}

    def comment(self, text, track="", timeout=20, by=None, nm=""):
        """Write a comment: on the track the player shows (track) or on the station (track "")."""
        data = {"tx": str(text)[:400], "t": str(track or "")[:112]}
        if by:
            data.update(by=by, nm=str(nm or "")[:32])
        return self._ask("comment", data, timeout)

    def comments_refresh(self):
        """Bring the comment book up to date (a thread of its own); "" or the error."""
        b = self.book
        b.reset(self.call_id or "")
        with b.lock:
            if b.busy:
                return ""
            b.busy = True
        try:
            for _ in range(b.PAGES):
                first = b.cur == 0
                r = self.comments(b.cur)
                if "err" in r:
                    b.err = plain(r["err"], 80)
                    return b.err
                if "c" not in r:
                    b.err = "comments off" if r.get("off") else "no comments here"
                    return b.err
                b.err = ""
                if not b.merge(r, first):
                    break
            b.at = time.monotonic()
            return ""
        finally:
            b.busy = False

    def snapshot(self):
        el = time.time() - self.started if self.started and self.state == "playing" else 0
        p = self.player
        with self._lock:
            cid, name, meta = self.call_id or "", self.station_name, self.meta
        shown, shown_t = self.shown_meta(meta)
        track, prog = self.heard_track(shown, shown_t)
        np_ = str(shown.get("np") or "")[:112]
        lk, my = shown.get("lk"), shown.get("my", 0)
        voted = getattr(self, "voted", None)
        if voted and voted[0] == np_ and lk is not None and voted[3] > shown_t:  # our vote, newer than this meta
            my, lk = voted[1], voted[2]
        live = self.meta
        hc, mh, cn = live.get("hc"), live.get("mh", 0), live.get("cn")
        hearted = self.hearted
        if hearted and hearted[0] == cid and hc is not None and hearted[3] > getattr(self, "meta_t", 0):
            mh, hc = hearted[1], hearted[2]
        return {
            "hc": hc if isinstance(hc, int) else None, "mh": int(mh or 0),
            "cn": cn if isinstance(cn, (int, float)) else None,
            "vote_np": (np_ or "-") if isinstance(lk, list) and len(lk) == 2 else "", "lk": lk, "my": my,
            "lg": shown.get("lg") or meta.get("lg"), "cv": shown.get("cv"),
            "state": self.state, "message": self.message, "call_id": cid,
            "name": name, "listeners": meta.get("l"), "slots": meta.get("s") or 0, "track": no_onair(track), "show": str(meta.get("t") or "")[:48], "chat": station_room(meta), "progress": prog,
            "live": self.live_text(shown), "v": str(meta.get("v") or "")[:16], "info": info_text(shown),
            "q": str(meta.get("q") or "")[:24], "ms": meta.get("ms"), "kb": meta.get("kb"),  # what this client gets (0.7 stations)
            "time": el, "kbps": self.bytes * 8 / el / 1000 if el > 1 else 0,
            "buffer_s": p.buffer_s, "player": p.state, "underruns": p.underruns, "concealed": self.concealed, "card_gaps": p.card_gaps, "overflows": p.overflows, "levels": p.levels,
            "hops": (RNS.Transport.hops_to(self.link.destination.hash)
                     if self.link and RNS.Transport.has_path(self.link.destination.hash) else None),
        }


def lock_storage(storage):
    """Only one client per storage folder: returns the lock (keep it open) or None if another client has it."""
    os.makedirs(storage, exist_ok=True)
    f = open(os.path.join(storage, "client.lock"), "a+")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


ALREADY_OPEN = "radio-lxst client is already open (one client at a time for the same storage folder)"


def load_identity(path):
    if os.path.isfile(path):
        return RNS.Identity.from_file(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)  # a bare file name too
    ident = RNS.Identity()
    ident.to_file(path)
    return ident


SCAN_START_S = 15  # a station that does not start playing in this time is skipped


class Scan:
    """Terminal player scan: every station in turn, by name, sec seconds of real listening each."""

    def __init__(self, directory, sec):
        self.dir, self.sec = directory, sec
        self.since, self.heard = time.time(), None
        self.retry_at = 0.0

    def pick(self, cur, wait=60):
        t = time.time()
        while True:
            self.dir.poll((cur,))
            on = sorted((s for s in list(self.dir.stations.values()) if official_version(s.version)),
                        key=lambda s: ((s.name or "").lower(), s.call_id))
            others = [s for s in on if s.call_id != cur]
            if others or time.time() - t > wait:
                break
            time.sleep(1)
        self.since, self.heard = time.time(), None
        if not others:
            return None
        ids = [s.call_id for s in on]
        return (on[(ids.index(cur) + 1) % len(on)] if cur in ids else others[0]).call_id

    def tick(self, snap, cur):
        """The next Call ID when it is time to move on, else None."""
        self.dir.poll((cur,))
        now = time.time()
        if snap["state"] == "playing" and snap["listeners"] is not None and snap["call_id"]:
            st = self.dir.stations.get(snap["call_id"])  # the one playing is on air (tuned by Call ID: not heard yet)
            if st is None:
                st = self.dir.stations[snap["call_id"]] = Station(snap["call_id"], snap["name"])
            st.name, st.heard, st.on_air = snap["name"] or st.name, now, True
            st.version = snap["v"] or st.version
            st.set_air(True)
        if snap["state"] == "playing" and snap["player"] == "playing":
            if self.heard is None:
                self.heard = now
            if now - self.heard < self.sec:
                return None
        elif snap["state"] not in ("failed", "ended") and (self.heard is not None or now - self.since <= SCAN_START_S):
            return None
        nxt = self.pick(cur, wait=0)
        if nxt:
            return nxt
        # no other station: stay; a station that dropped is called again every SCAN_START_S
        playing = snap["state"] == "playing" and snap["player"] == "playing"
        self.since, self.heard = now, now if playing else None
        if not playing and now >= self.retry_at:
            self.retry_at = now + SCAN_START_S
            return cur
        return None


def main():
    import launch
    launch.std_replace()
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Listen to a radio-lxst station")
    ap.add_argument("call_id", nargs="?", help="station Call ID (identity hash)")
    ap.add_argument("--list", type=int, metavar="SEC", help="listen for station announces for SEC seconds")
    ap.add_argument("--quality", choices=list(PROFILES), default="SHQ")
    ap.add_argument("--buffer", type=float, default=3.0, help="seconds of audio buffered before playing")
    ap.add_argument("--volume", type=float, default=0.0, help="dB")
    ap.add_argument("--leveler", action="store_true", help=f"bring every station to {LEVEL_TARGET:g} LUFS")
    ap.add_argument("--device", default=None, help="output device (part of its name)")
    ap.add_argument("--identity", default=os.path.join(here, "storage", "client_identity"))
    ap.add_argument("--reconnect", action="store_true",
                    help=f"if the station hangs up, try {len(HANGUP_WAITS)} times before calling it offline")
    ap.add_argument("--nick", default="", help="your name shown by the station (default Radio-LXST Client #xxxx)")
    ap.add_argument("--cmd", default=None, help="send a command to the station (help, info, status, link, "
                                                 "subscribe, unsubscribe) and print the reply")
    ap.add_argument("--scan", type=int, metavar="SEC", default=0,
                    help="every station in turn, SEC seconds each (from the Call ID, or the first by name)")
    ap.add_argument("--rnsconfig", default=None)
    a = ap.parse_args()
    lock = lock_storage(os.path.join(here, "storage"))
    if lock is None:
        sys.exit(ALREADY_OPEN)

    RNS.Reticulum(configdir=a.rnsconfig, loglevel=RNS.LOG_NOTICE)
    import rns_watch
    rns_watch.start()
    import update_check
    update_check.watch(__version__, lambda v: RNS.log(f"New version {v} on GitHub: {update_check.REPO_URL}",
                                                      RNS.LOG_NOTICE))
    directory = Directory(os.path.join(here, "storage", "stations.json"))
    if a.cmd and a.call_id:
        import client_lxmf
        ident = load_identity(a.identity)
        client_lxmf.ensure_stamp(ident)
        cm = client_lxmf.Commands(ident, os.path.join(here, "storage"), a.nick or default_listener_name(ident),
                                  directory)
        cid = a.call_id.strip().lower()
        n = len(cm.transcript(cid))
        cm.send(cid, a.cmd)
        t = time.time()
        while time.time() - t < client_lxmf.REPLY_WAIT:
            time.sleep(0.5)
            rows = cm.transcript(cid)[n:]
            if any(r["dir"] == "in" for r in rows):
                for r in rows:
                    if r["dir"] == "in":
                        print(r["text"])
                return
            if rows and rows[0]["state"].startswith("failed"):
                sys.exit(f"Command {rows[0]['state']}")
        sys.exit("No reply from the station")
    if a.list or not (a.call_id or a.scan):
        if a.list:
            print(f"Listening for stations for {a.list} s...")
            time.sleep(a.list)
        # their state, asked to each station
        t = time.time()
        for s in directory.stations.values():
            s.checked = 0
        while time.time() - t < 90:
            directory.poll()
            time.sleep(1)
            if not directory._busy and all(s.legacy or s.checked for s in directory.stations.values()
                                           if time.time() - s.heard <= STATUS_WINDOW):
                break
        for s in sorted(directory.stations.values(), key=lambda s: -s.heard):
            print(f"  {s.call_id}  {'ON ' if s.on_air else 'off'}  {s.name}  listeners {s.listeners_text}  "
                  f"{s.now_playing}")
        if not directory.stations:
            print("  no stations heard yet")
        return

    cl = Client(load_identity(a.identity), prefill=a.buffer, device=a.device, nick=a.nick)
    cl.player.volume_db = a.volume
    cl.player.level_on = a.leveler
    cl.reconnect = a.reconnect
    directory.on_heard = cl.station_back
    cl.steady, cl.lora = a.quality == "STEADY", a.quality == "LORA"
    scan = Scan(directory, a.scan) if a.scan > 0 else None
    cid = (a.call_id or "").strip().lower()
    if scan and not cid:
        print("Scan: looking for stations on air...")
        cid = scan.pick("")
        if not cid:
            sys.exit("No station on air heard")
    print(f"Tuning {directory.name_of(cid) or '?'} {cid}" + (f", scan {a.scan} s each" if scan else ""))
    cl.tune(cid, PROFILES[a.quality], directory.name_of(cid))
    try:
        while True:
            time.sleep(2)
            s = cl.snapshot()
            if s["state"] == "playing" and s["track"] and s["track"] != getattr(main, "_track", None):
                main._track = s["track"]
                print(f"\r{' ' * getattr(main, '_w', 0)}\r♪ {s['track']}" + (f"  |  {s['info']}" if s["info"] else ""))
            nxt = scan.tick(s, cl.call_id or cid) if scan else None
            if nxt:
                cid = nxt
                print(f"\nScan: {directory.name_of(cid) or '?'} {cid}")
                cl.tune(cid, PROFILES[a.quality], directory.name_of(cid), "Scan")
                continue
            lu, pk = cl.player.out_db, cl.player.out_peak(2.0)
            out = (f"OUT {lu:5.1f} LUFS" if lu is not None else "OUT    -- LUFS") + \
                  (f" pk {pk:5.1f} dBFS" if pk is not None else " pk    -- dBFS")
            msg = f" {s['message'][:20]}" if s["message"] else ""
            line = (f"{s['state']}{msg}  buf {s['buffer_s']:.1f}s  {s['kbps']:.1f} kbit/s  {out}  drops {s['underruns']}"
                    + (f" lost {s['concealed']}" if s["concealed"] else "")
                    + (f" card {s['card_gaps']}" if s["card_gaps"] else ""))
            print(f"\r{line:<{max(len(line), getattr(main, '_w', 0))}}", end="", flush=True)  # blanks clear a longer old line
            main._w = len(line)
            if s["state"] in ("failed", "ended") and not scan:  # a scan moves on to the next station
                print()
                break
    except KeyboardInterrupt:
        print()
    cl.hangup()


if __name__ == "__main__":
    main()
