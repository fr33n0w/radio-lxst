"""lrctool: lyrics for your tracks, saved next to them (Song.lrc / Song.txt) where the station reads them.

  python lrctool.py [FOLDER|FILE|PLAYLIST ...]       window (no paths = the station's tracks)
  python lrctool.py list  [PATHS]                    which tracks have lyrics
  python lrctool.py fetch [PATHS] [--force] [--dry]  find the missing ones on LRCLIB
  python lrctool.py sync  TRACK [--device NAME]      time a Song.txt by hand while the track plays
  python lrctool.py shift Song.lrc SECONDS           move all the times (+ later, - sooner)
  python lrctool.py send  --to CALLID [PATHS] [--force]  the lyrics made here onto a station (you: its admin)
"""
import argparse
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lyrics as L  # noqa: E402

VERSION = "1.1"
SETTINGS = os.path.join(HERE, "lrctool.json")
STATION = os.path.join(HERE, "settings.json")
NO_CONSOLE = 0x00000008 if sys.platform == "win32" else 0  # DETACHED_PROCESS: no conhost per ffmpeg
AUDIO_EXTS = (".mp3", ".ogg", ".opus", ".flac", ".wav", ".m4a", ".aac")
LIST_EXTS = (".m3u", ".m3u8", ".pls", ".xspf", ".wpl", ".asx")
STAMP = re.compile(r"^\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]\s?")
BAR_H = 34  # seek bar canvas, px at 100%
HEADER = re.compile(r"^\[[a-z]+:.*\]$", re.I)


# --- tracks

def list_audio(folder):
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__MACOSX"]
        out += [os.path.join(root, f) for f in files if f.lower().endswith(AUDIO_EXTS) and not f.startswith("._")]
    return sorted(out, key=lambda p: p.lower())


def tracks_of(paths):
    """Audio files of folders, files and playlists; no paths = the station's folder and the tracks added to it."""
    if not paths:
        return station_tracks()
    out = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            out += list_audio(p)
        elif p.lower().endswith(LIST_EXTS):
            import radio_lxst as rl
            out += rl.read_playlist(p)[0]
        elif p.lower().endswith(AUDIO_EXTS) and os.path.isfile(p):
            out.append(p)
    seen = set()
    return [p for p in out if not os.path.basename(p).startswith("._") and
            not (os.path.normcase(p) in seen or seen.add(os.path.normcase(p)))]


def station_tracks():
    try:
        s = json.load(open(STATION, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    folder = s.get("folder") or ""
    if folder and not os.path.isabs(folder):
        folder = os.path.normpath(os.path.join(HERE, folder))
    paths = [folder] if folder and os.path.isdir(folder) else []
    try:
        pl = json.load(open(os.path.join(HERE, "storage", "playlist.json"), encoding="utf-8"))
        paths += [e for e in pl.get("folders", {}).get(folder, {}).get("extra", []) if os.path.exists(e)]
    except (OSError, ValueError, AttributeError):
        pass
    return tracks_of(paths) if paths else []


def lyrics_kind(path):
    """'synced' (.lrc with times), 'text' (.txt or .lrc without times) or '' (none)."""
    body = L.sidecar(path)
    if body is None or not body.strip():
        return ""
    return "synced" if L.parse_lrc(body) else "text"


_PROBED = {}  # (path, mtime) -> tags, read once
NO_ARTIST = ("unknown artist", "unknown", "artist", "various artists", "various", "va")


def probe(path):
    """(artist, title, seconds) from the tags; empty names when the file has none."""
    try:
        k = (path, os.path.getmtime(path))
    except OSError:
        return "", "", 0.0
    if k in _PROBED:
        return _PROBED[k]
    try:
        out = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_entries",
                              "format=duration:format_tags=artist,title,ARTIST,TITLE", path],
                             capture_output=True, timeout=20, creationflags=NO_CONSOLE).stdout
        f = json.loads(out or b"{}").get("format", {})
        tags = {k_.lower(): v for k_, v in (f.get("tags") or {}).items()}
        artist = tags.get("artist", "").strip()
        r = ("" if artist.lower() in NO_ARTIST else artist), tags.get("title", "").strip(), float(f.get("duration") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "", "", 0.0
    _PROBED[k] = r
    return r


def search_text(path, artist, title):
    return f"{artist} - {title}" if artist and title else os.path.splitext(os.path.basename(path))[0]


# --- LRCLIB

def finder():
    f = L.Lyrics.__new__(L.Lyrics)  # only the LRCLIB part: no cache, no threads
    f.ua = f"radio-lxst-lrctool/{VERSION} ({L.HOME})"
    return f


def fetch_one(path, force=False, dry=False):
    """Look the track up on LRCLIB and save what it has; returns a short result."""
    if lyrics_kind(path) and not force:
        return "has lyrics"
    artist, title, dur = probe(path)
    text = search_text(path, artist, title)
    try:
        row = finder()._find(text, dur, path)
    except Exception as e:
        return f"error: {e}"
    if not row:
        return "not found" + (" (no artist in tags or name)" if L.title_only(text) else "")
    if row.get("instrumental") and not (row.get("syncedLyrics") or row.get("plainLyrics")):
        return "instrumental"
    synced = row.get("syncedLyrics") or ""
    body = synced or row.get("plainLyrics") or ""
    kind = "synced" if synced else "text"
    if not dry:
        save(path, body if synced else body.strip() + "\n", synced=bool(synced),
             artist=row.get("artistName") or artist, title=row.get("trackName") or title, dur=dur)
    return f"found, {kind}" + (" (not saved: --dry)" if dry else "")


# --- files

def stem(path):
    return os.path.splitext(path)[0]


def fmt(t):
    t = max(0.0, t)
    return f"[{int(t // 60):02d}:{t % 60:05.2f}]"


def secs(m):
    frac = m.group(3) or "0"
    return int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))


def save(path, body, synced, artist="", title="", dur=0.0):
    """Song.lrc (timed) or Song.txt (plain) next to the track; the other kind is left as it is."""
    if synced:
        head = "".join(f"[{k}:{v}]\n" for k, v in (("ar", artist), ("ti", title)) if v)
        if dur:
            head += f"[length:{int(dur // 60):02d}:{int(dur % 60):02d}]\n"
        head += f"[by:radio-lxst lrctool]\n"
        rows = [l for l in body.splitlines() if not HEADER.match(l.strip())]
        out, target = head + "\n".join(rows).strip("\n") + "\n", stem(path) + ".lrc"
    else:
        out, target = body.strip("\n") + "\n", stem(path) + ".txt"
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    return target


def load_lines(path):
    """Editor lines: '[mm:ss.xx] words' for timed ones, plain words else (headers out)."""
    body = L.sidecar(path) or ""
    synced = L.parse_lrc(body)
    if synced:
        return [f"{fmt(t)} {l}".rstrip() for t, l in synced]
    return [l.rstrip() for l in body.splitlines() if not HEADER.match(l.strip())]


def shift_file(path, sec):
    body = open(path, encoding="utf-8-sig").read()
    out = []
    for line in body.splitlines():
        m = STAMP.match(line)
        out.append(fmt(secs(m) + sec) + " " + line[m.end():] if m else line)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out).rstrip() + "\n")


# --- playing a track (the player's own sound card code)

class Playback:
    """ffmpeg decodes from a position, the player's Player plays it; position() = what is heard now."""
    CHUNK = 960

    def __init__(self, device=None):
        import radio_client as rc
        self.rc = rc
        self.device = device
        self.player = rc.Player(prefill=0.3, device=device, max_extra=0.6)
        self.player.card_s = 0.2
        self.path, self.start, self.pushed, self.dur = None, 0.0, 0, 0.0
        self.proc, self.playing, self._gen = None, False, 0

    def play(self, path, pos=0.0):
        self.pause()
        if path != self.path:
            self.path, self.dur = path, probe(path)[2]
        self.start, self.pushed, self._gen = max(0.0, pos), 0, self._gen + 1
        self.player.device = self.device
        self.proc = subprocess.Popen(["ffmpeg", "-v", "quiet", "-ss", f"{self.start:.3f}", "-i", path, "-f", "f32le",
                                      "-ac", "2", "-ar", str(self.rc.SAMPLE_RATE), "-"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, creationflags=NO_CONSOLE)
        self.playing = True
        self.player.start()
        threading.Thread(target=self._feed, args=(self.proc, self._gen), daemon=True).start()

    def _feed(self, proc, gen):
        import numpy as np
        size = self.CHUNK * 2 * 4
        while gen == self._gen:
            if self.player.buffer_s > 0.45:
                time.sleep(0.01)
                continue
            data = proc.stdout.read(size)
            if not data:
                if gen == self._gen and self.pushed:  # the real end: the length in the header can be wrong
                    self.dur = self.start + self.pushed / self.rc.SAMPLE_RATE
                break
            f = np.frombuffer(data[:len(data) // 8 * 8], dtype=np.float32).reshape(-1, 2)
            self.player.push(f)
            self.pushed += len(f)
        while gen == self._gen and self.player.buffer_s > 0.02:  # the end: let the card play what it has
            time.sleep(0.05)
        if gen == self._gen:
            time.sleep(self.player.card_s)
            self.playing = False
            self.player.stop()

    def position(self):
        if not self.playing:
            return self.start
        if self.player.state != "playing":
            return self.start
        heard = (self.pushed - self.player.buffered) / self.rc.SAMPLE_RATE - self.player.card_s
        return self.start + max(0.0, heard)

    def stop(self):
        self.pause()
        self.start = 0.0

    def pause(self):
        if self.playing:
            self.start = self.position()
        self._gen += 1
        self.playing = False
        self.player.stop()
        if self.proc:
            try:
                self.proc.kill()
            except OSError:
                pass
            self.proc = None


# --- sending to a station (the remote control's link: player identity, admin on the station)

def _jload(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def known_stations():
    """'HASH  name' of the stations the remote control used."""
    out = []
    for d in _jload(os.path.join(HERE, "remote_settings.json")).get("stations") or []:
        if isinstance(d, dict) and re.fullmatch(r"[0-9a-f]{32}", str(d.get("hash", ""))):
            out.append(f"{d['hash']}  {d.get('name') or ''}".rstrip())
    return out


class StationLink:
    """One link to a station for lyrics_files / lyrics_put; RNS started at the first use."""
    _rns = None

    def __init__(self, target, log=print):
        self.target = target.strip().split()[0].lower() if target.strip() else ""
        self.log = log
        self.link = None

    @classmethod
    def _start_rns(cls):
        if cls._rns is None:
            import RNS
            s = _jload(STATION)
            cfg = s.get("rnsconfig")
            if cfg and not os.path.isabs(cfg):
                cfg = os.path.normpath(os.path.join(HERE, cfg))
            cls._rns = RNS.Reticulum(configdir=cfg or None, loglevel=RNS.LOG_WARNING)
        return cls._rns

    def connect(self, timeout=40):
        import RNS
        if not re.fullmatch(r"[0-9a-f]{32}", self.target):
            raise RuntimeError("type the station's Call ID (32 hex)")
        self._start_rns()
        import radio_lxst as rl
        import remote_gui
        ident = rl.load_identity(remote_gui.player_identity())
        h = bytes.fromhex(self.target)
        known = RNS.Identity.recall(h)
        dest_hash = h if known is not None and RNS.Destination.hash(known, *rl.STATION_ASPECT) == h \
            else RNS.Destination.hash(h, *rl.STATION_ASPECT)
        if not RNS.Transport.has_path(dest_hash):
            self.log("Looking for the station...")
            RNS.Transport.request_path(dest_hash)
            t = time.time()
            while not RNS.Transport.has_path(dest_hash) and time.time() - t < timeout:
                time.sleep(0.3)
        sid = RNS.Identity.recall(dest_hash)
        if sid is None:
            raise RuntimeError("station not found: is it running and reachable?")
        self.log("Connecting...")
        dest = RNS.Destination(sid, RNS.Destination.OUT, RNS.Destination.SINGLE, *rl.STATION_ASPECT)
        ev = threading.Event()
        link = RNS.Link(dest, established_callback=lambda l: ev.set(), closed_callback=lambda l: ev.set())
        ev.wait(30)
        if link.status != RNS.Link.ACTIVE:
            link.teardown()
            raise RuntimeError("no link to the station")
        link.identify(ident)
        self.link = link
        self.me = RNS.Destination.hash(ident, "lxmf", "delivery").hex()

    def _ask(self, path, data, timeout=60):
        import RNS
        if self.link is None or self.link.status != RNS.Link.ACTIVE:
            self.connect()
        done, box = threading.Event(), {}
        self.link.request(path, data, response_callback=lambda rr: (box.update(r=rr.response), done.set()),
                          failed_callback=lambda rr: done.set(), timeout=timeout)
        done.wait(timeout + 5)
        r = box.get("r")
        if not isinstance(r, dict):
            raise RuntimeError("no answer from the station (older than 1.0?)")
        if r.get("err") == "not admin":
            raise RuntimeError(f"not admin: on the station add {r.get('lxmf')} (Set admin)")
        if "err" in r:
            raise RuntimeError(str(r["err"]))
        return r

    def files(self):
        """[(name in the station's playlist, 'lrc' | 'txt' | '')]."""
        import zlib
        r = self._ask("lyrics_files", None)
        return [(a, b) for a, b in json.loads(zlib.decompressobj().decompress(r["z"], 20_000_000).decode("utf-8"))]

    def put(self, rel, path):
        """The lyrics file next to the local track, onto the station's track rel."""
        import zlib
        for ext in ("lrc", "txt"):
            f = stem(path) + "." + ext
            if os.path.exists(f):
                body = open(f, encoding="utf-8-sig").read()
                self._ask("lyrics_put", {"rel": rel, "ext": ext, "z": zlib.compress(body.encode("utf-8"), 9)})
                return ext
        raise RuntimeError("no lyrics here")

    def delete(self, rel):
        """The station's Song.lrc / Song.txt of track rel, gone."""
        if self._ask("lyrics_del", {"rel": rel}).get("ok") is None:
            raise RuntimeError("the station does not know lyrics_del: restart it with this version")

    def close(self):
        if self.link:
            try:
                self.link.teardown()
            except Exception:
                pass
            self.link = None


def _key(name):
    s = os.path.splitext(os.path.basename(name.replace("\\", "/")))[0]
    return L.norm(L._TRACKNO.sub("", s))


def match(local_paths, station_rows, manual=None, progress=None):
    """{local path: station name}: the pick made by hand, the same file name, then the same name without
    track number and extras, then the local tags as Artist - Title. progress(done, total) while tags are read."""
    manual = manual or {}
    names = [r[0] for r in station_rows]
    by_file = {os.path.basename(n.replace("\\", "/")).lower(): n for n in names}
    by_key = {}
    for n in names:
        by_key.setdefault(_key(n), n)
    out = {}
    for i, p in enumerate(local_paths):
        if progress and i % 20 == 0:
            progress(i, len(local_paths))
        if p in manual and manual[p] in names:
            out[p] = manual[p]
        elif os.path.basename(p).lower() in by_file:
            out[p] = by_file[os.path.basename(p).lower()]
        elif _key(p) in by_key:
            out[p] = by_key[_key(p)]
        else:
            a, t, _ = probe(p)
            if a and t and L.norm(f"{a} - {t}") in by_key:
                out[p] = by_key[L.norm(f"{a} - {t}")]
    return out


# --- terminal

def cmd_list(paths):
    tr = tracks_of(paths)
    n = 0
    for p in tr:
        k = lyrics_kind(p)
        n += bool(k)
        print(f"{k or '-':7} {p}")
    print(f"{len(tr)} tracks, {n} with lyrics, {len(tr) - n} without")


def cmd_fetch(paths, force, dry):
    tr = tracks_of(paths)
    todo = [p for p in tr if force or not lyrics_kind(p)]
    print(f"{len(tr)} tracks, {len(todo)} to look up on LRCLIB")
    found = 0
    for i, p in enumerate(todo, 1):
        r = fetch_one(p, force, dry)
        found += r.startswith("found")
        print(f"[{i}/{len(todo)}] {os.path.basename(p)}: {r}", flush=True)
        time.sleep(0.3)  # gentle with LRCLIB
    print(f"found {found} of {len(todo)}")


def cmd_send(target, paths, force):
    tr = [p for p in tracks_of(paths) if lyrics_kind(p)]
    print(f"{len(tr)} tracks with lyrics here")
    link = StationLink(target)
    link.connect()
    rows = link.files()
    there = dict(rows)
    m = match(tr, rows)
    sent = 0
    for p in tr:
        name = m.get(p)
        if not name:
            print(f"  not in the station's playlist: {os.path.basename(p)}")
        elif there.get(name) == "lrc" and not force:
            print(f"  the station has it already: {name} (--force to replace)")
        else:
            ext = link.put(name, p)
            sent += 1
            print(f"  sent .{ext}: {name}", flush=True)
    link.close()
    print(f"sent {sent}, the station's playlist has {len(rows)} tracks")


def cmd_sync(path, device):
    lines = [l for l in (STAMP.sub("", x) for x in load_lines(path))]
    if not any(l.strip() for l in lines):
        print(f"No text: write the words in {stem(path)}.txt (one line each) and run this again.")
        return 1
    pb = Playback(device)
    times = [None] * len(lines)
    todo = [i for i, l in enumerate(lines) if l.strip()]
    print("Enter at the start of each line.  b + Enter = back one line   q + Enter = save and quit")
    input("Enter to start the track... ")
    pb.play(path, 0.0)
    k = 0
    while k < len(todo):
        i = todo[k]
        ans = input(f"  next: {lines[i]}  ").strip().lower()
        if ans == "q":
            break
        if ans == "b":
            if k:
                k -= 1
                times[todo[k]] = None
                back = max(0.0, (times[todo[k - 1]] if k else 0.0) or 0.0)
                pb.play(path, back)
                print(f"  back to: {lines[todo[k]]}  (playing from {fmt(back)})")
            continue
        times[i] = pb.position()
        print(f"  {fmt(times[i])} {lines[i]}")
        k += 1
    pb.pause()
    rows = [f"{fmt(t)} {l}" if t is not None else l for t, l in zip(times, lines) if t is not None or not l.strip()]
    artist, title, dur = probe(path)
    print("saved", save(path, "\n".join(rows), True, artist, title, dur))
    return 0


# --- window

def gui(paths):
    import tkinter as tk
    from tkinter import ttk, filedialog
    import ui_common as U

    try:
        st = json.load(open(STATION, encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    try:
        me = json.load(open(SETTINGS, encoding="utf-8"))
    except (OSError, ValueError):
        me = {}

    def keep():
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(me, f, indent=1)
        except OSError:
            pass

    U.app_id("lrctool")
    root = tk.Tk()
    root.title(f"RADIO-LXST LRCTOOL v{VERSION}")
    U.UI_SIZE = U.ui_size_from(st.get("ui_size"))
    U.apply_theme(st.get("theme", U.THEME))
    U.EFFECTS = False  # plain seek bar: theme colours, no bar style
    root.configure(bg=U.BG)
    U.apply_style(root)
    U.set_icon(root, "lrctool")
    U.restore_geometry(root, me.get("geometry"), me.get("zoomed"), "1100x680")
    U.track_geometry(root, lambda g, z: (g and me.__setitem__("geometry", g), me.__setitem__("zoomed", z), keep()))

    pb = Playback(me.get("device") or None)
    import queue
    ui_q = queue.Queue()  # from the LRCLIB thread: Tk only in its own thread
    state = {"tracks": [], "cur": None, "line": 0, "dirty": False, "gen": 0, "mgen": 0}

    top = tk.Frame(root, bg=U.BG)
    top.pack(fill="x", padx=8, pady=(8, 4))
    tk.Label(top, text="radio-lxst", bg=U.BG, fg=U.LCD, font=U.TITLE_FONT).pack(side="left")
    tk.Label(top, text="  lyrics for your tracks", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
    ttk.Button(top, text="Station tracks", command=lambda: load([])).pack(side="left", padx=(16, 4))
    ttk.Button(top, text="Folder...", command=lambda: (lambda d: d and load([d]))(
        filedialog.askdirectory(parent=root, title="Folder with tracks"))).pack(side="left", padx=4)
    ttk.Button(top, text="Playlist...", command=lambda: (lambda p: p and load([p]))(filedialog.askopenfilename(
        parent=root, title="Playlist", filetypes=[("Playlists", " ".join("*" + e for e in LIST_EXTS))]))).pack(side="left")
    info = tk.Label(top, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT)
    info.pack(side="left", padx=12)

    srow = tk.Frame(root, bg=U.BG)
    srow.pack(fill="x", padx=8, pady=(2, 4))
    tk.Label(srow, text="Station", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left", padx=(0, 6))
    v_target = tk.StringVar(value=me.get("station") or (known_stations() or [""])[0])
    ttk.Combobox(srow, textvariable=v_target, values=known_stations(), width=52).pack(side="left")
    ttk.Button(srow, text="Connect", command=lambda: connect()).pack(side="left", padx=6)
    st_l = tk.Label(srow, text="to send the lyrics made here (you must be its admin, as for the remote control)",
                    bg=U.BG, fg=U.DIM, font=U.UI_FONT, anchor="w", justify="left")
    st_l.pack(side="left", padx=6, fill="x", expand=True)
    st_l.bind("<Configure>", lambda e: st_l.configure(wraplength=max(200, e.width - 4)))  # wider fonts wrap, not cut
    remote = {"link": None, "rows": [], "match": {}}

    body = ttk.PanedWindow(root, orient="horizontal")
    body.pack(fill="both", expand=True, padx=8, pady=4)

    left = ttk.Frame(body)
    box, tree = U.tree_box(left, columns=("track", "lyrics", "station"), show="headings", selectmode="extended")
    tree.heading("track", text="Track")
    tree.heading("lyrics", text="Lyrics")
    tree.heading("station", text="Station")
    tree.column("track", width=U.px(200))
    tree.column("lyrics", width=U.px(58), stretch=False, anchor="center")
    tree.column("station", width=U.px(58), stretch=False, anchor="center")
    box.pack(fill="both", expand=True)
    lrow = ttk.Frame(left)
    lrow.pack(fill="x", pady=(6, 0))
    ttk.Button(lrow, text="Find on LRCLIB", command=lambda: fetch_sel()).pack(side="left")
    ttk.Button(lrow, text="Send to station", command=lambda: send_sel()).pack(side="left", padx=6)
    ttk.Button(lrow, text="Match...", command=lambda: match_pick()).pack(side="left")
    body.add(left, weight=1)

    right = ttk.Frame(body)
    body.add(right, weight=2)
    title = ttk.Label(right, text="Pick a track", font=U.TITLE_FONT)
    title.pack(anchor="w")
    prow = ttk.Frame(right)
    prow.pack(fill="x", pady=(6, 4))
    b_play = ttk.Button(prow, text="Play", width=8, command=lambda: toggle())
    b_play.pack(side="left")
    ttk.Button(prow, text="Stop", width=6, command=lambda: pb.stop()).pack(side="left", padx=(4, 0))
    ttk.Button(prow, text="-5 s", width=5, command=lambda: jump(-5)).pack(side="left", padx=(4, 0))
    ttk.Button(prow, text="+5 s", width=5, command=lambda: jump(5)).pack(side="left", padx=4)
    v_dev = tk.StringVar(value=me.get("device") or "Default")
    import radio_client as rc
    dev = ttk.Combobox(prow, textvariable=v_dev, width=28, state="readonly", values=["Default"] + rc.list_devices())
    dev.pack(side="right")
    ttk.Label(prow, text="Output", style="Dim.TLabel").pack(side="right", padx=4)

    def dev_pick(_e=None):
        me["device"] = None if v_dev.get() == "Default" else v_dev.get()
        pb.device = me["device"]
        keep()
    dev.bind("<<ComboboxSelected>>", dev_pick)

    bar_wrap = tk.Frame(right, bg=U.EDGE, padx=1, pady=1)
    bar_wrap.pack(fill="x", pady=(0, 6))
    bar = tk.Canvas(bar_wrap, height=U.px(BAR_H), bg=U.LCD_BG, highlightthickness=0, cursor="hand2")
    bar.pack(fill="x")
    seek = {"drag": None}

    def bar_pos(ev):
        w = U.lcd_size(bar, BAR_H)[0]
        f = (U.lcd_xy(ev)[0] - 12) / max(1, w - 24)
        return max(0.0, min(1.0, f)) * pb.dur

    def bar_drag(ev):
        if state["cur"] and pb.dur:
            seek["drag"] = bar_pos(ev)

    def bar_drop(ev):
        if seek["drag"] is None:
            return
        p, seek["drag"] = bar_pos(ev), None
        if pb.playing:
            pb.play(state["cur"], p)
        else:
            pb.start = p
    bar.bind("<Button-1>", bar_drag)
    bar.bind("<B1-Motion>", bar_drag)
    bar.bind("<ButtonRelease-1>", bar_drop)

    text = tk.Text(right, bg=U.LCD_BG, fg=U.LCD, insertbackground=U.LCD, font=U.LCD_FONT, relief="flat",
                   undo=True, wrap="none", height=10)
    text.pack(fill="both", expand=True)
    text.tag_configure("cur", background=U.EDGE)
    text.tag_configure("now", foreground=U.AMBER)

    srow = ttk.Frame(right)
    srow.pack(fill="x", pady=(6, 0))
    v_sync = tk.BooleanVar(value=False)
    ttk.Checkbutton(srow, text="Sync mode", variable=v_sync, command=lambda: sync_mode()).pack(side="left")
    ttk.Button(srow, text="Stamp", command=lambda: stamp()).pack(side="left", padx=(8, 4))
    ttk.Button(srow, text="Back", command=lambda: back()).pack(side="left")
    ttk.Button(srow, text="Times -0.1", command=lambda: shift_all(-0.1)).pack(side="left", padx=(12, 4))
    ttk.Button(srow, text="Times +0.1", command=lambda: shift_all(0.1)).pack(side="left")
    ttk.Button(srow, text="Clear times", command=lambda: clear_times()).pack(side="left", padx=4)
    hrow = ttk.Frame(right)
    hrow.pack(fill="x", pady=(6, 0))
    ttk.Button(hrow, text="Save", command=lambda: save_cur()).pack(side="right", anchor="n")
    ttk.Button(hrow, text="Revert", command=lambda: open_track(state["cur"], force=True)).pack(
        side="right", anchor="n", padx=4)
    ttk.Button(hrow, text="Clear here", command=lambda: clear_here()).pack(side="left")
    ttk.Button(hrow, text="Clear on station", command=lambda: clear_station()).pack(side="left", padx=4)
    help_l = ttk.Label(right, style="Dim.TLabel", wraplength=U.px(600), justify="left", text=(
        "Write or paste the words, one line each. Sync mode: Play, then Space at the start of each line, "
        "Backspace = back one line, click a line to play from its time. Save makes Song.lrc (timed) or Song.txt."))
    help_l.pack(fill="x", pady=(6, 0))
    help_l.bind("<Configure>", lambda e: help_l.configure(wraplength=max(U.px(200), e.width - 4)))
    status = tk.Label(root, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT, anchor="w")
    status.pack(fill="x", padx=10, pady=(0, 6))

    def say(t):
        status.configure(text=t)

    # list
    def name_of(p):
        return os.path.basename(p)

    def load(paths_):
        if not confirm_leave():
            return
        state["gen"] += 1
        g = state["gen"]
        state["tracks"] = []
        tree.delete(*tree.get_children())
        say("Reading the tracks...")

        def run():  # big folders and slow disks: never in the window's thread
            tr = tracks_of(paths_)
            ui_q.put((fill, g, paths_, tr, [lyrics_kind(p) for p in tr]))
        threading.Thread(target=run, daemon=True).start()

    def fill(g, paths_, tr, kinds):
        if g != state["gen"]:
            return  # another list was asked meanwhile
        state["tracks"] = tr
        for i, (p, k) in enumerate(zip(tr, kinds)):
            tree.insert("", "end", iid=str(i), values=(name_of(p), k or "-", ""))
        count()
        if remote["rows"]:
            rematch()
        say(f"{len(tr)} tracks" + ("" if paths_ else " (the station's)") if tr else
            "No tracks: pick a folder or a playlist" + ("" if paths_ else " (the station has no folder set)"))

    def count():
        n = sum(1 for i in tree.get_children() if tree.set(i, "lyrics") != "-")
        info.configure(text=f"{len(state['tracks'])} tracks, {n} with lyrics")

    def refresh_row(path):
        for i in tree.get_children():
            if state["tracks"][int(i)] == path:
                tree.set(i, "lyrics", lyrics_kind(path) or "-")
                tree.set(i, "station", station_col(path))
        count()

    # station
    def station_col(path):
        """lrc / txt / - (none) for the matched station track, ? = not in its playlist, "" = not connected."""
        if not remote["rows"]:
            return ""
        name = remote["match"].get(path)
        return "?" if not name else (dict(remote["rows"]).get(name) or "-")

    def rematch():
        state["mgen"] += 1
        g, tracks, rows, manual = state["mgen"], state["tracks"], remote["rows"], dict(me.get("matches") or {})
        st_l.configure(text="Matching with the station's tracks...")

        def run():  # tags read with ffprobe for the names that differ: seconds on a big list
            m = match(tracks, rows, manual, progress=lambda k, n: ui_q.put(
                (st_l.configure, {"text": f"Matching with the station's tracks: {k}/{n}..."})))
            ui_q.put((matched, g, tracks, m))
        threading.Thread(target=run, daemon=True).start()

    def matched(g, tracks, m):
        if g != state["mgen"] or tracks is not state["tracks"]:
            return
        remote["match"] = m
        for i in tree.get_children():
            tree.set(i, "station", station_col(state["tracks"][int(i)]))
        n = len(m)
        st_l.configure(text=f"{len(remote['rows'])} tracks there, {n} of these matched" +
                       (f", {len(state['tracks']) - n} not (?: Match...)" if n < len(state["tracks"]) else ""))

    def connect():
        target = v_target.get()
        if remote["link"]:
            remote["link"].close()
        remote["rows"], remote["link"] = [], StationLink(target, log=lambda m: ui_q.put((st_l.configure, {"text": m})))

        def run():
            try:
                remote["link"].connect()
                rows = remote["link"].files()
                me["station"] = target.split()[0]
                keep()
                ui_q.put((lambda: (remote.__setitem__("rows", rows), rematch()),))
            except Exception as e:
                ui_q.put((st_l.configure, {"text": f"Not connected: {e}"}))
        st_l.configure(text="Connecting...")
        root.update_idletasks()
        try:
            StationLink._start_rns()  # Reticulum only starts in the main thread
        except Exception as e:
            st_l.configure(text=f"Reticulum: {e}")
            return
        threading.Thread(target=run, daemon=True).start()

    def send_sel():
        if not remote["rows"]:
            say("Connect to the station first")
            return
        sel = [state["tracks"][int(i)] for i in tree.selection()]
        there = dict(remote["rows"])
        if sel:
            todo = [p for p in sel if lyrics_kind(p) and p in remote["match"]]
        else:  # all made here that the station lacks (or has without times)
            todo = [p for p in state["tracks"] if p in remote["match"] and lyrics_kind(p) and
                    (not there.get(remote["match"][p]) or
                     (there.get(remote["match"][p]) == "txt" and lyrics_kind(p) == "synced"))]
        if not todo:
            say("Nothing to send: select tracks with lyrics and a match (Station column not ?)")
            return

        def run():
            sent = 0
            for k, p in enumerate(todo, 1):
                ui_q.put((say, f"Sending {k}/{len(todo)}: {name_of(p)}"))
                try:
                    ext = remote["link"].put(remote["match"][p], p)
                    sent += 1
                    remote["rows"] = [(n, ext if n == remote["match"][p] else kd) for n, kd in remote["rows"]]
                    ui_q.put((refresh_row, p))
                except Exception as e:
                    ui_q.put((say, f"{name_of(p)}: {e}"))
                    return
            ui_q.put((say, f"Sent {sent} to the station"))
        threading.Thread(target=run, daemon=True).start()

    def match_pick():
        sel = tree.selection()
        if len(sel) != 1 or not remote["rows"]:
            say("Connect, then select one track to match by hand")
            return
        p = state["tracks"][int(sel[0])]
        win = tk.Toplevel(root, bg=U.BG)
        win.title("Match with a station track")
        win.transient(root)
        ttk.Label(win, text=name_of(p), font=U.TITLE_FONT).pack(anchor="w", padx=8, pady=(8, 4))
        v_f = tk.StringVar()
        ent = ttk.Entry(win, textvariable=v_f, width=60)
        ent.pack(fill="x", padx=8)
        lb = tk.Listbox(win, bg=U.LCD_BG, fg=U.LCD, font=U.LCD_FONT, height=16, width=70, relief="flat",
                        selectbackground=U.EDGE, exportselection=False)
        lb.pack(fill="both", expand=True, padx=8, pady=6)
        names = [r[0] for r in remote["rows"]]

        def fill(*_):
            f = v_f.get().lower()
            lb.delete(0, "end")
            lb.insert("end", *[n for n in names if f in n.lower()][:500])
        v_f.trace_add("write", fill)
        v_f.set(L.clean(os.path.splitext(name_of(p))[0])[:20])

        def use(_e=None):
            s_ = lb.curselection()
            if not s_:
                return
            me.setdefault("matches", {})[p] = lb.get(s_[0])
            keep()
            win.destroy()
            rematch()
        lb.bind("<Double-Button-1>", use)
        ttk.Button(win, text="Use this one", command=use).pack(anchor="e", padx=8, pady=(0, 8))
        ent.focus_set()

    def fetch_sel():
        sel = [state["tracks"][int(i)] for i in tree.selection()]
        todo = sel or [p for p in state["tracks"] if not lyrics_kind(p)]
        if not todo:
            say("Every track has lyrics")
            return
        force = bool(sel)

        def run():
            found = 0
            for k, p in enumerate(todo, 1):
                ui_q.put((say, f"LRCLIB {k}/{len(todo)}: {name_of(p)}"))
                r = fetch_one(p, force=force and not lyrics_kind(p) == "synced")
                found += r.startswith("found")
                ui_q.put((refresh_row, p))
                if p == state["cur"] and r.startswith("found") and not state["dirty"]:
                    ui_q.put((open_track, p, True))
                time.sleep(0.3)
            ui_q.put((say, f"LRCLIB: found {found} of {len(todo)}" +
                       ("" if found == len(todo) else " - the others you can write here and time by hand")))
        threading.Thread(target=run, daemon=True).start()

    # editor
    def confirm_leave():
        if not state["dirty"]:
            return True
        from tkinter import messagebox
        return messagebox.askyesno("lrctool", "Leave without saving the changes?", parent=root)

    def open_track(path, force=False):
        if not path or (path == state["cur"] and not force):
            return
        if not force and not confirm_leave():
            return
        pb.pause()
        state["cur"], state["line"] = path, 0
        text.delete("1.0", "end")
        text.insert("1.0", "\n".join(load_lines(path)))
        text.edit_reset()
        text.edit_modified(False)
        state["dirty"] = False
        title.configure(text=name_of(path))
        pb.path, pb.start, pb.dur = path, 0.0, probe(path)[2]
        mark_line()

    def on_select(_e=None):
        sel = tree.selection()
        if len(sel) == 1:
            open_track(state["tracks"][int(sel[0])])
    tree.bind("<<TreeviewSelect>>", on_select)

    def lines():
        return text.get("1.0", "end-1c").split("\n")

    def line_time(n):
        ls = lines()
        m = STAMP.match(ls[n]) if 0 <= n < len(ls) else None
        return secs(m) if m else None

    def mark_line():
        text.tag_remove("cur", "1.0", "end")
        if v_sync.get():
            n = state["line"] + 1
            text.tag_add("cur", f"{n}.0", f"{n}.end+1c")
            text.see(f"{n}.0")

    def next_text_line(n, step=1):
        ls = lines()
        while 0 <= n < len(ls) and not STAMP.sub("", ls[n]).strip():
            n += step
        return max(0, min(n, len(ls) - 1))

    def stamp(_e=None):
        if not state["cur"]:
            return "break"
        if not pb.playing:
            say("Play the track first, then stamp each line as it starts")
            return "break"
        n = next_text_line(state["line"])
        ls = lines()
        if n >= len(ls) or not STAMP.sub("", ls[n]).strip():
            say("No more lines")
            return "break"
        words = STAMP.sub("", ls[n])
        text.delete(f"{n + 1}.0", f"{n + 1}.end")
        text.insert(f"{n + 1}.0", f"{fmt(pb.position())} {words}")
        state["line"] = next_text_line(n + 1)
        state["dirty"] = True
        mark_line()
        return "break"

    def back(_e=None):
        n = next_text_line(state["line"] - 1, -1) if state["line"] else 0
        ls = lines()
        if 0 <= n < len(ls):
            m = STAMP.match(ls[n])
            if m:
                text.delete(f"{n + 1}.0", f"{n + 1}.{m.end()}")
                state["dirty"] = True
        state["line"] = n
        prev = next_text_line(n - 1, -1) if n else -1
        t = line_time(prev) if prev >= 0 and prev != n else None
        if pb.playing or t is not None:
            pb.play(state["cur"], max(0.0, (t or 0.0)))
        mark_line()
        return "break"

    def click(ev):
        if not v_sync.get():
            return None
        n = int(text.index(f"@{ev.x},{ev.y}").split(".")[0]) - 1
        state["line"] = n
        t = line_time(n)
        if t is not None:
            pb.play(state["cur"], max(0.0, t - 1.0))
        mark_line()
        return "break"

    def sync_mode():
        if v_sync.get():
            state["line"] = next_text_line(0)
            for i, l in enumerate(lines()):  # carry on after the last timed line
                if STAMP.match(l):
                    state["line"] = next_text_line(i + 1)
            text.configure(insertwidth=0)
            text.focus_set()
        else:
            text.configure(insertwidth=2)
        mark_line()

    def key(ev):
        if not v_sync.get():
            state["dirty"] = state["dirty"] or text.edit_modified()
            return None
        if ev.keysym == "space":
            return stamp()
        if ev.keysym == "BackSpace":
            return back()
        if ev.keysym in ("Up", "Down"):
            state["line"] = max(0, min(state["line"] + (1 if ev.keysym == "Down" else -1), len(lines()) - 1))
            mark_line()
        return "break"  # no typing in sync mode
    text.bind("<Key>", key)

    def refocus(ev):
        # sync mode: after a click on Play, the bar or the list, Space still stamps (not the button again)
        if v_sync.get() and ev.widget is not text and not isinstance(ev.widget, (ttk.Entry, ttk.Combobox)):
            root.after_idle(text.focus_set)
    root.bind("<ButtonRelease-1>", refocus, add="+")
    text.bind("<Button-1>", click)
    text.bind("<<Modified>>", lambda e: state.__setitem__("dirty", state["dirty"] or text.edit_modified()))

    def shift_all(sec):
        out = []
        for l in lines():
            m = STAMP.match(l)
            out.append(fmt(secs(m) + sec) + " " + l[m.end():] if m else l)
        text.delete("1.0", "end")
        text.insert("1.0", "\n".join(out))
        state["dirty"] = True
        mark_line()

    def clear_times():
        ls = [STAMP.sub("", l) for l in lines()]
        text.delete("1.0", "end")
        text.insert("1.0", "\n".join(ls))
        state["line"], state["dirty"] = 0, True
        mark_line()

    def ask(q):
        from tkinter import messagebox
        return messagebox.askyesno("lrctool", q, parent=root)

    def clear_here():
        p = state["cur"]
        if not p:
            say("Pick a track first")
            return
        files = [stem(p) + e for e in (".lrc", ".txt", ".LRC", ".TXT") if os.path.isfile(stem(p) + e)]
        files = list({os.path.normcase(f): f for f in files}.values())  # Windows: .lrc and .LRC are one file
        if not files:
            say("No lyrics file here for this track")
            return
        if not ask("Delete the lyrics of this track on this computer?\n\n" + "\n".join(files)):
            return
        for f in files:
            try:
                os.remove(f)
            except OSError as e:
                say(f"Not deleted: {e}")
                return
        open_track(p, force=True)
        refresh_row(p)
        say("Lyrics deleted here: Find on LRCLIB or write them, then Save")

    def clear_station():
        p = state["cur"]
        if not p:
            say("Pick a track first")
            return
        if not remote["rows"]:
            say("Connect to the station first")
            return
        rel = remote["match"].get(p)
        if not rel:
            say("This track has no match on the station (Station column ?: Match...)")
            return
        if not dict(remote["rows"]).get(rel):
            say("The station has no lyrics file for this track")
            return
        if not ask(f"Delete the lyrics of this track on the station?\n\n{rel}"):
            return

        def run():
            try:
                remote["link"].delete(rel)
                remote["rows"] = [(n, "" if n == rel else kd) for n, kd in remote["rows"]]
                ui_q.put((refresh_row, p))
                ui_q.put((say, f"Lyrics deleted on the station: {rel}"))
            except Exception as e:
                ui_q.put((say, f"Station: {e}"))
        say("Deleting on the station...")
        threading.Thread(target=run, daemon=True).start()

    def save_cur():
        p = state["cur"]
        if not p:
            return
        ls = lines()
        timed = any(STAMP.match(l) for l in ls)
        artist, ttl, dur = probe(p)
        target = save(p, "\n".join(ls), timed, artist, ttl, dur)
        state["dirty"] = False
        text.edit_modified(False)
        refresh_row(p)
        say(f"Saved {target}" + ("" if timed else " (no times yet: Sync mode to time it)"))

    # playing
    def toggle():
        if not state["cur"]:
            return
        if pb.playing:
            pb.pause()
        else:
            pb.play(state["cur"], pb.start if pb.start < max(pb.dur - 1, 1) else 0.0)

    def jump(d):
        if state["cur"]:
            p = max(0.0, pb.position() + d)
            if pb.playing:
                pb.play(state["cur"], p)
            else:
                pb.start = p

    def tick():
        while not ui_q.empty():
            fn, *args = ui_q.get()
            fn(*args)
        p = pb.position()
        bar.delete("all")
        w = U.lcd_size(bar, BAR_H)[0]
        shown = seek["drag"] if seek["drag"] is not None else p
        U.draw_progress(bar, 12, w - 12, 10, (min(shown, pb.dur), pb.dur) if state["cur"] and pb.dur else None,
                        bool(state["cur"]), step=int(time.time() * 8))
        U.lcd_scale(bar)
        b_play.configure(text="Pause" if pb.playing else "Play")
        text.tag_remove("now", "1.0", "end")
        if pb.playing:
            best = None
            for i, l in enumerate(lines()):
                m = STAMP.match(l)
                if m and secs(m) <= p:
                    best = i
            if best is not None:
                text.tag_add("now", f"{best + 1}.0", f"{best + 1}.end")
        root.after(100, tick)

    def quit_():
        if confirm_leave():
            pb.pause()
            root.destroy()
            os._exit(0)
    root.protocol("WM_DELETE_WINDOW", quit_)
    load(paths)

    def sash():  # list wide enough for its 3 columns, once the window is on screen
        if body.winfo_width() < 200:
            root.after(100, sash)
            return
        try:
            body.sashpos(0, max(U.px(400), int(body.winfo_width() * 0.38)))
        except tk.TclError:
            pass
    root.after(100, sash)
    tick()
    root.mainloop()


def main():
    cmds = ("list", "fetch", "sync", "shift", "send")
    if len(sys.argv) > 1 and sys.argv[1] in cmds:
        ap = argparse.ArgumentParser(prog="lrctool.py", description=__doc__.splitlines()[0])
        ap.add_argument("cmd", choices=cmds)
        ap.add_argument("paths", nargs="*")
        ap.add_argument("--force", action="store_true", help="fetch / send: also tracks that have lyrics")
        ap.add_argument("--dry", action="store_true", help="fetch: show what it finds, save nothing")
        ap.add_argument("--device", help="sync: output device name (default: the system's)")
        ap.add_argument("--to", help="send: the station's Call ID")
        a = ap.parse_args()
        if a.cmd == "list":
            return cmd_list(a.paths)
        if a.cmd == "fetch":
            return cmd_fetch(a.paths, a.force, a.dry)
        if a.cmd == "send":
            if not a.to:
                ap.error("send needs --to CALLID")
            try:
                cmd_send(a.to, a.paths, a.force)
            except RuntimeError as e:
                print("error:", e)
                return 1
            os._exit(0)  # RNS threads
        if a.cmd == "sync":
            if len(a.paths) != 1 or not os.path.isfile(a.paths[0]):
                ap.error("sync needs one track")
            return cmd_sync(os.path.abspath(a.paths[0]), a.device)
        if len(a.paths) != 2:
            ap.error("shift needs Song.lrc and SECONDS")
        shift_file(a.paths[0], float(a.paths[1]))
        print("shifted", a.paths[0])
        return 0
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    gui(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main() or 0)
