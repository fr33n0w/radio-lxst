"""Radio Relay engine: listens to a radio-lxst station like a player and puts it on air again as a station of its own.
The audio is decoded and coded again by the station engine: its listeners pick their quality as on any station.
When the origin goes off air the relay goes off air too, and back on when the origin plays again."""
import threading
import time
from collections import deque

import numpy as np
import RNS

import radio_lxst as rl

PREFIX = "RELAY"
OWN_MAX = 16          # the part of the name chosen by whoever runs the relay
NAME_MAX = 48         # a station name as announced
PREFILL_S = 3.0       # audio held before the relay plays: the origin's jitter stays here
EXTRA_S = 3.0         # more than prefill + this: the oldest frames go (the two clocks drift apart)
OFF_AFTER_S = 4.0     # origin silent this long: the relay goes off air
RETUNE_S = 60.0       # origin gone for good: try it again this often
RETUNE_REFUSED_S = 300.0  # the origin said no relays: asked again this often (its owner may allow them)


def own_part(text):
    """The part of the name the relay owner chooses: short, no colon, no (RELAY)."""
    t = " ".join(str(text or "").replace(":", " ").replace("(RELAY)", " ").split())
    return "" if t.lower() == "radio-lxst" else t[:OWN_MAX]


def full_name(own, origin):
    """<own>: <origin name> (RELAY); the origin name is the one it announces, never changed here."""
    tail = f" ({PREFIX})"
    origin = (origin or "?")[:NAME_MAX - len(tail)]  # cut only if the origin uses the whole name length
    own = own_part(own)[:max(0, NAME_MAX - len(origin) - len(tail) - 2)].strip()
    return f"{own}: {origin}{tail}" if own else origin + tail


class _Out(deque):
    """The frames the station takes: running dry starts a new prefill."""

    def __init__(self, feed):
        super().__init__()
        self.feed = feed

    def popleft(self):
        try:
            return super().popleft()
        except IndexError:
            self.feed.flowing = False
            raise


class _Feed:
    """Stands in for the player's sound card: decoded audio -> station frames, with a prefill."""

    def __init__(self):
        self.lock = threading.Lock()
        self.out = _Out(self)
        self.hold = deque()
        self.rest = np.zeros((0, 2), dtype=np.float32)
        self.flowing = False
        self.dropped = 0

    @property
    def buffer_s(self):
        return (len(self.out) + len(self.hold)) * rl.FRAME_MS / 1000

    def start(self):
        pass

    def stop(self):
        with self.lock:
            self.out.clear()
            self.hold.clear()
            self.rest = np.zeros((0, 2), dtype=np.float32)
            self.flowing = False

    def trim(self):
        """Back to the prefill: what piled up while the relay was not playing goes."""
        with self.lock:
            keep = int(PREFILL_S * 1000 / rl.FRAME_MS)
            while len(self.out) > keep:
                self.out.popleft()

    def push(self, pcm):
        x = np.asarray(pcm, dtype=np.float32)
        if x.ndim == 1:
            x = x[:, None]
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        n = rl.FRAME_SAMPLES
        with self.lock:
            x = np.concatenate([self.rest, x[:, :2]])
            while len(x) >= n:
                f = (np.clip(x[:n], -1.0, 1.0) * 32767).astype(np.int16).tobytes()
                x = x[n:]
                (self.out if self.flowing else self.hold).append(f)
            self.rest = x
            per_s = 1000 / rl.FRAME_MS
            if not self.flowing and len(self.hold) >= PREFILL_S * per_s:
                self.out.extend(self.hold)
                self.hold.clear()
                self.flowing = True
            while len(self.out) > (PREFILL_S + EXTRA_S) * per_s:
                self.out.popleft()
                self.dropped += 1


class RelaySource:
    """What the station plays: the origin's audio and what it says is on air."""

    url = folder = None
    relay = True

    def __init__(self, relay):
        self.r = relay
        self.frames = relay.feed.out
        self.state = "playing"
        self.on_track = None

    @property
    def stream_name(self):
        return self.r.origin_name

    @property
    def stream_title(self):
        return self.r.track()[0]

    @property
    def now_playing(self):
        return self.r.track()[0]

    def live_text(self):
        return f"RELAY OF: {self.r.origin_name or self.r.call_id}"

    def track_progress(self, clamp=True):
        return self.r.track()[1]

    def skip(self):
        pass

    def stop(self):
        pass  # the link to the origin stays: the relay decides when to hang up


class Relay:
    """The link to the origin station and the on/off of the relay that follows it."""

    def __init__(self, station, identity, call_id):
        import radio_client as rc
        self.st = station
        self.call_id = call_id.strip().lower()
        self.feed = _Feed()
        self.client = rc.Client(identity, nick=f"Radio Relay {identity.hash.hex()[:4]}")
        self.client.player = self.feed
        self.client.reconnect = True
        self.client.relay = True  # told to the origin: it may not allow relays
        self.client.set_quality("SHQ")
        self.origin_name = station.s.get("relay_origin_name", "")
        self.want = False       # the owner wants it on air (onair); stop = off until onair again
        self.self_off = False   # off air because the origin went: back on by itself
        self.last_tune = 0.0
        self.silent_since = None
        self.trimmed = False
        self.running = True
        threading.Thread(target=self._loop, daemon=True).start()

    # what is on air at the origin, as heard here now
    def track(self):
        c = self.client
        meta, t = c.shown_meta(c.meta)
        name, prog = c.heard_track(meta, t)
        return name, prog

    def picture(self, h):
        return self.client.picture(h)

    def picture_id(self, h):
        return self.client.picture_id(h)

    def picture_hd(self, h):
        return self.client.picture_hd(h)

    # the origin's comments, kept here up to date: the relay's listeners read them from this copy
    def cm_newest(self):
        b = self.client.book
        return b.cur if b.cid == self.call_id else 0.0

    def cm_since(self, ts):
        b = self.client.book
        if b.cid != self.call_id:
            return {"c": [], "more": False, "cn": 0.0}
        return b.since(ts)

    def cm_poke(self):
        """Fetch what changed now (a listener's comment just passed on)."""
        self._cm_t = 0.0
        self._cm_step(force=True)

    def _cm_step(self, force=False):
        c = self.client
        if c.state != "playing" or c.book.busy or (not force and time.monotonic() - getattr(self, "_cm_t", 0.0) < 3):
            return
        cn = self.heard_meta().get("cn")
        if not force and not (isinstance(cn, (int, float)) and (c.book.cid != self.call_id or cn > c.book.cur)):
            return
        self._cm_t = time.monotonic()
        threading.Thread(target=c.comments_refresh, daemon=True).start()

    # the origin's NomadNet page, kept here a minute: asked in the background, never while a listener waits
    def page(self):
        now = time.monotonic()
        got = getattr(self, "_page", None)  # (call_id, when, reply)
        mine = got is not None and got[0] == self.call_id
        if mine and now - got[1] < 60:
            return got[2]
        if not getattr(self, "_page_busy", False):
            self._page_busy = True
            threading.Thread(target=self._page_fetch, daemon=True).start()
        return got[2] if mine else {"wait": 1}

    def _page_fetch(self):
        try:
            r = self.client.page()
            if "mu" in r or "off" in r:
                self._page = (self.call_id, time.monotonic(), r)
        finally:
            self._page_busy = False

    def heard_meta(self):
        """The origin's meta for what is heard here now (likes, track key)."""
        c = self.client
        return c.shown_meta(c.meta)[0] or {}

    def playing(self):
        c = self.client
        return c.state == "playing" and time.time() - c.last_audio < OFF_AFTER_S

    def ready(self):
        return self.playing() and self.feed.flowing

    def origin_state(self):
        c = self.client
        if self.ready():
            return "playing"
        if c.state == "playing":
            return "buffering"
        return " ".join(x for x in (c.state, c.message) if x) or "idle"

    def tune(self):
        self.last_tune = time.time()
        self.client.tune(self.call_id, why="relay")

    def set_origin(self, call_id):
        self.call_id = call_id.strip().lower()
        self.origin_name = ""
        self.feed.stop()
        if self.want:
            self.tune()

    def source(self):
        self.feed.trim()
        return RelaySource(self)

    def name(self):
        return full_name(self.st.s.get("name"), self.origin_name)

    def _loop(self):
        prev_on = False
        while self.running:
            time.sleep(1)
            try:
                prev_on = self._step(prev_on)
            except Exception as e:
                RNS.log(f"Relay: {e}", RNS.LOG_ERROR)

    def _step(self, prev_on):
        r, c = self.st.radio, self.client
        if r is None:
            return prev_on
        self._cm_step()
        n = str(c.meta.get("n") or "").strip()[:NAME_MAX] if c.state == "playing" else ""
        if n and n != self.origin_name:
            self.origin_name = n
            self.st.set(relay_origin_name=n)
            if r.name != self.name():
                r.name = self.name()
                RNS.log(f"Relay name: {r.name}", RNS.LOG_NOTICE)
        on = r.on_air or r.pending_source is not None
        if r.on_air and isinstance(r.source, RelaySource) != self.trimmed:
            self.trimmed = not self.trimmed
            if self.trimmed:
                self.feed.trim()  # on air after the stamps: no audio piled up while waiting
        if prev_on and not on and not self.self_off:
            self.want = False  # stopped by the owner
            c.hangup()
            RNS.log("Relay stopped: the origin link is closed until onair", RNS.LOG_NOTICE)
            return False
        if not self.want:
            return on
        refused = c.state == "failed" and c.message == "station relay not allowed"
        if c.state in ("idle", "failed", "ended") and time.time() - self.last_tune > (RETUNE_REFUSED_S if refused else RETUNE_S):
            if refused:
                RNS.log("Origin does not allow relays: asking again in 5 minutes", RNS.LOG_NOTICE)
            self.tune()
        if on and r.source is not None and not self.playing():
            self.silent_since = self.silent_since or time.time()
            if time.time() - self.silent_since >= OFF_AFTER_S:
                self.self_off = True
                r.stop()
                r.going_off()
                if c.message == "station relay not allowed":
                    RNS.log(f"Origin {self.origin_name or self.call_id} does not allow relays: relay off air",
                            RNS.LOG_NOTICE)
                else:
                    RNS.log(f"Origin {self.origin_name or self.call_id} is off air: relay off air, "
                            "back on when it plays again", RNS.LOG_NOTICE)
                return False
        else:
            self.silent_since = None
        if not on and self.ready():
            with self.st.lock:
                out = self.st.go_on_air()
            self.self_off = False
            RNS.log(f"Origin {self.origin_name or self.call_id} plays: relay {out}", RNS.LOG_NOTICE)
            return True
        return on

    def status_lines(self):
        r = self.st.radio
        on = bool(r and r.on_air)
        n = sum(1 for l in r.listeners.values() if l.state == "listening") if r else 0
        return [f"relay {'on air' if on else 'waiting for the origin' if self.want else 'off air'}"
                f"  as {self.name()}",
                f"origin {self.call_id}  {self.origin_name or '(name not heard yet)'}  {self.origin_state()}",
                f"origin track {self.track()[0] or '-'}",
                f"listeners {n}" + (f"/{r.slots}" if r and r.slots else "")
                + f"  buffer {self.feed.buffer_s:.1f} s  dropped {self.feed.dropped}"]

    def stop(self):
        self.running = False
        self.client.hangup()
