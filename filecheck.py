"""Broken audio files: ones ffmpeg cannot decode, or mostly digital silence (a download with lost parts).
Three windows of each file are decoded; results kept in filecheck.json in the storage, by path, size and time."""
import json
import os
import re
import subprocess
import sys
import threading
import time

CHECK_FILE = "filecheck.json"
SILENCE_DB = -60      # digital silence: a quiet ambient track stays well above it
WINDOW_S = 60         # each window decoded
WINDOWS = (0.25, 0.5, 0.75)
WHOLE_UNDER_S = 200   # shorter files: decoded whole
BROKEN_SHARE = 0.5    # silent over this share of what was decoded = broken
ERRORS_MAX = 10       # decode errors over this = broken
NO_CONSOLE = 0x00000008 if sys.platform == "win32" else 0


def _run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL, creationflags=NO_CONSOLE)


def duration(path):
    try:
        out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], 30).stdout
        d = float(out.strip())
        return d if d > 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def check(path, stop=None):
    """"" when the file is good, else why it is broken. stop: an Event that ends the check early (None back)."""
    dur = duration(path)
    if dur is None:
        return "cannot read"
    spans = [(0.0, dur)] if dur <= WHOLE_UNDER_S else [(dur * a, WINDOW_S) for a in WINDOWS]
    silent, heard, errors, starts = 0.0, 0.0, 0, []
    for at, length in spans:
        if stop is not None and stop.is_set():
            return None
        try:
            err = _run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-ss", f"{at:.1f}", "-t", f"{length:.1f}",
                        "-i", path, "-vn", "-af", f"silencedetect=noise={SILENCE_DB}dB:d=1", "-f", "null", "-"],
                       max(60, length * 2)).stderr
        except (OSError, subprocess.SubprocessError):
            return "cannot decode"
        heard += length
        silent += sum(float(x) for x in re.findall(r"silence_duration: ([\d.]+)", err))
        starts += [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
        errors += sum(1 for line in err.splitlines()
                      if line.startswith("[") and ("rror" in line or "Invalid" in line) and "silencedetect" not in line)
    if errors > ERRORS_MAX:
        return f"{errors} decode errors"
    if heard and silent / heard > BROKEN_SHARE:
        why = f"{round(100 * silent / heard)}% silence"
        gaps = [b - a for a, b in zip(starts, starts[1:]) if 0 < b - a < WINDOW_S]
        if len(gaps) >= 3:
            gaps.sort()
            why += f", every {gaps[len(gaps) // 2]:.0f} s"
        return why
    return ""


class Checks:
    """The results of one storage folder, and one background run at a time."""

    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.data = self._load()
        self.version = 0
        self.total = self.done = 0
        self.broken_now = 0
        self.busy = None
        self.speech = None  # path -> True for spoken files (jingles): silence there is not a fault
        self._stop = threading.Event()
        self._thread = None

    def _load(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        tmp = self.store + ".tmp"
        try:
            with self.lock:
                data = dict(self.data)
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(data, f)
            os.replace(tmp, self.store)
        except OSError:
            pass

    @staticmethod
    def _sig(path):
        try:
            st = os.stat(path)
            return [st.st_size, int(st.st_mtime)]
        except OSError:
            return None

    def status(self, path):
        """None = not checked (or changed since), "" = good, else why it is broken."""
        with self.lock:
            r = self.data.get(path)
        if not r or r.get("sig") != self._sig(path):
            return None
        why = r.get("why", "")
        if why and "% silence" in why and callable(self.speech) and self.speech(path):
            return ""
        return why

    def broken(self, path):
        return bool(self.status(path))

    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, paths, force=False, done=None):
        """Check these files in the background (the ones already checked and unchanged are skipped unless force).
        done(checked, broken) when it ends. False when a check is already running."""
        if self.running():
            return False
        todo = [p for p in paths if force or self.status(p) is None]
        self._stop.clear()
        self.total, self.done, self.broken_now = len(todo), 0, 0
        self._thread = threading.Thread(target=self._run, args=(todo, done), daemon=True, name="filecheck")
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()

    def _run(self, todo, done):
        last_save = time.monotonic()
        for p in todo:
            if self._stop.is_set():
                break
            self.busy = p
            why = check(p, self._stop)
            if why is None:
                break
            with self.lock:
                self.data[p] = {"sig": self._sig(p), "why": why, "t": int(time.time())}
            self.done += 1
            self.broken_now += self.broken(p)
            self.version += 1
            if time.monotonic() - last_save > 10:
                self._save()
                last_save = time.monotonic()
        self.busy = None
        self._save()
        self.version += 1
        if callable(done):
            done(self.done, self.broken_now)


_all = {}
_all_lock = threading.Lock()


def for_storage(storage):
    """The Checks of a storage folder, one per process."""
    storage = os.path.abspath(storage)
    with _all_lock:
        c = _all.get(storage)
        if c is None:
            c = _all[storage] = Checks(os.path.join(storage, CHECK_FILE))
        return c
