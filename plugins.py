"""Plugins: .py files in the plugins folder next to the settings.

A plugin file sets NAME, KIND and optionally PARAMS, WHERE, ABOUT, then the functions of its kind:
  dsp      process(block, rate, p) -> block   block: float32 (n, 2), may go above 1.0 (the limiter comes after)
  vis      draw(img, a, p)                    player only: img = uint8 (h, w, 3), what was drawn last time;
                                             a.bands (32, 0..1, low to high), a.wave (512, -1..1), a.level (0..1),
                                             a.bass (0..1), a.beat (True on a kick), a.t (s), a.block, a.rate,
                                             a.track, a.station, a.cover (uint8 (h, w, 3) or None)
  general  event(name, info, p)               on_air, off_air, track, station (player), in a thread of its own
  art      logo(name, px, p), cover(info, px, p) -> uint8 (px, px, 3)   station only, one at a time: the logo when
                                             the station has no picture, the cover of a track without its own
                                             (instead of default cover and grey record), None = the usual one; info: station, title,
                                             folder, path ("" with hidden titles), id (the track's name, always); draw_text(img, text, ...)
                                             and text_box(img, text, ...) (where it goes) given; optional
                                             fill(info, p) -> "track" | "folder" | None: the cover drawn is saved
Optional for every kind: init(rate, p) once loaded or when a param changes.
Every plugin can call radio_now(): {"on_air", "station", "track", ...} (station: "jingle", "jingle_folder", "source",
"duration", "artist", "title", "composer", "al", "yr", "gn" too, the ones known); {} when unknown.
PARAMS: {"key": (min, max, default, "unit")} a slider, {"key": True/False} a check box,
{"key": ["choice", "other"]} a list (the first is the default). p is a dict of the values now.
"""
import importlib.util
import os
import queue
import sys
import threading
import time
import traceback

import numpy as np

KINDS = ("dsp", "vis", "general", "art")
ART_SLOW_S = 10  # one picture slower than this: the art plugin goes off
SLOW_SHARE = 0.5   # a dsp plugin over this share of the frame time ...
SLOW_FRAMES = 20   # ... this many frames in a row is turned off
STALL_X = 4        # one frame over this many times its length: off at once
EVENT_POLL_S = 1.0
WATCH_S = 1.0  # folder checked for saved files this often
VIS_BUDGET_MS = 40  # a visualizer slower than this ...
VIS_SLOW = 50       # ... this many pictures in a row is turned off


def default_folder(settings_file):
    return os.path.join(os.path.dirname(os.path.abspath(settings_file)), "plugins")


class Plugin:
    def __init__(self, path):
        self.path = path
        self.file = os.path.basename(path)
        self.name = os.path.splitext(self.file)[0]
        self.kind = ""
        self.where = ("station", "player")
        self.about = ""
        self.spec = {}
        self.values = {}
        self.on = False
        self.mod = None
        self.error = ""
        self.ms = 0.0
        self.slow = 0
        self.gpu = False  # a SHADER visualizer: drawn by the graphics card only
        self.place = "any"  # a visualizer with PLACE = "display": only in the player's display, never a window

    def state(self):
        return {"file": self.file, "name": self.name, "kind": self.kind, "on": self.on, "error": self.error,
                "ms": round(self.ms, 2), "about": self.about, "params": self.values, "gpu": self.gpu, "place": self.place,
                "spec": {k: _spec_json(v) for k, v in self.spec.items()}}


TEXT_MAX = 400  # longest text setting


def _spec_json(v):
    if isinstance(v, bool):
        return {"type": "bool", "default": v}
    if isinstance(v, str):
        return {"type": "text", "default": v}
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, str) for x in v):
        return {"type": "choice", "choices": list(v), "default": v[0]}
    lo, hi, d = (float(x) for x in v[:3])
    return {"type": "number", "min": lo, "max": hi, "default": d, "unit": str(v[3]) if len(v) > 3 else ""}


def _check_spec(spec):
    out = {}
    if not isinstance(spec, dict):
        raise ValueError("PARAMS must be a dict")
    for k, v in spec.items():
        if not isinstance(k, str) or not k:
            raise ValueError("PARAMS keys must be names")
        if isinstance(v, bool):
            out[k] = v
        elif isinstance(v, str):
            out[k] = v[:TEXT_MAX]
        elif isinstance(v, (list, tuple)) and v and all(isinstance(x, str) for x in v):
            out[k] = list(v)
        elif isinstance(v, (list, tuple)) and len(v) in (3, 4) and all(isinstance(x, (int, float)) for x in v[:3]):
            lo, hi, d = (float(x) for x in v[:3])
            if not lo < hi or not lo <= d <= hi:
                raise ValueError(f"PARAMS {k}: min < max and default between them")
            out[k] = (lo, hi, d) + ((str(v[3]),) if len(v) == 4 else ())
        else:
            raise ValueError(f"PARAMS {k}: (min, max, default, unit), True/False, a list of choices or a text")
    return out


def _value(spec, v):
    """A saved or sent value made to fit its PARAMS entry (default when it does not)."""
    if isinstance(spec, bool):
        return bool(v) if isinstance(v, (bool, int)) else spec
    if isinstance(spec, str):
        return str(v)[:TEXT_MAX] if isinstance(v, str) else spec
    if isinstance(spec, list):
        return v if v in spec else spec[0]
    try:
        return max(spec[0], min(spec[1], float(v)))
    except (TypeError, ValueError):
        return spec[2]


def _default(spec):
    return spec if isinstance(spec, (bool, str)) else spec[0] if isinstance(spec, list) else spec[2]


class Host:
    """The plugins of one program (where = "station" or "player"), set from s["plugins"]."""

    def __init__(self, folder, where, rate=48000, log=None):
        self.folder = folder
        self.where = where
        self.rate = rate
        self.log = log or (lambda m: None)
        self.plugins = []          # every file found, in the saved order
        self.chain = []            # dsp plugins on, in order: read by the audio thread
        self.lock = threading.Lock()
        self.cfg = {}
        self.events = queue.Queue(maxsize=200)
        self.now = None            # callable -> {"on_air", "track", "info", "station"}: polled for events
        self._last = None
        self._worker = None
        self.version = 0           # bumped at every change: views redraw
        self.vis = None            # the visualizer on
        self.art_p = None          # the art plugin on
        self.art_now = None        # station: () -> (name, cover info of the track on air or None)
        self.studio = None         # station: station_art.Studio (kept and backup pictures)
        self.ctl = None            # station GUI: line -> reply (the art commands)
        self.audio = Audio(rate)
        self._sig = None
        self._watcher = None

    # ---------- files ----------
    def open(self, folder, s):
        """Folder and saved state, then the files: once at start."""
        self.folder = folder
        self.cfg = s.get("plugins") if isinstance(s.get("plugins"), dict) else {}
        out = self.load()
        if self._watcher is None:
            self._watcher = threading.Thread(target=self._watch, daemon=True, name="plugins-watch")
            self._watcher.start()
        return out

    def _files_sig(self):
        try:
            return tuple(sorted((e.name, e.stat().st_mtime_ns, e.stat().st_size) for e in os.scandir(self.folder)
                                if e.name.endswith(".py") and not e.name.startswith(("_", "."))))
        except OSError:
            return None

    def _watch(self):
        """A file saved, added or removed: read the folder again, no restart."""
        while True:
            time.sleep(WATCH_S)
            sig = self._files_sig()
            if sig != self._sig and self._sig is not None:
                changed = sorted({x[0] for x in set(sig or ()) ^ set(self._sig)})
                time.sleep(0.3)  # let the editor finish writing
                try:
                    self.load()
                    self.log("Plugins reloaded: " + ", ".join(changed))
                except BaseException as e:
                    self.log(f"Plugins reload: {e}")
                sig = self._files_sig()
            self._sig = sig

    def load(self):
        """(Re)read the folder: new files, changed files, gone files."""
        self._sig = self._files_sig()
        found = []
        if os.path.isdir(self.folder):
            for f in sorted(os.listdir(self.folder), key=str.lower):
                if f.endswith(".py") and not f.startswith(("_", ".")):
                    found.append(os.path.join(self.folder, f))
        old = {p.file: p for p in self.plugins}
        out = []
        for path in found:
            p = Plugin(path)
            prev = old.get(p.file)
            self._import(p)
            if prev and prev.error == "" and p.error == "":
                p.values.update({k: v for k, v in prev.values.items() if k in p.spec})
            out.append(p)
        if self.where not in ("station", "player"):
            out = []
        with self.lock:
            self.plugins = [p for p in out if not p.kind or self.where in p.where]
        self.configure({"plugins": self.cfg}, log=False)
        return self.plugins

    def _import(self, p):
        try:
            name = "rlx_plugin_" + "".join(c if c.isalnum() else "_" for c in p.name)
            spec = importlib.util.spec_from_file_location(name, p.path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules.pop(name, None)
            spec.loader.exec_module(mod)
            kind = getattr(mod, "KIND", "")
            if kind not in KINDS:
                raise ValueError(f"KIND must be one of {', '.join(KINDS)}")
            need = {"dsp": "process", "vis": "draw", "general": "event", "art": "logo"}[kind]
            gpu = kind == "vis" and isinstance(getattr(mod, "SHADER", None), str)
            if kind == "art":
                if not callable(getattr(mod, "logo", None)) and not callable(getattr(mod, "cover", None)):
                    raise ValueError("an art plugin needs logo() or cover()")
            elif not gpu and not callable(getattr(mod, need, None)):
                raise ValueError(f"a {kind} plugin needs {need}()" + (" or SHADER" if kind == "vis" else ""))
            p.gpu = gpu
            p.place = "display" if kind == "vis" and getattr(mod, "PLACE", "") == "display" and not gpu else "any"
            where = getattr(mod, "WHERE", ("station", "player"))
            where = (where,) if isinstance(where, str) else tuple(where)
            if kind == "vis":
                where = ("player",)
            if kind == "art":
                where = ("station",)
                import covers  # only here: the player never loads one
                mod.draw_text, mod.text_box = covers.draw_text, covers.text_box
            p.kind, p.where, p.mod = kind, where, mod
            mod.radio_now = self.radio_now
            p.name = str(getattr(mod, "NAME", p.name))[:40] or p.name
            p.about = str(getattr(mod, "ABOUT", ""))[:300]
            p.spec = _check_spec(getattr(mod, "PARAMS", {}) or {})
            p.values = {k: _default(v) for k, v in p.spec.items()}
        except BaseException as e:  # sys.exit() in a plugin too: off, the radio goes on
            p.mod, p.error = None, _short(e, p.path)
            self.log(f"Plugin {p.file}: {p.error}")

    # ---------- settings ----------
    def configure(self, s, log=True):
        """s["plugins"] = {"order": [files], "on": {file: bool}, "params": {file: {key: value}}}."""
        cfg = s.get("plugins") if isinstance(s.get("plugins"), dict) else {}
        self.cfg = cfg
        order = [f for f in cfg.get("order") or [] if isinstance(f, str)]
        on = cfg.get("on") or {}
        params = cfg.get("params") or {}
        with self.lock:
            rank = {f: i for i, f in enumerate(order)}
            self.plugins.sort(key=lambda p: (rank.get(p.file, len(rank)), p.file.lower()))
            for p in self.plugins:
                want = bool(on.get(p.file)) and p.mod is not None
                vals = params.get(p.file) or {}
                new = {k: _value(sp, vals.get(k, p.values.get(k, _default(sp)))) for k, sp in p.spec.items()}
                changed = new != p.values or (want and not p.on)
                p.values = new
                if want and changed:
                    p.error = ""  # an old error must not keep it off: a new try
                    self._init(p)
                    if p.error:
                        want = False
                p.on = want
                if want:
                    p.error = ""
                    p.slow = 0
            self.chain = [p for p in self.plugins if p.on and p.kind == "dsp"]
            self.vis = next((p for p in self.plugins if p.on and p.kind == "vis"), None)
            self.art_p = next((p for p in self.plugins if p.on and p.kind == "art"), None)
            self.version += 1
        self._start_worker()

    def save_to(self, s):
        """The state now into s["plugins"] (what configure reads back)."""
        s["plugins"] = {"order": [p.file for p in self.plugins], "on": {p.file: True for p in self.plugins if p.on},
                        "params": {p.file: dict(p.values) for p in self.plugins if p.values}}
        self.cfg = s["plugins"]
        return s["plugins"]

    def radio_now(self):
        """What plugins may read about the radio now ({} when unknown)."""
        try:
            return dict(self.now()) if self.now else {}
        except Exception:
            return {}

    def _init(self, p):
        f = getattr(p.mod, "init", None)
        if callable(f):
            try:
                f(self.rate, dict(p.values))
            except BaseException as e:
                p.error = _short(e, p.path)
                self.log(f"Plugin {p.name} off: {p.error}")

    def state(self):
        with self.lock:
            return [p.state() for p in self.plugins]

    def find(self, key):
        key = str(key).lower()
        for p in self.plugins:
            if key in (p.file.lower(), p.name.lower(), os.path.splitext(p.file)[0].lower()):
                return p
        return None

    def set_on(self, s, key, on):
        p = self.find(key)
        if not p:
            return None
        cfg = self.save_to(s)
        cfg["on"][p.file] = bool(on)
        if not on:
            cfg["on"].pop(p.file, None)
        elif p.kind in ("vis", "art"):  # one visualizer, one art at a time
            for q in self.plugins:
                if q.kind == p.kind and q is not p:
                    cfg["on"].pop(q.file, None)
        self.configure(s)
        return p

    def set_param(self, s, key, name, value):
        p = self.find(key)
        return self.set_params(s, key, {name: value}) if p and name in p.spec else None

    def set_params(self, s, key, values):
        """Many settings of a plugin in one go (one new picture on air, not one for each)."""
        p = self.find(key)
        if not p:
            return None
        new = self.draft(p, values)
        cfg = self.save_to(s)
        cfg["params"].setdefault(p.file, {}).update(new)
        self.configure(s)
        return p

    @staticmethod
    def draft(p, values):
        """All the settings of p with values (a dict, checked) in place of its own."""
        values = values if isinstance(values, dict) else {}
        return {k: _value(sp, values[k]) if k in values else p.values.get(k, _default(sp)) for k, sp in p.spec.items()}

    def move(self, s, key, step):
        p = self.find(key)
        if not p:
            return None
        cfg = self.save_to(s)
        order = cfg["order"]
        kind = {q.file: q.kind for q in self.plugins}
        same = [f for f in order if kind.get(f) == p.kind]  # the order matters among plugins of one kind
        i = same.index(p.file)
        j = i + (1 if step > 0 else -1)
        if not 0 <= j < len(same):
            return p
        a, b = order.index(same[i]), order.index(same[j])
        order[a], order[b] = order[b], order[a]
        self.configure(s)
        return p

    # ---------- audio ----------
    def process(self, frame):
        """The dsp chain on one frame. A plugin that fails or stays too slow is turned off, the audio goes on."""
        chain = self.chain
        if not chain:
            return frame
        budget = len(frame) / self.rate * 1000 * SLOW_SHARE
        for p in chain:
            t0 = time.perf_counter()
            try:
                out = p.mod.process(frame, self.rate, p.values)
                out = np.asarray(out, dtype=np.float32)
                if out.shape != frame.shape:
                    raise ValueError(f"process() gave {out.shape}, not {frame.shape}")
                if not np.isfinite(out).all():
                    raise ValueError("process() gave NaN or inf")
                frame = out
            except BaseException as e:
                self._off(p, _short(e, p.path))
                continue
            ms = (time.perf_counter() - t0) * 1000
            p.ms = ms if p.ms == 0 else p.ms * 0.9 + ms * 0.1
            p.slow = p.slow + 1 if ms > budget else 0
            if p.slow >= SLOW_FRAMES or ms > budget / SLOW_SHARE * STALL_X:  # way over the frame: the stream stalls
                self._off(p, f"too slow ({p.ms:.0f} ms a frame of {len(frame) / self.rate * 1000:.0f})")
        return frame

    def draw(self, img, frame):
        """The visualizer on now draws one picture from the last audio frame (None = silence). False when none is on."""
        p = self.vis
        if p is None or not callable(getattr(p.mod, "draw", None)):
            return False
        a = self.audio.update(frame)
        self.audio.refresh_now(self.now)
        t0 = time.perf_counter()
        try:
            out = p.mod.draw(img, a, p.values)
            if out is not None and out is not img:
                out = np.asarray(out)
                if out.shape != img.shape:
                    raise ValueError(f"draw() gave {out.shape}, not {img.shape}")
                img[:] = np.clip(out, 0, 255)
        except BaseException as e:
            self._off(p, _short(e, p.path))
            return False
        ms = (time.perf_counter() - t0) * 1000
        p.ms = ms if p.ms == 0 else p.ms * 0.9 + ms * 0.1
        p.slow = p.slow + 1 if ms > VIS_BUDGET_MS else 0
        if p.slow >= VIS_SLOW:
            self._off(p, f"too slow ({p.ms:.0f} ms a picture)")
        return True

    # ---------- art ----------
    def art_sig(self, what):
        """What the pictures depend on (file, its time, settings); None when no art plugin draws this (logo, cover)."""
        p = self.art_p
        if p is None or not callable(getattr(p.mod, what, None)):
            return None
        try:
            mt = os.path.getmtime(p.path)
        except OSError:
            mt = 0
        return p.file, mt, tuple(sorted((k, str(v)) for k, v in p.values.items()))

    def _art_call(self, p, what, arg, px, values=None):
        t0 = time.perf_counter()
        out = getattr(p.mod, what)(arg, px, self.draft(p, values))
        p.ms = (time.perf_counter() - t0) * 1000
        if out is None:  # the plugin leaves this one alone: the usual picture
            return None
        out = np.asarray(out)
        if out.shape != (px, px, 3):
            raise ValueError(f"{what}() gave {out.shape}, not {(px, px, 3)}")
        out = out.astype(np.float32)
        if not np.isfinite(out).all():
            raise ValueError(f"{what}() gave NaN or inf")
        return np.clip(out, 0, 255) / 255.0

    def art_draw(self, what, arg, px):
        """A picture from the art plugin on, float32 (px, px, 3) 0..1; None when there is none or it fails (off)."""
        p = self.art_p
        if p is None or not callable(getattr(p.mod, what, None)):
            return None
        try:
            out = self._art_call(p, what, arg, px)
        except BaseException as e:
            self._off(p, _short(e, p.path))
            return None
        if p.ms > ART_SLOW_S * 1000:
            self._off(p, f"too slow ({p.ms / 1000:.0f} s a picture)")
        return out

    def art_every(self):
        """The art plugin on draws over the station's own pictures too (its setting use_on = Every picture)."""
        p = self.art_p
        return bool(p and p.values.get("use_on") == "Every picture")

    def art_fill(self, info):
        """'track' | 'folder': the cover drawn for info is saved as that one's (plugin fill()); None: not saved."""
        p = self.art_p
        if p is None or not callable(getattr(p.mod, "fill", None)):
            return None
        try:
            out = p.mod.fill(info, self.draft(p, None))
        except Exception:
            return None
        return out if out in ("track", "folder") else None

    @staticmethod
    def art_both(p, values):
        """values for a preview or a picture to keep: logo and cover both drawn, whatever Draw puts on air."""
        sp = p.spec.get("draw")
        return {**(values or {}), "draw": "Logo and covers"} if isinstance(sp, list) and "Logo and covers" in sp else values

    def art_preview(self, key, px=128, effect="original", values=None):
        """Settings window: (logo, cover, error) of an art plugin, on or off, through a display effect; pictures uint8
        or None. The cover of the track on air when the station tells it (art_now), else a made-up one.
        values: settings not applied yet (the draft of the window)."""
        import covers
        p = self.find(key)
        if not p or p.kind != "art" or p.mod is None:
            return None, None, (p.error if p else "") or "not loaded"
        now = self.radio_now()
        station = now.get("station") or "radio-lxst"
        info = None
        if self.art_now:
            try:
                station, info = self.art_now()
            except Exception:
                info = None
        info = info or {"station": station, "title": now.get("track") or "Artist - Title", "folder": "Music",
                        "path": ""}
        out = []
        for what, arg in (("logo", station), ("cover", info)):
            if not callable(getattr(p.mod, what, None)):
                out.append(None)
                continue
            try:
                a = self._art_call(p, what, arg, px, self.art_both(p, values))
                out.append(None if a is None else covers.render([(a, 0)], covers.effect_key(effect) or "original")[0][0])
            except BaseException as e:
                return None, None, _short(e, p.path)
        return out[0], out[1], ""

    def _off(self, p, why):
        p.on, p.error = False, why
        (self.cfg.get("on") or {}).pop(p.file, None)  # stays off when the settings are saved
        with self.lock:
            self.chain = [x for x in self.chain if x is not p]
            if self.vis is p:
                self.vis = None
            if self.art_p is p:
                self.art_p = None
            self.version += 1
        self.log(f"Plugin {p.name} turned off: {why}")

    # ---------- events ----------
    def emit(self, name, info):
        if any(p.on and p.kind == "general" for p in self.plugins):
            try:
                self.events.put_nowait((name, dict(info)))
            except queue.Full:
                pass

    def _start_worker(self):
        if self._worker is None and any(p.on and p.kind == "general" for p in self.plugins):
            self._worker = threading.Thread(target=self._run, daemon=True, name="plugins")
            self._worker.start()

    def _poll(self):
        if not self.now:
            return
        try:
            n = self.now()
        except Exception:
            return
        last, self._last = self._last, n
        if last is None:
            if n.get("on_air"):
                self.emit("on_air", n)
                self.emit("track", n)
            return
        if n.get("on_air") != last.get("on_air"):
            self.emit("on_air" if n.get("on_air") else "off_air", n)
        if n.get("on_air") and (n.get("track"), n.get("station"), n.get("show")) != (last.get("track"), last.get("station"), last.get("show")):
            if n.get("station") != last.get("station") and self.where == "player":
                self.emit("station", n)
            self.emit("track", n)

    def _run(self):
        next_poll = 0.0
        while True:
            if time.monotonic() >= next_poll:
                self._poll()
                next_poll = time.monotonic() + EVENT_POLL_S
            try:
                name, info = self.events.get(timeout=0.25)
            except queue.Empty:
                continue
            for p in list(self.plugins):
                if p.on and p.kind == "general":
                    try:
                        p.mod.event(name, info, p.values)
                    except BaseException as e:
                        self._off(p, _short(e, p.path))


class Audio:
    """What a visualizer gets: levels of the last frame, kept smooth from one picture to the next."""
    BANDS = 32

    def __init__(self, rate):
        self.rate = rate
        self.bands = np.zeros(self.BANDS, np.float32)
        self.wave = np.zeros(512, np.float32)
        self.level = self.bass = 0.0
        self.beat = False
        self.block = np.zeros((0, 2), np.float32)
        self.t0 = time.monotonic()
        self.t = 0.0
        self._avg = 0.0
        self._last_beat = 0.0
        self._n = 2048
        self._seen = None
        self.track = ""     # what is on air ("" = nothing known), for visualizers that show it
        self.station = ""
        self.cover = None   # the track's cover, else the station logo: uint8 (h, w, 3), or None
        self._now_at = 0.0
        f = np.fft.rfftfreq(self._n, 1 / rate)
        edges = np.geomspace(40, min(16000, rate / 2 - 1), self.BANDS + 1)
        self._bins = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            a = max(1, int(np.searchsorted(f, lo)))
            self._bins.append((a, max(a + 1, int(np.searchsorted(f, hi)))))

    def refresh_now(self, now):
        """Track and station from the program, once a second."""
        if now is None or self.t - self._now_at < 1.0 and self._now_at:
            return
        self._now_at = self.t or 0.001
        try:
            n = now() or {}
        except Exception:
            return
        self.track = str(n.get("track") or "") if n.get("on_air", True) else ""
        self.station = str(n.get("station") or "")
        self.cover = n.get("cover")

    def update(self, frame):
        self.t = time.monotonic() - self.t0
        if frame is not None and frame is self._seen:  # drawn again before new audio: same levels, no new beat
            self.beat = False
            return self
        self._seen = frame
        if frame is None or len(frame) < 64:
            self.bands *= 0.85
            self.wave *= 0.5
            self.level *= 0.85
            self.bass *= 0.85
            self.beat = False
            self.block = np.zeros((0, 2), np.float32)
            return self
        x = np.asarray(frame, np.float32)
        self.block = x
        m = x.mean(axis=1) if x.ndim == 2 else x
        seg = m[-1024:]  # the last ~20 ms in one piece, like a scope
        self.wave = np.clip(np.interp(np.linspace(0, len(seg) - 1, len(self.wave)), np.arange(len(seg)), seg), -1, 1)
        seg = m[-self._n:]
        mag = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), self._n)) / (len(seg) / 4)
        db = np.array([20 * np.log10(mag[a:b].max() + 1e-9) for a, b in self._bins], np.float32)
        self.bands = np.maximum(np.clip((db + 60) / 60, 0, 1), self.bands * 0.82)
        self.level = float(min(1.0, np.sqrt(np.mean(m * m)) * 3))
        bass = float(self.bands[:5].mean())
        self.beat = bass > self._avg * 1.3 + 0.05 and bass > 0.35 and self.t - self._last_beat > 0.25
        if self.beat:
            self._last_beat = self.t
        self._avg = self._avg * 0.9 + bass * 0.1
        self.bass = bass
        return self


def _short(e, path):
    tb = traceback.extract_tb(e.__traceback__)
    where = next((f"line {t.lineno}" for t in reversed(tb) if os.path.abspath(t.filename) == os.path.abspath(path)), "")
    return (f"{type(e).__name__}: {e}" + (f" ({where})" if where else ""))[:200]
