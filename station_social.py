# Hearts (a listener likes the station) and comments (on a track or on the station), all time.
# storage/hearts.json: {listener key: [name, time]}
# storage/comments.json: {"seq": last id, "c": [{"i", "ts", "at", "w", "tx", "tn", "k", "by", "x"}]}
#   i id, ts last change (players ask what changed after a ts), at written, w who, tx text,
#   tn the track as players saw it ("" = the station), k track key, by listener key, x 1 = deleted
import json
import os
import re
import threading
import time

HEARTS_FILE = "hearts.json"
COMMENTS_FILE = "comments.json"
SAVE_DELAY = 5
TEXT_MAX = 300
LINES_MAX = 8
KEEP_EACH = 200       # comments kept on the station, and on each track
KEEP_ALL = 3000
GONE_KEEP_S = 7 * 86400  # deleted ones stay this long as a mark: players drop them from what they show
FIRST_PAGE = 100      # a player's first ask: the latest ones
PAGE = 40             # then what changed, this many at a time
WIRE = ("i", "ts", "at", "w", "tx", "tn", "x")

_CTRL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]")


def clean_text(t):
    """One comment: no control characters, at most LINES_MAX lines and TEXT_MAX characters; "" = nothing."""
    t = _CTRL.sub(" ", str(t or "").replace("\r\n", "\n").replace("\r", "\n"))
    lines = [" ".join(x.split()) for x in t.split("\n")]
    out = []
    for x in lines:
        if x or (out and out[-1]):
            out.append(x)
    return "\n".join(out[:LINES_MAX]).strip()[:TEXT_MAX]


class _Store:
    def __init__(self, path, log, what):
        self.path, self.log, self.what = path, log, what
        self.lock = threading.Lock()
        self._dirty = False

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _data(self):
        raise NotImplementedError

    def save(self):
        with self.lock:
            if not self._dirty:
                return
            data, self._dirty = json.dumps(self._data(), ensure_ascii=False), False
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            self.log(f"{self.what} not saved: {e}")

    def _save_loop(self):
        while True:
            time.sleep(SAVE_DELAY)
            self.save()

    def start(self):
        threading.Thread(target=self._save_loop, daemon=True).start()


class Hearts(_Store):
    def __init__(self, storage, log=None):
        super().__init__(os.path.join(storage, HEARTS_FILE), log or (lambda m: None), "Hearts")
        d = self._read()
        self.d = {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 2} if isinstance(d, dict) else {}
        self.start()

    def _data(self):
        return self.d

    def set(self, who, who_name, on):
        """Heart on / off for one listener; returns (total, this listener's)."""
        with self.lock:
            if on:
                self.d[who] = [(who_name or "")[:32], int(time.time())]
            else:
                self.d.pop(who, None)
            self._dirty = True
            return len(self.d), int(who in self.d)

    def count(self):
        with self.lock:
            return len(self.d)

    def mine(self, who):
        with self.lock:
            return int(who in self.d)

    def names(self):
        """[(name, time)], the latest first."""
        with self.lock:
            rows = list(self.d.values())
        return sorted(((n, t) for n, t in rows), key=lambda r: -r[1])

    def clear(self):
        with self.lock:
            self.d, self._dirty = {}, True
        self.save()


class Comments(_Store):
    def __init__(self, storage, log=None):
        super().__init__(os.path.join(storage, COMMENTS_FILE), log or (lambda m: None), "Comments")
        d = self._read() or {}
        self.c = [x for x in d.get("c", []) if isinstance(x, dict) and "i" in x and "ts" in x] \
            if isinstance(d, dict) else []
        self.seq = max([int(d.get("seq", 0)) if isinstance(d, dict) else 0] + [x["i"] for x in self.c])
        self.last_ts = max([0.0] + [x["ts"] for x in self.c])
        self.start()

    def _data(self):
        return {"seq": self.seq, "c": self.c}

    def _stamp(self):
        """A change time after every other: players ask what changed after the last one they have."""
        self.last_ts = round(max(time.time(), self.last_ts + 0.001), 3)
        return self.last_ts

    def newest(self):
        with self.lock:
            return self.last_ts

    def add(self, who, who_name, text, key="", track=""):
        """A comment on the station (key "") or on a track; the record as players get it."""
        with self.lock:
            self.seq += 1
            ts = self._stamp()
            e = {"i": self.seq, "ts": ts, "at": int(ts), "w": (who_name or "")[:32], "tx": text,
                 "tn": (track or "")[:112] if key else "", "k": key, "by": who}
            self.c.append(e)
            self._prune()
            self._dirty = True
            return {k: e[k] for k in WIRE if k in e}

    def _prune(self):
        now = time.time()
        self.c = [x for x in self.c if not x.get("x") or now - x["ts"] < GONE_KEEP_S]
        live = [x for x in self.c if not x.get("x")]
        n_of, drop = {}, set()
        for x in reversed(live):
            n = n_of[x.get("k", "")] = n_of.get(x.get("k", ""), 0) + 1
            if n > KEEP_EACH:
                drop.add(x["i"])
        if len(live) - len(drop) > KEEP_ALL:
            drop |= {x["i"] for x in [y for y in live if y["i"] not in drop][:len(live) - len(drop) - KEEP_ALL]}
        if drop:
            self.c = [x for x in self.c if x["i"] not in drop]

    def since(self, ts):
        """(records changed after ts, more to come): the latest FIRST_PAGE when ts is 0, deleted ones left out."""
        with self.lock:
            if not ts:
                rows = [x for x in self.c if not x.get("x")][-FIRST_PAGE:]
                return [self._wire(x) for x in rows], False
            rows = sorted((x for x in self.c if x["ts"] > ts), key=lambda x: x["ts"])
            return [self._wire(x) for x in rows[:PAGE]], len(rows) > PAGE

    @staticmethod
    def _wire(x):
        if x.get("x"):
            return {"i": x["i"], "ts": x["ts"], "x": 1}
        return {k: x[k] for k in WIRE if k in x}

    def latest(self, n=20):
        with self.lock:
            return [dict(x) for x in self.c if not x.get("x")][-n:]

    def delete(self, i):
        """Mark comment i deleted; False if there is no such comment."""
        with self.lock:
            for x in self.c:
                if x["i"] == i and not x.get("x"):
                    x.update(x=1, tx="", ts=self._stamp())
                    self._dirty = True
                    return True
        return False

    def recent_by(self, who, secs):
        with self.lock:
            now = time.time()
            return sum(1 for x in self.c if x.get("by") == who and now - x.get("at", 0) < secs)

    def clear(self):
        with self.lock:
            for x in self.c:
                if not x.get("x"):
                    x.update(x=1, tx="", ts=self._stamp())
            self._dirty = True
        self.save()
