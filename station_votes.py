# Likes and dislikes of the listeners, per track, all time: one vote per listener per track, which they can change.
# storage/votes.json: {track key: {"n": track name, "v": {listener key: [1 | -1, listener name, time]}, "t": last vote}}
import json
import os
import threading
import time

VOTES_FILE = "votes.json"
SAVE_DELAY = 5  # s after a vote: many votes, one write


class Votes:
    def __init__(self, storage, log=None):
        self.path = os.path.join(storage, VOTES_FILE)
        self.log = log or (lambda m: None)
        self.lock = threading.Lock()
        self._dirty = False
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.d = {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("v"), dict)}
        except (OSError, ValueError, AttributeError):
            self.d = {}
        threading.Thread(target=self._save_loop, daemon=True).start()

    @staticmethod
    def track_key(path=None, text=""):
        """The file for tracks of a folder (renamed text, same track), else the title as the station shows it."""
        if path:
            return "f:" + os.path.normcase(os.path.abspath(path))
        import lyrics as L
        t = L.norm(text)
        return "s:" + t if t else ""

    def vote(self, key, name, who, who_name, v):
        """v 1 like, -1 dislike, 0 takes the vote back; returns (likes, dislikes, this listener's vote)."""
        with self.lock:
            e = self.d.setdefault(key, {"n": "", "v": {}})
            e["n"] = (name or e.get("n") or "")[:112]
            if v:
                e["v"][who] = [v, (who_name or "")[:32], int(time.time())]
            else:
                e["v"].pop(who, None)
            e["t"] = int(time.time())
            if not e["v"]:
                self.d.pop(key, None)
            self._dirty = True
        up, down = self.counts(key)
        return up, down, v

    def counts(self, key):
        with self.lock:
            vs = (self.d.get(key) or {}).get("v", {}).values()
            return sum(1 for x in vs if x[0] > 0), sum(1 for x in vs if x[0] < 0)

    def mine(self, key, who):
        with self.lock:
            x = (self.d.get(key) or {}).get("v", {}).get(who)
            return x[0] if x else 0

    def voters(self, key):
        """[(vote, name)] of a track, the latest first; names "" for listeners who sent none."""
        with self.lock:
            vs = list((self.d.get(key) or {}).get("v", {}).values())
        return [(x[0], x[1]) for x in sorted(vs, key=lambda x: -x[2])]

    def top(self, n=20, worst=False):
        """[(likes, dislikes, track name)]: most liked (likes - dislikes) or, worst, most disliked first."""
        out = []
        with self.lock:
            for e in self.d.values():
                up = sum(1 for x in e["v"].values() if x[0] > 0)
                down = len(e["v"]) - up
                out.append((up, down, e.get("n") or "?", e.get("t", 0)))
        if worst:
            out = [o for o in out if o[1]]
            out.sort(key=lambda o: (-(o[1] - o[0]), -o[1], -o[3]))
        else:
            out = [o for o in out if o[0]]
            out.sort(key=lambda o: (-(o[0] - o[1]), -o[0], -o[3]))
        return [o[:3] for o in out[:n]]

    def clear(self):
        with self.lock:
            self.d = {}
            self._dirty = True
        self.save()

    def save(self):
        with self.lock:
            if not self._dirty:
                return
            data, self._dirty = json.dumps(self.d, ensure_ascii=False), False
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            self.log(f"Votes not saved: {e}")

    def _save_loop(self):
        while True:
            time.sleep(SAVE_DELAY)
            self.save()
