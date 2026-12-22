# radio-lxst headless control: the GUI's actions as text commands, over a local channel only.
# Linux/Mac: Unix socket ctl.sock in the identity folder (owner only, nc -U works).
# Windows (or a path too long for a socket): 127.0.0.1 + a token in ctl.json, readable by the owner.

import os
import sys
import json
import math
import re
import time
import shlex
import socket
import select
import secrets
import threading
from collections import deque

import RNS
import radio_lxst as rl
import bpm as bpmdet
import master as mastering
import plugins
import filecheck
import station_lxmf as sl
import station_stats
import station_schedule as sched
import covers

HERE = os.path.dirname(os.path.abspath(__file__))
CTL_SOCK = "ctl.sock"
CTL_INFO = "ctl.json"
LOG_KEEP = 1000
BEAT_CHOICES = (8, 16, 32, 64, 128)
# station settings, same keys as the GUI settings.json
DEFAULTS = {
    "name": "radio-lxst", "show_name": "", "hide_titles": False, "send_lyrics": False, "accept_votes": True, "accept_comments": True, "send_covers": True, "logo": "", "default_cover": "", "logo_fx": "lkd", "cover_fx": "original", "mode": "url", "url": "", "folder": "", "relay_id": "", "relay_origin_name": "", "allow_relay": False, "shuffle": False, "input_device": "",
    "frame_ms": 60, "announce_on_start": True, "announce_every_min": 120,
    "identity": os.path.join(HERE, "storage", "identity"), "rnsconfig": "", "auto_start": False,
    "gain_db": 0.0, "limiter_on": True, "limiter_ceiling_db": -2.0, "monitor_device": "",
    "lxmf_on": True, "lxmf_every_h": 3, "lxmf_admin": True, "slots": 0, "remote_shutdown": False,
    "fade_on": False, "fade_s": 3, "mix_on": False, "mix_s": 5, "trim_silence": False, "beat_on": False, "beat_n": 32,
    "loop_out": False, "loop_in": False, "loop_n": 8, "loop_times": 4,
    "jingle_on": False, "jingle_folder": "", "jingle_every": 4, "jingle_min": 30, "jingle_order": "name", "jingle_show": True, "jingle_fade": "tracks",
    "confirm_play": False, "phone_60": True, "norm_on": False, "norm_lufs": -14,
    "page_node": False, "page_name": "", "page_file_on": False, "page_file": "", "page_about": "", "page_custom": False,
    "page_colors": "Sunset", "page_stats": True, "page_top": False, "page_chat": True, "page_center_all": False, "page_ifaces": {}, "page_announce_min": 360,
    "chat_on": False, "chat_hub": "", "chat_hubs": [], "chat_room": "", "chat_topic": "", "chat_topic_lock": True,
    "chat_np": "off", "chat_np_min": 15, "chat_greet": False, "chat_cmds": True, "chat_size": 11, "spectrum": True,
    "web_on": False, "web_port": 8580, "web_lan": False, "web_pw": "",
    "announce_120": True,  # file already moved to the 0.8 announce default (radio_lxst.migrate_settings)
    **mastering.DEFAULTS,
}
SORTS = {"name": "title", "bpm": "BPM", "len": "length", "plays": "times played", "fresh": "not played yet first",
         "last": "last played", "random": "random"}

HELP = """\
Station
  help [SECTION]             all of it, or one section: station source folder playlist output master lyrics page chat replies
  status                     what is on air, listeners, settings
  onair | start              go on air (on air: switch to the source set)
  stop                       go off air, listeners are cut off
  announce                   announce now (one every 10 min at most)
  id                         call ID and addresses
  identity                   addresses and the identity file
  identity export FILE       save it (FILE.txt = base32; relative = identity folder): keep it private
  identity import FILE|TEXT  use another one (raw, hex, base32, base64), the old one goes to identity_backups, restart
  identity new               a new identity, the old one goes to identity_backups, restart
  listeners                  who is listening, numbered for kick/ban
  kick N|CALLID              cut a listener off (can call again)
  ban N|CALLID | unban CALLID | banned   keep a listener out (banned = the list)
  restart                    restart the station: no new announce, the track on air goes on
  version                    this version, and the one on GitHub
  stats                      statistics, this run and all time, most played tracks, top listeners
  stats clear top            most played starts again from zero (the playlist keeps its play counts)
  log [N]                    last N log lines (default 30)
  follow                     new log lines as they come (Enter to stop)
  watch [S]                  status every S seconds (default 5, Enter to stop)
  audiocheck [S]             master out every S seconds (default 2): peaks, LUFS, limiter, normalize
  admin                      LXMF addresses that can send these commands by message
  admin add HASH | admin remove HASH   (set-admin HASH = admin add)
  remote                     what the remote control window may do
  remote shutdown on|off     let it shut the station down (terminal only, never by LXMF)
  web                        web control page: on or off, address, password set or not
  web on|off | web port N | web lan on|off   (lan = other computers too, else this one only)
  web password TEXT          its password (needed to turn it on); web logout = every browser out
  save FILE                  write all settings to FILE (start later with --settings FILE)
  shutdown                   stop the station and quit the program
  quit                       close this connection, the station keeps going
Source
  source                     the source set
  source url URL | source folder PATH | source input DEVICE
  source relay CALLID        relay of another radio-lxst station (radio_relay.py)
  relay                      relay: the origin, its state, the relay's own
  relays on|off              let Radio Relays put this station on air again (off by default)
  folders                    folders used before, numbered: source folder N (also remote and LXMF)
  inputs                     input devices
  switch                     put the source set on air now, listeners stay
  next                       next track (folder)
  seek M:SS                  jump in the track on air (folder)
Folder options (from the next track)
  shuffle on|off   fade on|off|SEC   mix on|off|SEC   trim on|off
  beatmix on|off|BEATS (8 16 32 64 128)   loop out on|off   loop in on|off
  loop beats 4|8|16   loop times 4|8|16
  jingles                    settings and the next one to play
  jingles on|off   jingles every N (1-99 tracks)   jingles order name|random
  jingles folder PATH        audio files played between the tracks (read again as they change)
  jingles show on|off        in the list as tracks (numbered, moved like them), or a clean list
  jingles fade tracks|short|none   in and out of a jingle: like the tracks, 0.3 s, or a clean cut
  jingles remove N           take out the jingle after track N, or skip the next one there
  jingles add N              a jingle at random from the folder after track N, in the list
  jingles minutes N          stream URL: a jingle every N minutes (1-240), the stream goes down under it
Playlist (TRACKS = numbers from list, 3-7, 2,5,9 or part of a name)
  list [FROM [COUNT]]        tracks, > = on air, ~ = mixing, * = played since start
  find TEXT                  tracks with TEXT in the name
  play TRACK                 play now (off air: goes on air with the folder)
  queue TRACKS               play after the track on air
  remove TRACKS              out of the list, files stay on disk
  clear yes                  empty the list (files stay, add the folder to get it back)
  move TRACKS up|down [N] | move TRACK to POS
  add PATH                   add a file or a folder from anywhere
  import PLAYLIST            add the tracks of a .m3u .m3u8 .pls .xspf .wpl .asx (skips URLs, missing, not supported)
  added                      files and folders added
  unadd N|PATH               forget an added file or folder
  exclude                    subfolders left out of the list
  exclude SUBFOLDER          leave a subfolder out (its name inside the folder, or its path), kept
  include N|SUBFOLDER        take a left out subfolder back
  unplayed TRACKS            clear the played mark
  reshuffle                  shuffle the list now
  sort KEY [desc]            KEY: name bpm len plays fresh last random
  bpm TRACKS                 analyse the BPM again
  check [all|stop|TRACKS]    broken files (silent parts, decode errors): not played, ! in list
  rescan                     read the folder again
  confirm on|off             ask before Play now / Next track changes the track on air (GUI)
Schedule (shows at set times, while on air)
  schedule                   the list and what is on / next
  schedule add DAYS HH:MM END PATH [SHOW NAME]   DAYS daily|mon-fri|sat-sun|mon,wed,...;
                             END HH:MM or "end" (when the file / every track of the folder has played)
  schedule remove|on|off N   schedule now N (start it now)   schedule stop (back to the station source)
  schedule put JSON          add or change a show (what the remote window sends; from afar only paths
                             in a known folder)
Output
  volume DB (-24..12)   limiter on|off   ceiling DB (-12..0)   normalize on|off|LUFS (-18..-8)
  show TEXT | show off       transmission name, before the track: "SHOW | track" (live)
  hide on|off                hide titles: listeners, chat, LXMF see only the show name
  name TEXT   slots N (0 = no limit)   quality steady|high (live)   phone60 on|off
  announce start on|off   announce every MIN (0 = off, min 20)   autostart on|off (GUI)
  lxmf on|off   lxmf every HOURS   lxmf admin on|off (commands by message from the admins)
  monitor on|off   monitor device NAME|default   outputs
Master out (before volume and limiter, live)
  master                     the chain and what it does now
  master on|off              the whole master DSP (limiter and normalize stay as they are)
  master presets | master preset NAME   a ready chain: Light Balanced Clear Modern Tape master Vinyl Soft Dance
                             Rock Ambient Talk CD quality Radio broadcast Streaming platform Multipurpose
  master lowcut on|off   master highcut on|off   (30 Hz, 20 kHz)
  master mono on|off|HZ (60..200)   bass in mono under HZ (default 120)
  master width PERCENT (0..200)   stereo width, 100 = as it is, 0 = mono
  master eq on|off | master eq PRESET | master eq G1 G2 G3 G4 G5 G6 G7   (60 150 400 1k 3k 6k 12k Hz, -12..12 dB)
                             presets: Flat Warm Bright Loudness Bass boost Voice Fix MP3
  master leveler on|off | master leveler target LUFS (-24..-8) | range DB (1..18) | speed slow|medium|fast
  master comp on|off | master comp PRESET (Gentle Radio Punchy Heavy)
  master comp thr DB | ratio N | attack MS | release MS | makeup DB   (any of them, one line)
  master comp bands 1|3      one compressor, or three bands (150 Hz, 3 kHz) with their own settings
  master mb PRESET (Gentle Radio Clear Loud) | master mb low|mid|high thr DB ratio N gain DB
  master deess on|off|DB (-50..-10)   de-esser threshold (default -30)
  master sat on|off | master sat DRIVE (0..100)
  master set KEY VALUE       one setting by name, VALUE as JSON (what the remote window sends)
  master save NAME [| DESC]  keep the chain on now as your own preset (in master presets)
  master export NAME [| DESC]   the chain on now as one line of text, to share
  master import TEXT|FILE    a shared preset: kept and put on air (FILE from the terminal only)
  master delete NAME         one of your own presets
Plugins (.py files in the plugins folder next to the settings)
  plugins                    each plugin: on or off, type, name, ms a frame, error
  plugins on|off NAME        one plugin on or off (audio plugins run after the master, before the limiter)
  plugins NAME               its settings and their values
  plugins set NAME KEY VALUE one setting (a number, on|off, one of its choices or a text)
  plugins apply NAME {JSON}  many settings at once: {"style": "Aurora", "seed": 42}
  plugins up|down NAME       order of the audio plugins
  plugins reload             read the folder again (new and changed files)
Lyrics (of the track on air)
  lyrics                     what the station found and where from, sent to players or not
  lyrics show                the whole text
  lyrics send on|off         players with Lyrics on get them from the station (not with hide on)
  lyrics again               look it up again (after adding a .lrc or a file in storage/lyrics)
  lyrics search [TEXT]       search LRCLIB by hand (no TEXT = the track on air), numbered
  lyrics pick N              use result N for the track on air, kept
Votes (likes and dislikes of the players)
  votes                      the track on air: likes, dislikes and who voted
  votes top | votes worst    most liked, most disliked (all time)
  votes on|off               players can vote (default on)
  votes clear all            forget every vote
Hearts and comments (of the players)
  hearts                     how many listeners gave the station a heart, the latest of them
  hearts clear all           forget every heart
  comments                   on|off, the latest 20 numbered (#N), on the station or on a track
  comments N                 the latest N (at most 200)
  comments on|off            players can give hearts and write comments (default on)
  comments del N             delete comment #N (players drop it too)
  comments clear all         delete every comment
Logo and covers (players show them as the station draws them)
  cover                      logo, effects, the cover on air, sent or not
  cover send on|off          send logo and covers to players (default on)
  cover logo PATH | cover logo name   a picture (png, jpg, gif, webp) or the station name with the icon (PATH from the terminal only)
  cover fx logo|track EFFECT   lkd, neon, dots, lcd, scan, ansi, original
  cover default PATH | cover default none   picture for tracks without one, else a grey record (PATH from the terminal only)
  art                          art plugin pictures: kept, backups
  art keep logo|cover [PLUGIN] keep the logo / cover the art plugin draws now (storage/covers/kept)
  art set logo|cover [PLUGIN]  keep it and use it now: logo, or cover of the folder on air
  art kept | art backups       the lists, newest first (N = number in the list, or the file name)
  art use N logo|default|folder   a kept one becomes logo, default cover or cover of the folder on air
  art delete N | art restore N    the old picture replaced by use goes to backups: restore puts it back
NomadNet page
  page                       page state, node address
  page on|off                serve it as a NomadNet node
  page announce MIN          minutes between node announces (default 360, min 60)
  page name TEXT | page name default   node name (default: the station name in capitals)
  page file on|off | page file PATH   also write it to a .mu file (PATH from the terminal only)
  page text TEXT             the About text (\\n = new line), page text clear
  page colors NAME           Sunset Ocean Neon Forest Amber Rainbow Ice Mono
  page center all|header     centre the whole page, or only the header and the footer
  page stats on|off   page top on|off (most played)   page chat on|off   page auto|custom (custom = the page edited by hand)
  page ifaces                interfaces of the RNS config
  page iface NAME on|off [ADDRESS]   show one (TCP server needs its public address, host or host:port)
  page show                  the page as served
RRC chat room
  chat                       room state, hub, who is in, last lines
  chat on|off                join the room on the hub
  chat hub HASH              the RRC hub (rrc.hub address)
  chat hubs                  hubs saved and heard
  chat hub save|forget [HASH]   keep a hub in the list or take it out (no HASH = the hub set)
  chat room NAME | chat room default   room name (default: the station name, letters and digits)
  chat topic TEXT | chat topic default   topic (default: the station name)
  chat lock on|off           only the station changes the topic
  chat np off|track|MIN      now playing in the room: never, each track, every MIN minutes (min 5)
  chat greet on|off          a line when a listener tunes in
  chat cmds on|off           answer !commands in the room (!help lists them)
  chat say TEXT              write in the room as the station (/... = hub command)
Replies (LXMF autoresponder and RRC room lines)
  replies                    keys, + = custom
  reply KEY                  show it
  reply KEY TEXT             set it (\\n = new line), reply KEY default = back to default"""


READ_ONLY = {"help", "status", "relay", "id", "listeners", "log", "list", "find", "added", "inputs", "outputs", "replies", "folders",
             "version", "banned"}
READ_ONLY_BARE = {"relays", "stats", "source", "volume", "name", "show", "hide", "schedule", "transmission", "admin", "page", "chat", "master", "lyrics", "plugins",
                  "remote", "web", "votes", "cover", "hearts", "comments", "check"}  # read only without arguments
# not by LXMF: quitting, paths on the station's disk, who is admin
REMOTE_BLOCKED = {"shutdown", "save", "add", "import", "unadd", "admin", "set_admin", "identity", "remote", "web"}
REMOTE_BARE = {"admin", "remote", "web"}  # blocked only with arguments
STREAMS = {"watch", "follow", "audiocheck"}  # keep sending until Enter: terminal only


HELP_KEYS = {"station": "Station", "source": "Source", "folder": "Folder", "playlist": "Playlist",
             "output": "Output", "schedule": "Schedule", "master": "Master", "page": "NomadNet", "nomadnet": "NomadNet",
             "chat": "RRC", "rrc": "RRC", "replies": "Replies", "reply": "Replies", "lyrics": "Lyrics", "plugins": "Plugins", "plugin": "Plugins", "votes": "Votes", "vote": "Votes",
             "hearts": "Hearts", "comments": "Hearts", "cover": "Logo", "covers": "Logo"}
HELP_INDEX = ("Station commands by LXMF (admin), one section at a time:\n"
              "  help station   help source   help folder   help playlist   help output\n"
              "  help schedule   help master   help plugins   help lyrics   help votes   help hearts   help cover\n"
              "  help page   help chat   help replies\n"
              "Also: info / link / subscribe / unsubscribe")


def help_section(text, key):
    """One section of the help (its title and lines), by a word: help master, help chat..."""
    want = HELP_KEYS.get(key.lower())
    if want is None:
        raise CtlError("help SECTION: " + " ".join(k for k in HELP_KEYS if k not in ("nomadnet", "rrc", "reply", "vote", "comments", "covers")))
    out, on = [], False
    for line in text.split("\n"):
        if line and not line.startswith(" "):
            on = line.split()[0] == want
        if on:
            out.append(line)
    return "\n".join(out)


SECRET_WORDS = ("token", "password", "passwd", "secret", "key", "apikey")


def log_line(line):
    """A command for the log: the value of a plugin's secret setting hidden, at most 300 characters."""
    w = line.split()
    if len(w) >= 5 and w[0].lower() == "plugins" and w[1].lower() == "set" \
            and any(s in w[3].lower() for s in SECRET_WORDS):
        return " ".join(w[:4] + ["***"])
    if len(w) >= 3 and w[0].lower() == "web" and w[1].lower() == "password":
        return "web password ***"
    line = line.strip()
    return line if len(line) <= 300 else line[:300] + "..."


def remote_help(header=True):
    keep = []
    for l in HELP.split("\n"):
        w = l.split()
        if w and w[0].replace("-", "_") in REMOTE_BLOCKED | STREAMS | {"quit"}:
            continue
        if w[:1] == ["source"] and "folder" in l:
            l = "  source url URL | source folder N|PATH (from folders) | source input DEVICE"
        keep.append(l)
    return ("Station commands by LXMF (admin). Also: info / link / subscribe / unsubscribe\n" if header else "") \
        + "\n".join(keep)


class CtlError(Exception):
    pass


def split_line(line):
    """Words, "quoted words" kept together; no backslash escapes (Windows paths)."""
    lex = shlex.shlex(line, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError as e:
        raise CtlError(f"cannot read the command: {e}")


def _unquote(t):
    """One pair of outer quotes off: a word with spaces comes quoted from --ctl."""
    t = (t or "").strip()
    return t[1:-1].strip() if len(t) > 1 and t[0] == t[-1] and t[0] in ("'", '"') else t


def _json_dict(t):
    try:
        d = json.loads(t)
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise CtlError('settings as {"name": value, ...}')
    return d


def _onoff(v):
    v = (v or "").lower()
    if v in ("on", "yes", "1", "true"):
        return True
    if v in ("off", "no", "0", "false"):
        return False
    raise CtlError("say on or off")


def _num(v, lo, hi, kind=float):
    try:
        x = kind(v)
    except (TypeError, ValueError):
        raise CtlError(f"not a number: {v}")
    if not lo <= x <= hi:
        raise CtlError(f"{v} is out of range {lo}..{hi}")
    return x


def _secs(v):
    try:
        parts = [float(p) for p in v.split(":")]
    except ValueError:
        raise CtlError(f"time as M:SS or seconds, not {v}")
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


SHOW_MAX = 48


def show_clean(v):
    return " ".join(str(v or "").split())[:SHOW_MAX]


def _mmss(s):
    s = int(s or 0)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Station:
    """What the GUI keeps in its widgets, for a station without GUI: settings, playlists, BPM cache."""

    def __init__(self, storage, s, settings_file=None, bpm=None, pl_cache=None):
        self.radio = None  # set once made: its log lines are caught from the start
        self.s = s
        self.settings_file = settings_file
        self.saves = False  # True = the GUI saves every change itself
        self.restart_fn = None  # (notify LXMF hash or None, new_identity) -> restarts the station
        self.shutdown_fn = None  # GUI: closes the window; None = stop_all
        self.storage = storage
        mastering.load_user_presets(storage)
        self.identity_path = os.path.join(storage, "identity")  # the file the station runs on
        self.resume = None  # (track, position) to start from after a restart
        self.asker = None  # LXMF hash of the admin running the command now
        self.log_lines = deque(maxlen=LOG_KEEP)
        self.log_seq = 0
        self.pl_cache = {} if pl_cache is None else pl_cache  # the GUI passes its own
        self.bpm = bpm or bpmdet.BpmCache(os.path.join(storage, bpmdet.BPM_FILE))
        self.jingles = rl.Jingles(s)  # one for every folder source: the count goes on across a switch
        filecheck.for_storage(storage).speech = self.jingles.is_jingle  # pauses in a jingle are not broken parts
        self.lock = threading.RLock()
        self.stop_all = threading.Event()
        self.schedule = sched.Scheduler(self)  # shows at set times, once the radio is set

    # log
    def add_log(self, line):
        self.log_lines.append(line)
        self.log_seq += 1

    # settings
    def set(self, **kv):
        """Change settings now and in the --settings file (only these keys: the rest stays as written)."""
        self.s.update(kv)
        if not self.settings_file:
            return
        try:
            with open(self.settings_file, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.update(kv)
        self._write(self.settings_file, d)

    @staticmethod
    def _write(path, d):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, path)

    def saved_note(self):
        return "" if self.settings_file or self.saves else " (until restart: station started without --settings)"

    # source
    def playlist_for(self, folder):
        folder = os.path.abspath(folder)
        pl = self.pl_cache.get(folder)
        if pl is None:
            pl = self.pl_cache[folder] = rl.Playlist(folder, os.path.join(self.radio.storage, rl.PLAYLIST_FILE),
                                                     self.s["shuffle"])
        pl.shuffle = self.s["shuffle"]
        return pl

    def playlist(self):
        """The playlist on air, else the one of the folder set."""
        src = self.radio.source
        if self.radio.on_air and src is not None and getattr(src, "playlist", None):
            return src.playlist
        folder = (self.s["folder"] or "").strip()
        return self.playlist_for(folder) if folder and os.path.isdir(folder) else None

    def folder_opts(self):
        s = self.s
        return {"shuffle": s["shuffle"], "fade": s["fade_s"] if s["fade_on"] else 0,
                "mix": s["mix_s"] if s["mix_on"] else 0, "trim": s["trim_silence"],
                "beats": s["beat_n"] if s["beat_on"] else 0, "loop_out": s["loop_out"], "loop_in": s["loop_in"],
                "loop_n": s["loop_n"], "loop_times": s["loop_times"]}

    def apply_folder_opts(self):
        src = self.radio.source
        if src is not None and getattr(src, "folder", None):
            for k, v in self.folder_opts().items():
                setattr(src, k, v)
            if src.playlist:
                src.playlist.shuffle = self.s["shuffle"]
        self.want_bpm()

    def want_bpm(self):
        # BPM and loudness only when something uses them (a Pi has better things to do)
        pl = self.playlist()
        if pl and (self.s["beat_on"] or self.s["norm_on"]):
            self.bpm.want(pl.items())

    def station_name(self):
        if self.s.get("mode") == "relay":
            import relay
            return relay.full_name(self.s.get("name"), self.s.get("relay_origin_name"))
        return self.s["name"] or "radio-lxst"

    def relay_link(self):
        """The link to the origin station (relay mode), made once."""
        import relay
        rel = getattr(self, "relay", None)
        if rel is None:
            rel = self.relay = relay.Relay(self, self.radio.identity, self.s["relay_id"])
        elif rel.call_id != self.s["relay_id"].strip().lower():
            rel.set_origin(self.s["relay_id"])
        return rel

    def make_source(self):
        s = self.s
        if s["mode"] == "relay":
            if not s["relay_id"].strip():
                raise CtlError("no origin station set: source relay CALLID")
            rel = self.relay_link()
            rel.want = True
            if not rel.ready():
                if rel.client.state in ("idle", "failed", "ended"):
                    rel.tune()
                raise CtlError("waiting for the origin station: on air by itself when it plays")
            return rel.source()
        if s["mode"] == "url":
            if not s["url"].strip():
                raise CtlError("no stream URL set: source url URL")
            return rl.Source(url=s["url"].strip(), jingles=self.jingles)
        if s["mode"] == "line":
            if not s["input_device"].strip():
                raise CtlError("no input device set: source input DEVICE (see inputs)")
            return rl.LineSource(s["input_device"].strip())
        folder = s["folder"].strip()
        if not os.path.isdir(folder):
            raise CtlError(f"folder not found: {folder or '(none set)'}")
        pl = self.playlist_for(folder)
        resume, self.resume = self.resume, None
        if resume:  # after a restart: the track that was on air, from where it was
            pl.play_now(resume[0])
        src = rl.Source(folder=folder, playlist=pl, resume=resume, bpm_of=self.bpm.get,
                        mix_log=os.path.join(self.radio.storage, rl.MIX_LOG_FILE),
                        norm=lambda: self.radio.norm_lufs, jingles=self.jingles, **self.folder_opts())
        self.want_bpm()
        return src

    def apply_output(self):
        r, s = self.radio, self.s
        r.announce_on_start = bool(s["announce_on_start"])
        r.announce_every_min = int(s["announce_every_min"])
        r.lxmf_every_h = int(s["lxmf_every_h"])
        r.slots = max(0, min(99, int(s["slots"])))
        if bool(s["lxmf_on"]) != r.lxmf_on:
            r.lxmf_on = bool(s["lxmf_on"])
        r.admin_on = bool(s.get("lxmf_admin", True))
        r.gain_db = max(-24.0, min(12.0, float(s["gain_db"])))
        r.limiter_on = bool(s["limiter_on"])
        r.limiter.ceiling_db = max(-12.0, min(0.0, float(s["limiter_ceiling_db"])))
        lo, hi = rl.NORM_LUFS
        r.norm_lufs = max(lo, min(hi, int(s["norm_lufs"]))) if s["norm_on"] else None
        r.master.configure(s)
        if r.plugins.folder:
            r.plugins.configure(s)
        else:
            r.plugins.open(plugins.default_folder(self.settings_file) if self.settings_file
                           else os.path.join(self.storage, "plugins"), s)
        rl.set_frame_ms(int(s["frame_ms"]))  # quality, live
        rl.set_phone_60(s["phone_60"])
        r.show_name = show_clean(s.get("show_name"))
        r.hide_titles = bool(s.get("hide_titles"))
        r.send_lyrics = bool(s.get("send_lyrics"))
        r.accept_votes = bool(s.get("accept_votes", True))
        r.accept_comments = bool(s.get("accept_comments", True))
        r.send_covers = bool(s.get("send_covers", True))
        r.logo_path = s.get("logo") or ""
        r.default_cover = s.get("default_cover") or ""
        r.logo_fx = covers.effect_key(s.get("logo_fx")) or "lkd"
        r.cover_fx = covers.effect_key(s.get("cover_fx")) or "original"
        r.allow_relay = bool(s.get("allow_relay"))
        if not r.on_air:
            r.name = self.station_name()

    def go_on_air(self):
        r = self.radio
        if r.on_air:
            return self.switch()
        if r.pending_source is not None:
            return "already waiting for the stamps, on air when ready"
        src = self.make_source()
        rl.set_frame_ms(int(self.s["frame_ms"]))
        r.name = self.station_name()
        r.start(src)
        return "on air" if r.on_air else "preparing stamps, on air when ready"

    def switch(self):
        if not self.radio.on_air:
            raise CtlError("off air: onair to start")
        src = self.make_source()
        o = self.folder_opts()
        self.radio.switch_source(src, o["mix"] or o["fade"])
        return f"switching to {rl.source_label(src)}"

    # one command line -> reply lines
    def run(self, line, who="terminal", remote=False, local=False):
        """local: the web page opened on this computer, which may also give paths of this computer."""
        raw = re.match(r"\s*(chat\s+say|chat\s+topic|page\s+text|page\s+name|master\s+set\s+\w+|master\s+(?:import|export|save|delete)|lyrics\s+search|show|transmission|name|reply\s+\w+|schedule\s+put|plugins\s+set\s+\S+\s+\S+|plugins\s+apply\s+\S+|art\s+(?:keep|set)\s+\w+\s+\S+|web\s+password)"
                       r"\s+(.+)", line, re.I | re.S)  # rest taken by slicing below: no backtracking on long spaces
        rest = raw.group(2).strip() if raw else ""
        args = raw.group(1).split() + [rest] if rest else split_line(line)  # free text: kept as typed
        if not args:
            return []
        cmd, a = args[0].lower(), args[1:]
        fn = getattr(self, "c_" + cmd.replace("-", "_"), None)
        if fn is None:
            raise CtlError(f"unknown command: {cmd} (help lists them)")
        if remote:
            if cmd == "help":  # by LXMF the whole help is over a message's size: an index, then one section
                if a:
                    return help_section(remote_help(header=False), a[0]).split("\n")
                return (HELP_INDEX if who.startswith("LXMF") else remote_help()).split("\n")
            low = [w.lower() for w in a]
            # the remote window (who "remote ...") may shut down when the owner allowed it from the terminal
            link_off = cmd == "shutdown" and not a and who.startswith("remote ") and self.s.get("remote_shutdown")
            here = local and (cmd in ("add", "import") or (cmd == "source" and low[:1] == ["folder"])
                              or (cmd == "cover" and low[:1] in (["logo"], ["default"])))
            if not here and ((cmd.replace("-", "_") in REMOTE_BLOCKED and (a or cmd not in REMOTE_BARE) and not link_off) \
                    or (cmd == "source" and low[:1] == ["folder"] and not self.known_folder(" ".join(a[1:]))) \
                    or (cmd == "page" and low[:1] == ["file"] and len(a) > 1 and low[1] not in ("on", "off")) \
                    or (cmd == "schedule" and low[:1] == ["add"]) \
                    or (cmd == "cover" and low[:1] in (["logo"], ["default"]) and len(a) > 1 and low[1] not in ("name", "none")) \
                    or (cmd == "master" and low[:1] == ["import"] and not _unquote(" ".join(a[1:])).startswith("{"))):
                raise CtlError(f"{log_line(line)}: only from the station's terminal")
            if cmd == "schedule" and low[:1] == ["put"] and not self._remote_show_ok(a[1:]):
                raise CtlError("from afar a show plays a known folder of the station (folders lists them), "
                               "or a file or folder inside one")
            if cmd == "lxmf" and [w for w in low if w != "admin"][:1] in (["off"], ["no"], ["0"], ["false"]):
                raise CtlError(f"{line.strip()}: only from the station's terminal (it would cut this channel)")
        if not (cmd in READ_ONLY or (cmd in READ_ONLY_BARE and not a) or (cmd == "reply" and len(a) == 1)):
            RNS.log(f"Control ({who}): {log_line(line)}", RNS.LOG_NOTICE)
        w = who.split()
        with self.lock:
            self.asker = w[1] if len(w) > 1 and w[0] == "LXMF" else None
            out = fn(a)
        if out is None:
            return []
        return out.split("\n") if isinstance(out, str) else list(out)

    # station
    def c_help(self, a):
        return help_section(HELP, a[0]) if a else HELP

    def c_status(self, a):
        r, s = self.radio, self.s
        snap = r.snapshot()
        if snap["waiting"]:
            state = f"PREPARING STAMPS {snap['stamps_done']}/{snap['stamps_total']}, on air when ready"
        else:
            state = "ON AIR " + _mmss(snap["uptime"]) if snap["on_air"] else "OFF AIR"
        out = [f"{r.name}  {state}"]
        src = r.shown_source
        if src is not None:
            out.append(f"source   {rl.source_label(src)} ({snap['source_state']})")
            np_ = r.now_playing_text(public=False) + ("  (hidden)" if r.hide_titles else "")
            pr = snap["progress"]
            out.append(f"playing  {np_}" + (f"  {_mmss(pr[0])} / {_mmss(pr[1])}" if pr else "")
                       + ("  MIXING" if snap["mixing"] else ""))
        else:
            out.append(f"source   {self._source_set()} (set, not on air)")
        out.append(f"listeners {snap['listeners']}" + (f"/{r.slots}" if r.slots else "") +
                   f"  peak {snap['peak']}  calls {snap['calls']}  sent {RNS.prettysize(snap['bytes'])}")
        out.append(f"buffer {snap['buffer_ms'] / 1000:.1f} s  packets {rl.PACKET_MS} ms  "
                   f"send late max {snap['late_ms']:.0f} ms (since the last status)")
        r.max_late = 0.0
        out.append(f"volume {r.gain_db:+.1f} dB  limiter " +
                   (f"on {r.limiter.ceiling_db:.1f} dB (now -{snap['reduction_db']:.1f})" if r.limiter_on else "off") +
                   "  normalize " + (f"{r.norm_lufs} LUFS" if r.norm_lufs is not None else "off"))
        comp = f"3 bands {s['master_mb']}" if int(s["master_comp_bands"]) == 3 else f"comp {s['master_comp']}"
        on = [n for k, n in (("master_low_cut", "low cut"), ("master_high_cut", "high cut"), ("master_eq_on", f"eq {s['master_eq']}"),
                             ("master_mono_bass", "mono bass"), ("master_agc_on", "leveler"), ("master_deess_on", "de-esser"),
                             ("master_comp_on", comp), ("master_sat_on", "saturator")) if s.get(k)]
        if s.get("master_width", 100) != 100:
            on.append(f"width {s['master_width']}%")
        if on and s.get("master_on", True):
            pre = s.get("master_preset", "Custom")
            out.append("master   " + (f"{pre}: " if pre != "Custom" else "") + ", ".join(on))
        out.append("folder   " + self._folder_opts_text())
        if s.get("jingle_on"):
            out.append("jingles  " + self._jingles_text())
        na = snap["next_announce"]
        out.append(f"announce every {r.announce_every_min} min" + (f", next in {_mmss(max(0, na))}" if na is not None else "")
                   + (f", now allowed in {_mmss(snap['announce_wait'])}" if snap["announce_wait"] else "")
                   + f"  at on air {'on' if r.announce_on_start else 'off'}")
        out.append(f"lxmf {'on, every ' + str(r.lxmf_every_h) + ' h' if r.lxmf_on else 'off'}  "
                   f"admin {'on' if r.admin_on else 'off'} ({len(sl.load_admins(r.storage))})  "
                   f"monitor {'on' if r.monitor else 'off'}")
        return out

    def audiocheck(self, seconds):
        """Master out over the last seconds: peaks, loudness, limiter, normalize."""
        r = self.radio
        t = time.strftime("[%H:%M:%S]")
        rows = r.meter_recent(seconds) if r.on_air else []
        if not rows:
            return [f"{t} off air" if not r.on_air else f"{t} on air, no audio yet"]

        def dbfs(v):
            return f"{20 * math.log10(v):5.1f}" if v > 1e-5 else " -inf"
        st = r.out_lufs()
        lu = bpmdet.lufs_of(sum(x[4] for x in rows) / len(rows))
        silent = sum(1 for x in rows if not x[1] and not x[2])
        out = [f"{t} peak L {dbfs(max(x[1] for x in rows))}  R {dbfs(max(x[2] for x in rows))} dBFS   "
               f"loudness {st:.1f} LUFS (3 s)" if st is not None else f"{t} peak L  -inf  R  -inf dBFS   loudness --"]
        rms = r.out_rms()
        out[0] += (f", {lu:.1f} LUFS ({seconds:g} s)" if lu is not None and seconds != 3 else "") + \
            (f", {rms:.1f} dB RMS (3 s)" if rms is not None else "") + \
            f"   volume {r.gain_db:+.1f} dB" + (f"   silent/gaps {silent * 100 // len(rows)}%" if silent else "")
        if r.limiter_on:
            act = [x[3] for x in rows if x[3] >= 0.05]
            out.append(f"  limiter on, ceiling {r.limiter.ceiling_db:.1f} dB: " +
                       (f"acting {len(act) * 100 / len(rows):.0f}% of the time, up to -{max(act):.1f} dB" if act else "idle"))
        else:
            out.append("  limiter off (peaks over 0 dBFS are clipped)")
        nm = r.norm_now()
        if r.norm_lufs is None:
            out.append("  normalize off")
        elif nm is None:
            out.append(f"  normalize {r.norm_lufs} LUFS: not for this source (folder tracks only)")
        elif nm["lufs"] is None:
            out.append(f"  normalize {nm['target']} LUFS: track loudness not measured yet, gain 0")
        else:
            g = nm["gain_db"]
            out.append(f"  normalize {nm['target']} LUFS: track {nm['lufs']:.1f} LUFS, " +
                       ("at the target, gain 0" if abs(g) < 0.05 else f"acting, gain {g:+.1f} dB") +
                       (f" (max boost, {nm['target'] - nm['lufs'] - g:.1f} dB short)" if nm["capped"] else "") +
                       (f" (set {r.norm_lufs}: from the next track)" if r.norm_lufs != nm["target"] else ""))
        return out

    def c_stats(self, a):
        if [w.lower() for w in a] == ["clear", "top"]:
            station_stats.clear_top(self.radio.storage)
            return "most played cleared: counting again from now"
        if a:
            raise CtlError("stats | stats clear top")
        v = self.radio.stats.view()
        out = station_stats.text(v["run"], v["all"])
        top = station_stats.top_tracks(self.radio.storage)
        if top:
            out += ["", "Most played"] + [f"{n:>5}x  {name}" for n, _, name in top]
        liked = self.radio.votes.top(10)
        if liked:
            out += ["", "Most liked"] + [f"{up:>4} up {down:>4} down  {name}" for up, down, name in liked]
        fans = self.radio.stats.top_listeners(10)
        if fans:
            out += ["", "Top listeners (who sent a name)"] + [f"{station_stats.dur(sec):>9}  {name}" for name, sec in fans]
        return out

    def c_cover(self, a):
        """Station logo and track covers: what is sent, the effects, the logo picture."""
        r, low = self.radio, [w.lower() for w in a]
        fx_list = ", ".join(k for k, _ in covers.EFFECTS)
        if low[:1] == ["send"] and len(a) == 2 and low[1] in ("on", "off"):
            self.set(send_covers=low[1] == "on")
            r.send_covers = self.s["send_covers"]
            return f"logo and covers {'sent to players' if r.send_covers else 'not sent'}" + self.saved_note()
        if low[:1] == ["fx"] and len(a) == 3 and low[1] in ("logo", "track"):
            k = covers.effect_key(a[2])
            if not k:
                raise CtlError(f"effects: {fx_list}")
            if low[1] == "logo":
                self.set(logo_fx=k)
                r.logo_fx = k
            else:
                self.set(cover_fx=k)
                r.cover_fx = k
            return f"{low[1]} effect {covers.EFFECT_NAMES[k]}" + self.saved_note()
        if low[:1] == ["logo"] and len(a) >= 2:
            if low[1] in ("name", "none"):
                self.set(logo="")
                r.logo_path = ""
                return "logo: the station name with the icon" + self.saved_note()
            path = _unquote(" ".join(a[1:]))
            if not os.path.isfile(path):
                raise CtlError(f"no such file: {path}")
            if not covers.load(path, 8, "fit"):
                raise CtlError(f"not a picture ffmpeg can read: {path}")
            dst = r.covers.save_logo(path)
            self.set(logo=dst)
            r.logo_path = dst
            return f"logo: {os.path.basename(path)} (copied to {dst})" + self.saved_note()
        if low[:1] == ["default"] and len(a) >= 2:
            if low[1] in ("none", "off") and len(a) == 2:
                self.set(default_cover="")
                r.default_cover = ""
                return "default cover: none (grey record)" + self.saved_note()
            path = _unquote(" ".join(a[1:]))
            if not os.path.isfile(path):
                raise CtlError(f"no such file: {path}")
            if not covers.load(path, 8, "fit"):
                raise CtlError(f"not a picture ffmpeg can read: {path}")
            dst = r.covers.save_logo(path, "default_cover")
            self.set(default_cover=dst)
            r.default_cover = dst
            return f"default cover: {os.path.basename(path)} (copied to {dst})" + self.saved_note()
        if a:
            raise CtlError(f"cover | cover send on|off | cover logo PATH|name | cover default PATH|none | "
                           f"cover fx logo|track EFFECT ({fx_list})")
        lg, cv = r.cover_ids()
        out = [f"logo and covers {'sent to players' if r.send_covers else 'not sent'}",
               f"logo: {r.logo_path or 'the station name with the icon'}, effect {covers.EFFECT_NAMES[r.logo_fx]}"
               + (f", {lg}" if lg else ""),
               f"track covers: effect {covers.EFFECT_NAMES[r.cover_fx]}"
               + (" (titles hidden: folder and default covers only)" if r.hide_titles else ""),
               f"default cover: {r.default_cover or 'none (grey record)'}",
               f"your covers: {os.path.join(r.storage, 'covers', 'tracks')} (file name = track name), "
               f"{os.path.join(r.storage, 'covers', 'folders')} (file name = folder name)"]
        if cv:
            d = r.covers.get(cv)
            size = len(d["f"]) + len(d.get("p") or b"") if d else 0
            out.append(f"on air: {cv}, {size} bytes")
        return out

    def c_art(self, a):
        """Pictures of the art plugin kept as real ones: keep, use as logo / default / folder cover, restore."""
        r, low = self.radio, [w.lower() for w in a]
        st = r.art_studio
        usage = ("art | art keep logo|cover [PLUGIN] | art set logo|cover [PLUGIN] | art kept | art use N logo|default|folder | art delete N | "
                 "art backups | art restore N")
        try:
            if low[:1] == ["keep"] and len(a) in (2, 3, 4) and low[1] in ("logo", "cover"):
                vals = _json_dict(a[3]) if len(a) == 4 else None
                return f"kept: {st.keep(low[1], a[2] if len(a) > 2 else None, vals)}"
            if low[:1] == ["set"] and len(a) in (2, 3, 4) and low[1] in ("logo", "cover"):
                if low[1] == "cover":
                    st.on_air_folder()  # none on air: said before a picture is kept
                vals = _json_dict(a[3]) if len(a) == 4 else None
                name = st.keep(low[1], a[2] if len(a) > 2 else None, vals)
                return self._art_put(st.path("kept", name), "logo" if low[1] == "logo" else "folder", name)
            if low == ["kept"]:
                names = st.kept()
                return [f"{i}  {n}" for i, n in enumerate(names, 1)] or ["nothing kept yet (art keep logo|cover)"]
            if low == ["backups"]:
                names = st.backups()
                return [f"{i}  {n}" for i, n in enumerate(names, 1)] or ["no backups"]
            if low[:1] == ["delete"] and len(a) == 2:
                name = st.pick("kept", a[1])
                st.delete(name)
                return f"deleted {name}"
            if low[:1] == ["use"] and len(a) == 3 and low[2] in ("logo", "default", "folder"):
                name = st.pick("kept", a[1])
                return self._art_put(st.path("kept", name), low[2], name)
            if low[:1] == ["restore"] and len(a) == 2:
                name = st.pick("backup", a[1])
                what, folder = st.backup_target(name)
                out = self._art_put(st.path("backup", name), what, name, folder)
                st.forget_backup(name)
                os.remove(st.path("backup", name))
                return out
        except (ValueError, OSError) as e:
            raise CtlError(str(e)) from None
        if a:
            raise CtlError(usage)
        p = r.plugins.art_p
        return [f"art plugin: {p.name if p else 'none on'}", f"kept: {len(st.kept())} in {st.kept_dir}",
                f"backups: {len(st.backups())} in {st.backup_dir}", usage]

    def _art_put(self, src, what, name, folder=""):
        """A kept or backup picture becomes the logo, the default cover or a folder's cover; the old one is backed up."""
        r, st = self.radio, self.radio.art_studio
        if what == "folder":
            folder = folder or st.on_air_folder()
            b = st.set_folder_cover(src, folder)
            note = self._art_uncover(what)
            r.covers.forget()  # the cover on air is looked up again
            _, info = st.now()
            track = info.get("path") if info and info["folder"] == folder else ""
            own = covers.find_cover(track, r.storage) if track else None
            if own and os.path.normcase(own) != os.path.normcase(st.folder_cover(folder) or ""):
                note += " (the track on air keeps its own cover)"
            return f"{name}: cover of the folder {folder}" + (f" (old one in backup: {b})" if b else "") + note
        b = st.backup_logo(what)
        dst = r.covers.save_logo(src, "logo" if what == "logo" else "default_cover")
        if what == "logo":
            self.set(logo=dst)
            r.logo_path = dst
        else:
            self.set(default_cover=dst)
            r.default_cover = dst
        note = self._art_uncover(what)
        r.covers.forget()
        return f"{name}: {'logo' if what == 'logo' else 'default cover'}" + (f" (old one in backup: {b})" if b else "") \
            + note + self.saved_note()

    def _art_uncover(self, what):
        """A picture just chosen must be seen: an art plugin on Every picture would draw over it."""
        h = self.radio.plugins
        p = h.art_p if h else None
        if p is None:
            return ""
        draw = p.values.get("draw")
        if what == "default":
            return "" if draw == "Logo only" else f" (seen only where {p.name} draws no cover: Draw = Logo only)"
        if p.values.get("use_on") != "Every picture" or draw == ("Covers only" if what == "logo" else "Logo only"):
            return ""
        vals = {"draw": "Covers only"} if what == "logo" and draw == "Logo and covers" else {"use_on": "Missing pictures"}
        h.set_params(self.s, p.file, vals)
        self.set(plugins=self.s["plugins"])
        k, v = next(iter(vals.items()))
        return f" ({p.name}: {'Draw' if k == 'draw' else 'Use on'} is now {v})"

    def c_hearts(self, a):
        """Hearts to the station: how many, who, clear."""
        r = self.radio
        if a:
            if [w.lower() for w in a] != ["clear", "all"]:
                raise CtlError("hearts | hearts clear all")
            r.hearts.clear()
            return "hearts cleared"
        rows = r.hearts.names()
        out = [f"hearts: {len(rows)}" + ("" if r.accept_comments else " (off: comments on to take them)")]
        out += [f"  {time.strftime('%d/%m %H:%M', time.localtime(t))}  {n or '(no name)'}" for n, t in rows[:20]]
        if len(rows) > 20:
            out.append(f"  ... and {len(rows) - 20} more")
        return out

    def c_comments(self, a):
        """Comments of the players: list, on/off, delete."""
        r, what = self.radio, (a[0].lower() if a else "")
        if what in ("on", "off") and len(a) == 1:
            self.set(accept_comments=what == "on")
            r.accept_comments = self.s["accept_comments"]
            return f"hearts and comments {'on' if r.accept_comments else 'off'}" + self.saved_note()
        if what in ("del", "delete"):
            try:
                n = int(a[1].lstrip("#"))
            except (IndexError, ValueError):
                raise CtlError("comments del N (N = the #number in the list)")
            if not r.comments.delete(n):
                raise CtlError(f"no comment #{n}")
            return f"comment #{n} deleted"
        if what == "clear":
            if [w.lower() for w in a[1:]] != ["all"]:
                raise CtlError("comments clear all (every comment is deleted)")
            r.comments.clear()
            return "comments cleared"
        n = 20
        if a:
            try:
                n = max(1, min(200, int(a[0])))
            except ValueError:
                raise CtlError("comments | comments N | comments on|off | comments del N | comments clear all")
        rows = r.comments.latest(n)
        out = [f"comments {'on' if r.accept_comments else 'off'}, hearts {r.hearts.count()}"]
        if not rows:
            return out + ["no comments yet"]
        for x in rows:
            on = f"track {x.get('tn') or '?'}" if x.get("k") else "station"
            when = time.strftime("%d/%m %H:%M", time.localtime(x.get("at", 0)))
            out.append(f"#{x['i']} {when} {x.get('w') or '(no name)'} on {on}:")
            out += [f"    {line}" for line in str(x.get("tx", "")).split("\n")]
        return out

    def c_votes(self, a):
        """Likes and dislikes: the track on air, the tops, on/off, clear."""
        r, what = self.radio, (a[0].lower() if a else "")
        if what in ("on", "off"):
            self.set(accept_votes=what == "on")
            r.accept_votes = self.s["accept_votes"]
            return f"votes {'on: players can like and dislike' if r.accept_votes else 'off'}" + self.saved_note()
        if what == "clear":
            if [w.lower() for w in a[1:]] != ["all"]:
                raise CtlError("votes clear all (every vote is forgotten)")
            r.votes.clear()
            return "votes cleared"
        if what in ("top", "worst"):
            rows = r.votes.top(20, worst=what == "worst")
            if not rows:
                return "no votes yet"
            return [f"{up:>4} up {down:>4} down  {name}" for up, down, name in rows]
        if a:
            raise CtlError("votes | votes top | votes worst | votes on|off | votes clear all")
        out = [f"votes {'on' if r.accept_votes else 'off'}"]
        vt = r.vote_track()
        if not vt:
            return out + ["nothing to vote on air now"]
        up, down = r.votes.counts(vt[0])
        out.append(f"on air: {vt[2]}: {up} up, {down} down")
        out += [f"  {'up  ' if v > 0 else 'down'}  {name or '(no name)'}" for v, name in r.votes.voters(vt[0])]
        return out

    def _folder_opts_text(self):
        s = self.s
        bits = [f"shuffle {'on' if s['shuffle'] else 'off'}",
                f"fade {str(s['fade_s']) + ' s' if s['fade_on'] else 'off'}",
                f"mix {str(s['mix_s']) + ' s' if s['mix_on'] else 'off'}",
                f"trim {'on' if s['trim_silence'] else 'off'}",
                f"beatmix {str(s['beat_n']) + ' beats' if s['beat_on'] else 'off'}"]
        if s["beat_on"] and (s["loop_out"] or s["loop_in"]):
            which = "+".join(w for w, on in (("out", s["loop_out"]), ("in", s["loop_in"])) if on)
            bits.append(f"loop {which} {s['loop_n']} beats x {s['loop_times']}")
        return "  ".join(bits)

    def _source_set(self):
        s = self.s
        return {"url": f"stream {s['url'] or '(none)'}", "folder": f"folder {s['folder'] or '(none)'}",
                "line": f"input {s['input_device'] or '(none)'}",
                "relay": f"relay of {s['relay_id'] or '(none)'}"}.get(s["mode"], s["mode"])

    def c_relays(self, a):
        """Whether Radio Relays may put this station on air again."""
        if a:
            self.set(allow_relay=_onoff(a[0]))
            self.apply_output()
        n = sum(1 for l in self.radio.listeners.values() if getattr(l, "relay", False) and l.state == "listening")
        return f"relays {'allowed' if self.s.get('allow_relay') else 'not allowed'}" + (f", {n} relaying now" if n else "") \
            + (self.saved_note() if a else "")

    def c_relay(self, a):
        """Relay mode: origin, its state, the relay's own."""
        if self.s.get("mode") != "relay":
            return "not a relay (source relay CALLID makes it one)"
        rel = getattr(self, "relay", None)
        if rel is None:
            return [f"relay off air  as {self.station_name()}", f"origin {self.s['relay_id']}  not tuned (onair)"]
        if a and a[0].lower() == "json":
            r = self.radio
            return json.dumps({"on": bool(r.on_air), "pending": r.pending_source is not None, "want": rel.want,
                               "name": self.station_name(), "own": self.s.get("name", ""),
                               "origin": rel.call_id, "origin_name": rel.origin_name, "origin_state": rel.origin_state(),
                               "track": rel.track()[0], "cid": r.identity_hash,
                               "listeners": sum(1 for l in r.listeners.values() if l.state == "listening"),
                               "slots": r.slots, "buffer": round(rel.feed.buffer_s, 1), "mon": bool(r.monitor)})
        return rel.status_lines()

    def c_onair(self, a):
        return self.go_on_air()

    c_start = c_onair

    def c_stop(self, a):
        r = self.radio
        if not r.on_air and r.pending_source is None:
            return "already off air"
        was_on = r.on_air
        r.stop()
        if was_on:
            r.going_off()
        return "off air"

    def c_announce(self, a):
        r = self.radio
        if a:
            return self._announce_set(a)
        r.name = self.station_name()
        if r.announce():
            return "announcing"
        return (f"held: one announce every {rl.ANNOUNCE_MIN_GAP // 60} min at most, "
                f"sent by itself in {_mmss(r.announce_wait())}")

    def _announce_set(self, a):
        if a[0] == "start" and len(a) == 2:
            self.set(announce_on_start=_onoff(a[1]))
            self.apply_output()
            return f"announce when going on air: {'on' if self.s['announce_on_start'] else 'off'}" + self.saved_note()
        if a[0] == "every" and len(a) == 2:
            m = int(_num(a[1], 0, 10080, int))
            m = max(rl.ANNOUNCE_MIN_EVERY, m) if m else 0
            self.set(announce_every_min=m)
            self.apply_output()
            return (f"announce every {m} min" if m else "periodic announce off") + self.saved_note()
        raise CtlError("announce | announce start on|off | announce every MIN")

    def c_id(self, a):
        r = self.radio
        return [f"call ID            {r.identity_hash}",
                f"LXST destination   {r.dest.hash.hex()}",
                f"station directory  {r.station.hash.hex()}",
                f"LXMF address       {r.lxmf_hash}" + ("" if r.lxmf_on else " (LXMF off)")]

    def _id_file(self, name):
        """A relative path goes in the identity folder: the station may run from another folder than this terminal."""
        return os.path.abspath(os.path.join(self.storage, os.path.expanduser(name)))

    def c_identity(self, a):
        r, path = self.radio, self.identity_path
        sub = a[0].lower() if a else ""
        if not a:
            return self.c_id([]) + [f"identity file      {path}"]
        if sub == "export" and len(a) == 2:
            dst = self._id_file(a[1])
            if os.path.exists(dst):
                raise CtlError(f"{dst} exists already: give a new file name")
            if dst.lower().endswith(".txt"):
                with open(dst, "w", encoding="ascii", newline="\n") as f:
                    f.write(rl.identity_text(r.identity) + "\n")
            else:
                r.identity.to_file(dst)
            return f"identity {r.identity_hash} exported to {dst}: keep it private"
        if sub == "import" and len(a) >= 2:
            src = self._id_file(a[1]) if len(a) == 2 else ""
            if src and os.path.isfile(src):
                with open(src, "rb") as f:
                    data = f.read(4097)
                ident = rl.identity_parse(data) if len(data) <= 4096 else None
            else:
                ident = rl.identity_parse(" ".join(a[1:]))
            if ident is None:
                raise CtlError("no identity there: a file, or text in raw hex, base32 or base64")
            if ident.hash == r.identity.hash:
                raise CtlError("that is the identity already in use")
            return self._id_swap(ident)
        if sub == "new" and len(a) == 1:
            return self._id_swap(RNS.Identity())
        raise CtlError("identity | identity export FILE | identity import FILE|TEXT | identity new")

    def _id_swap(self, ident):
        if self.restart_fn is None:
            raise CtlError("this station cannot restart itself")
        bak = rl.identity_replace(self.identity_path, ident)
        RNS.log(f"Identity {self.radio.identity_hash} saved in {bak}", RNS.LOG_NOTICE)

        def go():
            time.sleep(1)  # the reply goes out first
            self.restart_fn(None, True)
        threading.Thread(target=go, daemon=True).start()
        return [f"old identity saved in {bak}", f"new identity {ident.hash.hex()}, restarting: new Call ID and "
                "addresses, announce stamps made first (a few minutes)"]

    def c_listeners(self, a):
        snap = self.radio.snapshot()
        if not snap["rows"]:
            return "no listeners"
        out = []
        for n, row in enumerate(snap["rows"], 1):
            name = f" ({row['user']})" if row["user"] else ""
            sub = "  subscribed" if row["sub"] else ""
            if row["state"] == "listening":
                out.append(f"{n}  {row['id']}{name}  {row['app']}  {row['profile']}  {_mmss(row['time'])}  {row['kbps']:.1f} kbit/s"
                           f"  lost {row['lost']}{sub}")
            else:
                out.append(f"{n}  {row['id']}{name}  {row['app']}  {row['state']}{sub}")
        return out

    def _call_id(self, a, what):
        """N from the listeners list, or a call ID (32 hex)."""
        if len(a) != 1:
            raise CtlError(f"{what} N|CALLID (N from listeners)")
        v = a[0].strip("<>").lower()
        if v.isdigit():
            rows = self.radio.snapshot()["rows"]
            if not 1 <= int(v) <= len(rows):
                raise CtlError(f"no listener {v}: listeners lists them")
            v = rows[int(v) - 1]["id"]
        if len(v) != 32 or any(c not in "0123456789abcdef" for c in v):
            raise CtlError("CALLID = the listener's identity hash, 32 hex characters")
        return v

    def c_kick(self, a):
        cid = self._call_id(a, "kick")
        hit = self.radio.kick(cid)
        return f"kicked {', '.join(hit)}" if hit else f"{cid} is not listening"

    def c_ban(self, a):
        cid = self._call_id(a, "ban")
        if cid == self.radio.identity_hash:
            raise CtlError("that is this station")
        hit = self.radio.kick(cid, ban=True)
        return f"banned {cid}" + (f", cut off: {', '.join(hit)}" if hit else "")

    def c_unban(self, a):
        cid = self._call_id(a, "unban")
        return f"unbanned {cid}" if self.radio.unban(cid) else f"{cid} is not banned"

    def c_banned(self, a):
        return sorted(self.radio.banned) or "nobody banned"

    def c_restart(self, a):
        if self.restart_fn is None:
            raise CtlError("this station cannot restart itself")
        notify = self.asker

        def go():
            time.sleep(1)  # the reply is queued first
            rl.restart_flush(self.radio)
            self.restart_fn(notify)
        threading.Thread(target=go, daemon=True).start()
        return ("restarting: listeners cut off for a few seconds, no new announce"
                + (", you get a message when it is back" if notify else ""))

    # NomadNet page
    def start_page(self):
        """Once the radio is set: the page node, on if the settings say so."""
        import station_page
        self.radio.page = station_page.PageNode(self.radio, self.s)
        self.radio.page.apply(startup=True)

    def start_chat(self):
        """Once the radio is set: the RRC room, joined if the settings say so."""
        import station_rrc
        self.radio.chat = station_rrc.StationChat(self.radio, self.s)
        if self.s.get("chat_on") and not self.s.get("chat_room"):
            self.set(chat_room=self.radio.chat.room)  # fixed now: a new station name keeps the room
        self.radio.chat.apply()

    def chat_state(self, lines=8):
        import station_rrc as sr
        ch, s = self.radio.chat, self.s
        out = [f"RRC chat {'on' if s['chat_on'] else 'off'}: {ch.status_text()}",
               f"hub {sr.hub_hash(s['chat_hub']) or '(none)'}  room #{ch.room}"
               + ("" if s.get("chat_room") else " (from the station name)"),
               f"topic {ch.topic_wanted()}" + (" (locked)" if s.get("chat_topic_lock", True) else "")
               + (f", on the hub now: {ch.topic}" if ch.joined and ch.topic != ch.topic_wanted() else ""),
               "now playing " + {"off": "off", "track": "each track"}.get(s.get("chat_np"), f"every {s.get('chat_np_min')} min")
               + f", greet new listeners {'on' if s.get('chat_greet') else 'off'}"
               + f", !commands {'on' if s.get('chat_cmds', True) else 'off'}"]
        if ch.joined:
            out.append("in the room: " + (", ".join(n for n, _ in ch.members) or "-"))
        for _, t, kind, nick, text in list(ch.lines)[-lines:]:
            who = {"msg": f"<{nick}> ", "me": f"<{nick}> ", "auto": f"<{nick}> ", "action": f"* {nick} ",
                   "join": f"{nick} ", "part": f"{nick} "}.get(kind, "-- ")
            out.append(f"{time.strftime('%H:%M', time.localtime(t))} {who}{text}")
        return out

    def c_chat(self, a):
        import station_rrc as sr
        s, ch = self.s, self.radio.chat
        low = [w.lower() for w in a]
        if not a:
            return self.chat_state()
        k = low[0]
        if k in ("on", "off") and len(a) == 1:
            self.set(chat_on=k == "on")
            if k == "on" and not s.get("chat_room"):
                self.set(chat_room=ch.room)  # fixed now: a new station name keeps the room
            ch.apply()
            return f"RRC chat {k}" + ("" if sr.hub_hash(s["chat_hub"]) or k == "off" else ": set the hub (chat hub HASH)")
        if k == "hub" and len(a) == 2 and low[1] not in ("save", "forget"):
            h = sr.hub_hash(a[1])
            if not h:
                raise CtlError("chat hub HASH: the hub's rrc.hub address, 32 hex")
            self.set(chat_hub=h)
            ch.apply()
            return f"hub {h}"
        if k == "hubs" and len(a) == 1:
            return ch.hub_choices() or ["no hub saved or heard yet"]
        if k == "hub" and len(a) in (2, 3) and low[1] in ("save", "forget"):
            h = sr.hub_hash(a[2] if len(a) == 3 else s["chat_hub"])
            if not h:
                raise CtlError("chat hub save|forget [HASH]: no hub set, give its address")
            hubs = [x for x in s.get("chat_hubs") or [] if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
            if low[1] == "forget":
                if len(hubs) == len(s.get("chat_hubs") or []):
                    return f"hub {h} was not in the saved list"
                self.set(chat_hubs=hubs)
                return f"hub {h} taken out of the saved list"
            name = (ch.hub_name if ch.want and ch.want[0] == h else "") or ch.heard.get(h, {}).get("name", "")
            self.set(chat_hubs=[{"hash": h, "name": name}] + hubs)
            return f"hub {h} saved in the list" + (f" ({name})" if name else "")
        if k == "room" and len(a) >= 2:
            r = "" if low[1] == "default" else sr.norm_room(" ".join(a[1:]))
            self.set(chat_room=r)
            ch.apply()
            return f"room #{ch.room}"
        if k == "topic" and len(a) >= 2:
            self.set(chat_topic="" if low[1] == "default" and len(a) == 2 else " ".join(a[1:])[:200])
            ch.apply()
            return f"topic {ch.topic_wanted()}" + ("" if ch.owner or not ch.joined else " (not the station's room: not set)")
        if k == "lock" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_topic_lock=low[1] == "on")
            ch.apply()
            return f"topic lock {low[1]}"
        if k == "np" and len(a) == 2:
            if low[1] in ("off", "track"):
                self.set(chat_np=low[1])
            else:
                try:
                    m = max(sr.NP_MIN, int(low[1]))
                except ValueError:
                    raise CtlError("chat np off|track|MIN")
                self.set(chat_np="every", chat_np_min=m)
            return "now playing " + {"off": "off", "track": "each track"}.get(s["chat_np"], f"every {s['chat_np_min']} min")
        if k == "greet" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_greet=low[1] == "on")
            return f"greet new listeners {low[1]}"
        if k == "cmds" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_cmds=low[1] == "on")
            ch.apply()  # the topic says it
            return f"!commands in the room {low[1]}"
        if k == "say" and len(a) >= 2:
            if not ch.joined:
                raise CtlError("not in the room now: " + ch.status_text())
            threading.Thread(target=ch.say, args=(" ".join(a[1:]),), daemon=True).start()  # waits its gap: not in Tk
            return "sent"
        raise CtlError("chat | chat on|off | chat hub HASH | chat hubs | chat hub save|forget [HASH] | chat room NAME|default | "
                       "chat topic TEXT|default | chat lock on|off | chat np off|track|MIN | chat greet on|off | chat cmds on|off | chat say TEXT")

    def page_state(self):
        import station_page as sp
        pg, s = self.radio.page, self.s
        out = [f"NomadNet node {'on' if s['page_node'] else 'off'}: {pg.node_hash}"
               + (f", {pg.served} pages served" if pg.served else "")
               + (f"  ({pg.stamp_text()})" if s["page_node"] and pg.stamp_text() else ""),
               f"node name {pg.node_name()}" + ("" if s.get("page_name") else " (the station name)"),
               f"page file {'on' if s['page_file_on'] else 'off'}: {s['page_file'] or '(no path)'}"
               + (f" (error: {pg.file_error})" if pg.file_error else ""),
               f"page {'edited by hand' if s['page_custom'] else 'automatic'}, colors {s['page_colors']}, "
               f"stats {'on' if s['page_stats'] else 'off'}, most played {'on' if s.get('page_top') else 'off'}, "
               f"centred {'all' if s.get('page_center_all') else 'header and footer'}",
               f"announce every {pg.every_min} min" + (
                   f", last {time.strftime('%H:%M', time.localtime(self.radio.last_page_announce))}"
                   if self.radio.last_page_announce else ""),
               f"visits today {pg.visits.today}, total {pg.visits.total}",
               "about: " + ((s["page_about"] or "(empty)").replace("\n", " / ")[:120])]
        shown = [n for n, v in (s.get("page_ifaces") or {}).items() if v.get("show")]
        out.append("interfaces shown: " + (", ".join(shown) or "none"))
        if s["page_custom"] and sp.load_custom(self.radio.storage) is None:
            out.append("no page edited by hand yet: the automatic one is served")
        return out

    def c_page(self, a):
        import station_page as sp
        s = self.s
        low = [w.lower() for w in a]
        if not a:
            return self.page_state()
        k = low[0]
        if k in ("on", "off") and len(a) == 1:
            self.set(page_node=k == "on")
            self.radio.page.apply()
            if k == "on":
                return [f"NomadNet page on: node {self.radio.page.node_hash}",
                        "announced once its stamp is ready (first time only: a few minutes), page shows where it is"]
            return "NomadNet page off"
        if k == "file":
            if len(a) == 2 and low[1] in ("on", "off"):
                if low[1] == "on" and not s["page_file"]:
                    raise CtlError("no file set: page file PATH (from the station's terminal)")
                self.set(page_file_on=low[1] == "on")
                if low[1] == "on":
                    ok = self.radio.page.write_file()
                    return f"page file on: {s['page_file']}" + ("" if ok else f" (not written: {self.radio.page.file_error})")
                return "page file off"
            if len(a) >= 2:
                path = os.path.abspath(os.path.expanduser(" ".join(a[1:])))
                self.set(page_file=path)
                return f"page file {path}" + ("" if s["page_file_on"] else " (page file on to write it)")
            raise CtlError("page file on|off | page file PATH")
        if k == "name" and len(a) >= 2:
            name = " ".join(a[1:]).strip()
            self.set(page_name="" if name.lower() == "default" else name[:48])
            return f"node name {self.radio.page.node_name()} (sent with the next announce)"
        if k == "text":
            text = " ".join(a[1:])
            text = "" if text.lower() == "clear" else text.replace("\\n", "\n")[:2000]
            self.set(page_about=text)
            return "about text cleared" if not text else f"about text set ({len(text)} characters)"
        if k in ("colors", "colours") and len(a) == 2:
            name = {n.lower(): n for n in sp.PALETTES}.get(low[1])
            if not name:
                raise CtlError("colors: " + " ".join(sp.PALETTES))
            self.set(page_colors=name)
            return f"page colors {name}"
        if k == "stats" and len(a) == 2:
            self.set(page_stats=_onoff(a[1]))
            return f"page stats {'on' if s['page_stats'] else 'off'}"
        if k == "top" and len(a) == 2:
            self.set(page_top=_onoff(a[1]))
            return f"most played on the page {'on' if s['page_top'] else 'off'}" + \
                (" (with the station stats)" if s["page_top"] and not s["page_stats"] else "")
        if k == "chat" and len(a) == 2:
            self.set(page_chat=_onoff(a[1]))
            return f"RRC chat on the page {'on' if s['page_chat'] else 'off'}"
        if k in ("center", "centre") and len(a) == 2 and low[1] in ("all", "header"):
            self.set(page_center_all=low[1] == "all")
            return "page centred: " + ("all of it" if s["page_center_all"] else "header and footer only")
        if k == "announce" and len(a) == 2:
            try:
                m = int(a[1])
            except ValueError:
                raise CtlError(f"page announce MIN (min {sp.ANNOUNCE_MIN})")
            self.set(page_announce_min=sp.announce_min(m))
            return f"node announced every {s['page_announce_min']} min"
        if k in ("auto", "custom") and len(a) == 1:
            if k == "custom" and sp.load_custom(self.radio.storage) is None:
                raise CtlError("no page edited by hand yet (Edit page in the station window)")
            self.set(page_custom=k == "custom")
            return f"page {'edited by hand' if k == 'custom' else 'automatic'}"
        if k == "ifaces":
            have = sp.interfaces()
            if not have:
                return "no TCP or RNode interface in the RNS config"
            want = s.get("page_ifaces") or {}
            return [f"{'+' if (want.get(i['name']) or {}).get('show') else '-'} {i['name']}: {i['detail']}"
                    + (f"  address {want[i['name']].get('host')}" if (want.get(i['name']) or {}).get('host') else "")
                    for i in have] + ["+ = shown on the page"]
        if k == "iface" and len(a) >= 3:
            on = _onoff(a[-1]) if low[-1] in ("on", "off") else None
            host = None
            if on is None and len(a) >= 4 and low[-2] in ("on", "off"):
                on, host = _onoff(a[-2]), a[-1]
                name = " ".join(a[1:-2])
            elif on is not None:
                name = " ".join(a[1:-1])
            else:
                raise CtlError("page iface NAME on|off [ADDRESS]")
            names = {i["name"].lower(): i for i in sp.interfaces()}
            i = names.get(name.lower())
            if not i:
                raise CtlError(f"no interface {name}: page ifaces lists them")
            want = {n: dict(v) for n, v in (s.get("page_ifaces") or {}).items()}
            cur = want.setdefault(i["name"], {})
            cur["show"] = on
            if host is not None:
                cur["host"] = host
            self.set(page_ifaces=want)
            note = ""
            if on and i["kind"] == "TCP" and not cur.get("host"):
                note = " (not shown until it has its public address: page iface NAME on HOST[:PORT])"
            return f"{i['name']} {'shown' if on else 'hidden'}" + note
        if k == "show":
            return sp.render(self.radio, s)
        raise CtlError("page | page on|off | page file on|off|PATH | page text TEXT | page colors NAME | "
                       "page stats on|off | page top on|off | page chat on|off | page center all|header | page announce MIN | page auto|custom | page ifaces | page iface NAME on|off [ADDRESS] | page show")

    def c_version(self, a):
        import update_check
        import LXMF
        try:
            from importlib.metadata import version
            lxst = version("lxst")  # the package has no __version__
        except Exception:
            lxst = "?"
        out = [f"radio-lxst {rl.__version__}  (Python {sys.version.split()[0]}, RNS {RNS.__version__}, "
               f"LXMF {getattr(LXMF, '__version__', '?')}, LXST {lxst}, {sys.platform})"]
        last = update_check.LAST  # checked in the background every 12 h
        v = last.get("v")
        if not last:
            out.append("GitHub: not checked yet")
        elif v is None:
            out.append("GitHub: not reachable at the last check")
        elif update_check.newer(v, rl.__version__):
            out.append(f"GitHub: {v} is out, {update_check.REPO_URL}")
        else:
            out.append(f"GitHub: {v}, up to date")
        return out

    def c_log(self, a):
        n = int(_num(a[0], 1, LOG_KEEP, int)) if a else 30
        return list(self.log_lines)[-n:] or "log empty"

    def c_save(self, a):
        if len(a) != 1:
            raise CtlError("save FILE")
        path = os.path.abspath(os.path.expanduser(a[0]))
        try:
            self._write(path, self.s)
        except OSError as e:
            raise CtlError(f"not saved: {e}")
        return f"saved to {path}, start with --settings {path}"

    def c_admin(self, a):
        storage = self.radio.storage
        admins = set(sl.load_admins(storage))
        if a:
            if len(a) != 2 or a[0].lower() not in ("add", "remove", "del"):
                raise CtlError("admin | admin add HASH | admin remove HASH")
            h = a[1].strip("<>").lower()
            if len(h) != 32 or any(c not in "0123456789abcdef" for c in h):
                raise CtlError("HASH = the LXMF address, 32 hex characters (Sideband: My Identity, LXMF address)")
            if a[0].lower() == "add":
                if h in admins:
                    return f"{h} is already admin"
                admins.add(h)
            elif h not in admins:
                return f"{h} is not admin"
            else:
                admins.discard(h)
            try:
                sl.save_admins(storage, admins)
            except OSError as e:
                raise CtlError(f"not saved: {e}")
            if self.radio.lx:
                self.radio.lx.admins = set(admins)
                if self.radio.lxmf_on:
                    self.radio.lx.admin_notice(h, a[0].lower() == "add")
        out = [f"admin: {sl.who(bytes.fromhex(h))}" for h in sorted(admins)] or ["no admins"]
        if admins and not self.radio.lxmf_on:
            out.append("LXMF is off: lxmf on to take commands by message")
        return out

    def c_set_admin(self, a):
        if len(a) != 1:
            raise CtlError("set-admin HASH")
        return self.c_admin(["add", a[0]])

    def c_shutdown(self, a):
        def go():
            time.sleep(1.5)  # the reply reaches a remote asker first
            (self.shutdown_fn or self.stop_all.set)()
        threading.Thread(target=go, daemon=True).start()
        return "shutting down"

    def c_remote(self, a):
        if a:
            if len(a) != 2 or a[0].lower() != "shutdown":
                raise CtlError("remote | remote shutdown on|off")
            self.set(remote_shutdown=_onoff(a[1]))
        return ("remote control window: everything but terminal-only commands, folders from the folders list; "
                f"shutdown {'allowed' if self.s.get('remote_shutdown') else 'not allowed'}") + (self.saved_note() if a else "")

    def c_web(self, a):
        import station_web
        low = [w.lower() for w in a]
        if low[:1] == ["password"]:
            pw = _unquote(a[1]) if len(a) == 2 else ""
            if len(pw) < station_web.PW_MIN:
                raise CtlError(f"web password TEXT: at least {station_web.PW_MIN} characters")
            self.set(web_pw=station_web.hash_password(pw))
            station_web.forget_sessions(self.storage)  # a new password: every browser logs in again
        elif low == ["logout"]:
            station_web.forget_sessions(self.storage)
        elif low[:1] == ["port"] and len(a) == 2:
            self.set(web_port=_num(a[1], 1024, 65535, int))
        elif low[:1] == ["lan"] and len(a) == 2:
            self.set(web_lan=_onoff(a[1]))
        elif len(a) == 1:
            on = _onoff(a[0])
            if on and not self.s.get("web_pw"):
                raise CtlError("web password TEXT first")
            self.set(web_on=on)
        elif a:
            raise CtlError("web | web on|off | web port N | web lan on|off | web password TEXT | web logout")
        web = getattr(self.radio, "web", None) if self.radio else None
        state = web.apply() if web else ("on at the next start" if self.s.get("web_on") else "off")
        return (f"web control page: {state}; port {self.s.get('web_port')}, "
                + ("other computers too" if self.s.get("web_lan") else "this computer only")
                + f", password {'set' if self.s.get('web_pw') else 'not set'}") + (self.saved_note() if a else "")

    def remember_folder(self, path):
        """Kept in the settings (newest first, 20 at most): a remote can go back to it."""
        path = os.path.abspath(path)
        old = [p for p in self.s.get("folders_known") or [] if isinstance(p, str)]
        if old[:1] != [path]:
            self.set(folders_known=([path] + [p for p in old if p != path])[:20])

    def known_folders(self):
        """The folder set, the ones used before, the ones with a saved playlist: what a remote may pick."""
        out = []
        cur = self.s.get("folder") or ""
        if cur and os.path.isdir(cur):
            out.append(os.path.abspath(cur))
            if os.path.abspath(cur) not in (self.s.get("folders_known") or []):
                self.remember_folder(cur)
        for p in self.s.get("folders_known") or []:
            if isinstance(p, str) and os.path.abspath(p) not in out and os.path.isdir(p):
                out.append(os.path.abspath(p))
        try:
            with open(os.path.join(self.storage, rl.PLAYLIST_FILE), encoding="utf-8") as f:
                saved = json.load(f).get("folders", {})
        except (OSError, ValueError, AttributeError):
            saved = {}
        for p in sorted(saved, key=lambda k: saved[k].get("t", 0) if isinstance(saved[k], dict) else 0, reverse=True):
            p = os.path.abspath(p)
            if p not in out and os.path.isdir(p):
                out.append(p)
        return out

    def known_folder(self, arg):
        """Path of N or of a path in known_folders(), None otherwise."""
        arg = arg.strip()
        known = self.known_folders()
        if arg.isdigit():
            return known[int(arg) - 1] if 1 <= int(arg) <= len(known) else None
        p = os.path.abspath(os.path.expanduser(arg)) if arg else ""
        return p if p in known else None

    def c_folders(self, a):
        known = self.known_folders()
        if not known:
            return "no folders yet: source folder PATH from the terminal"
        cur = os.path.abspath(self.s["folder"]) if self.s.get("folder") else ""
        src = self.radio.source
        air = os.path.abspath(src.folder) if self.radio.on_air and src is not None and getattr(src, "folder", None) else ""
        return [f"{i:>2}  {p}" + ("  (on air)" if p == air else "  (set)" if p == cur else "")
                for i, p in enumerate(known, 1)]

    # source
    def c_source(self, a):
        if not a:
            return self._source_set() + ("  (on air: " + rl.source_label(self.radio.source) + ")"
                                         if self.radio.on_air and self.radio.source else "")
        kind, rest = a[0].lower(), " ".join(a[1:]).strip()
        if not rest:
            raise CtlError("source url URL | source folder PATH | source input DEVICE")
        if kind == "url":
            self.set(mode="url", url=rest)
        elif kind == "folder":
            path = self.known_folder(rest) if rest.isdigit() else os.path.abspath(os.path.expanduser(rest))
            if path is None:
                raise CtlError(f"no folder {rest}: folders lists them")
            if self.s.get("folder") and os.path.isdir(self.s["folder"]):
                self.remember_folder(self.s["folder"])
            self.remember_folder(path)
            if not os.path.isdir(path):
                raise CtlError(f"folder not found: {path}")
            self.set(mode="folder", folder=path)
            self.playlist_for(path)
        elif kind in ("input", "line"):
            self.set(mode="line", input_device=rest)
        elif kind == "relay":
            try:
                if len(bytes.fromhex(rest)) != 16:
                    raise ValueError
            except ValueError:
                raise CtlError("source relay CALLID: the Call ID of the origin station (32 hex)")
            self.set(mode="relay", relay_id=rest.lower(), relay_origin_name="")
            if getattr(self, "relay", None):
                self.relay.set_origin(rest)
        else:
            raise CtlError("source url URL | source folder PATH | source input DEVICE")
        what = "switch to put it on air now" if self.radio.on_air else "onair to start"
        return f"source set: {self._source_set()} ({what})" + self.saved_note()

    def c_inputs(self, a):
        return rl.list_inputs() or "no input devices found"

    def c_switch(self, a):
        return self.switch()

    def c_next(self, a):
        src = self.radio.source
        if not (self.radio.on_air and src is not None and src.folder):
            raise CtlError("next works with a folder on air")
        src.skip()
        return "next track"

    def c_seek(self, a):
        src = self.radio.source
        if not (self.radio.on_air and src is not None and src.folder and hasattr(src, "seek")):
            raise CtlError("seek works with a folder on air")
        if len(a) != 1:
            raise CtlError("seek M:SS")
        t = _secs(a[0])
        src.seek(t)
        return f"seek to {_mmss(t)} (see the log if a mix is playing)"

    # folder options
    def _folder_set(self, **kv):
        self.set(**kv)
        self.apply_folder_opts()
        return "folder  " + self._folder_opts_text() + self.saved_note()

    def c_shuffle(self, a):
        return self._folder_set(shuffle=_onoff(a[0] if a else ""))

    def _secs_opt(self, a, on_key, s_key):
        if not a:
            raise CtlError("on, off or seconds (1-30)")
        if a[0].replace(".", "").isdigit():
            return self._folder_set(**{on_key: True, s_key: int(_num(a[0], 1, 30))})
        return self._folder_set(**{on_key: _onoff(a[0])})

    def c_fade(self, a):
        return self._secs_opt(a, "fade_on", "fade_s")

    def c_mix(self, a):
        return self._secs_opt(a, "mix_on", "mix_s")

    def c_trim(self, a):
        return self._folder_set(trim_silence=_onoff(a[0] if a else ""))

    def _jingles_text(self):
        s, jg = self.s, self.jingles
        n = len(jg.files())
        d = jg.folder()
        head = (f"on, every {jg.every()} tracks or {jg.minutes()} min on a stream, {jg.order()}" if s.get("jingle_on") else "off") + \
            f", {'shown' if s.get('jingle_show', True) else 'hidden'} in the playlist"
        where = (f"{d} ({n} file{'' if n == 1 else 's'})" if d and os.path.isdir(d) else
                 f"{d} (not found)" if d else "no folder set")
        nxt = jg.upcoming(1) if s.get("jingle_on") and n else []
        left = max(0, jg.every() - jg.count)
        pl = self.playlist() if jg.listed() else None
        if pl is not None:
            hit = jg.next_listed(pl)
            nxt, left = ([hit[0]], hit[1]) if hit else ([], 0)
        return f"{head}  folder {where}" + (f"  next: {jg.name(nxt[0])} after {left} track{'' if left == 1 else 's'}"
                                            if nxt else "")

    def c_jingles(self, a):
        usage = "jingles on|off | every N (1-99) | folder PATH | order name|random | show on|off | remove N | add N | minutes N"
        if not a:
            return "jingles  " + self._jingles_text()
        k, rest = a[0].lower(), " ".join(a[1:]).strip()
        if k in ("on", "off") and len(a) == 1:
            if k == "on" and not self.jingles.files():
                raise CtlError("no audio files in the jingle folder: jingles folder PATH first")
            if k == "on" and not self.s.get("jingle_on"):
                self.jingles.reset()
            self.set(jingle_on=k == "on")
        elif k == "every" and rest.isdigit():
            self.set(jingle_every=int(_num(rest, 1, 99)))
        elif k == "folder" and rest:
            path = os.path.abspath(os.path.expanduser(rest))
            if not os.path.isdir(path):
                raise CtlError(f"folder not found: {path}")
            self.set(jingle_folder=path)
        elif k in ("minutes", "min") and rest.isdigit():
            self.set(jingle_min=int(_num(rest, 1, 240)))
        elif k == "order" and rest.lower() in rl.JINGLE_ORDERS:
            self.set(jingle_order=rest.lower())
        elif k == "fade" and rest.lower() in rl.JINGLE_FADES:
            self.set(jingle_fade=rest.lower())
        elif k == "show" and rest:
            self.set(jingle_show=_onoff(rest))
        elif k == "remove" and rest.isdigit():
            pl = self._pl()
            n = int(rest)
            if n > len(pl.items()):
                raise CtlError(f"no track {n}: the list has {len(pl.items())}")
            src = self.radio.source if self.radio.on_air else None
            err = self.jingles.remove_at(pl, n - 1, src)
            if err:
                raise CtlError(err)
            return f"removed the jingle after track {n}" if n else "removed the jingle before the first track"
        elif k == "add" and rest.isdigit():
            pl, n = self._pl(), int(rest)
            items = pl.items()
            if not 1 <= n <= len(items):
                raise CtlError(f"no track {n} (1..{len(items)})")
            f = self.jingles.random_new(items)
            if not f:
                raise CtlError("no audio files in the jingle folder: jingles folder PATH first")
            at = pl.insert_after(f, items[n - 1])
            return f"jingle {self.jingles.name(f)} added at {at}, after {pl.rel(items[n - 1])}"
        else:
            raise CtlError(usage)
        self.jingles.version += 1
        return "jingles  " + self._jingles_text() + self.saved_note()

    c_jingle = c_jingles

    def c_beatmix(self, a):
        if not a:
            raise CtlError(f"beatmix on|off|BEATS {BEAT_CHOICES}")
        if a[0].isdigit():
            n = int(a[0])
            if n not in BEAT_CHOICES:
                raise CtlError(f"beats: one of {BEAT_CHOICES}")
            return self._folder_set(beat_on=True, beat_n=n)
        return self._folder_set(beat_on=_onoff(a[0]))

    def c_loop(self, a):
        if len(a) == 2 and a[0] in ("out", "in"):
            return self._folder_set(**{"loop_" + a[0]: _onoff(a[1])})
        if len(a) == 2 and a[0] in ("beats", "times"):
            ok = rl.LOOP_CHOICES if a[0] == "beats" else rl.LOOP_TIMES
            if not a[1].isdigit() or int(a[1]) not in ok:
                raise CtlError(f"loop {a[0]}: one of {ok}")
            return self._folder_set(**{"loop_n" if a[0] == "beats" else "loop_times": int(a[1])})
        raise CtlError("loop out on|off | loop in on|off | loop beats 4|8|16 | loop times 4|8|16")

    # playlist
    def _pl(self):
        pl = self.playlist()
        if pl is None:
            raise CtlError("no folder: source folder PATH first")
        return pl

    def _tracks(self, pl, a, one=False):
        """Numbers (1-based), ranges 3-7, lists 2,5 or part of a name -> paths."""
        items = pl.items()
        if not a:
            raise CtlError("which track? a number from list, or part of its name")
        out = []
        text = " ".join(a)
        tokens = text.replace(",", " ").split()
        ranges = []
        for t in tokens:
            lo, _, hi = t.partition("-")
            if not (lo.isdigit() and (hi.isdigit() or (not hi and "-" not in t))):
                ranges = None
                break
            ranges.append((t, int(lo), int(hi or lo)))
        if ranges:
            for t, lo, hi in ranges:
                if not (1 <= lo <= hi <= len(items)):
                    raise CtlError(f"no track {t} (1..{len(items)})")
                out += items[lo - 1:hi]
        else:
            low = text.lower()
            out = [p for p in items if low in pl.rel(p).lower()]
            if not out:
                raise CtlError(f"no track with '{text}' in the name")
            if one and len(out) > 1:
                raise CtlError(f"{len(out)} tracks match '{text}', use the number:\n" +
                               "\n".join(self._row(pl, p, items.index(p) + 1) for p in out[:20]))
        if one and len(out) != 1:
            raise CtlError("one track only")
        return out

    def _row(self, pl, p, n):
        src = self.radio.shown_source
        air = getattr(src, "now_path", None) if self.radio.on_air else None
        mixing = set(src.mixing_paths()) if air and hasattr(src, "mixing_paths") else set()
        mark = "~" if p in mixing else ">" if p == air else "*" if pl.played(p)[0] else " "
        r = self.bpm.get(p) or {}
        dur = _mmss(r["dur"]) if r.get("dur") else ""
        b = f"{r['bpm']:.1f}" if r.get("bpm") else ""
        why = filecheck.for_storage(self.storage).status(p)
        mark = "!" if why else mark
        return f"{n:>4} {mark} {'♪ ' if self.jingles.is_jingle(p) else ''}{pl.rel(p)}" + (f"  [{dur}" + (f" {b} BPM" if b else "") + "]" if dur or b else "") + \
            (f"  broken: {why}" if why else "")

    def c_list(self, a):
        pl = self._pl()
        live = getattr(self.radio.source, "playlist", None) is pl and self.radio.on_air
        self.jingles.plan(pl, live=live)
        items = pl.items()
        start = int(_num(a[0], 1, max(1, len(items)), int)) if a else 1
        count = int(_num(a[1], 1, 100000, int)) if len(a) > 1 else len(items)
        on = "on air" if getattr(self.radio.source, "playlist", None) is pl and self.radio.on_air else "not on air"
        out = [f"{len(items)} tracks in {pl.folder} ({on})" if pl.scanned else "scanning..."]
        out += [self._row(pl, p, i + 1) for i, p in enumerate(items) if start - 1 <= i < start - 1 + count]
        return out

    def c_find(self, a):
        pl = self._pl()
        items = pl.items()
        low = " ".join(a).lower()
        hits = [self._row(pl, p, i + 1) for i, p in enumerate(items) if low in pl.rel(p).lower()]
        return hits or f"no track with '{low}' in the name"

    def c_play(self, a):
        pl = self._pl()
        path = self._tracks(pl, a, one=True)[0]
        r = self.radio
        if r.on_air and not getattr(r.source, "folder", None):
            raise CtlError("on air with a stream or line input: source folder PATH, then switch")
        pl.play_now(path)
        if r.on_air and getattr(r.source, "playlist", None) is pl:
            r.source.skip()
            return f"playing now: {pl.rel(path)}"
        if r.on_air:
            raise CtlError("that folder is not on air: switch first")
        self.set(mode="folder", folder=pl.folder)
        return f"{self.go_on_air()}, starting with {pl.rel(path)}"

    def c_queue(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.play_next(paths)
        return f"next: {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else "")

    def c_remove(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.remove(paths)
        return f"removed from the list: {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else "") + \
            " (files stay on disk)"

    def c_clear(self, a):
        pl = self._pl()
        if a != ["yes"]:
            raise CtlError(f"empties the list of {len(pl.items())} tracks (files stay on disk): clear yes")
        n = len(pl.items())
        pl.clear()
        return f"list cleared: {n} track(s) out, add {pl.folder} brings the folder back"

    def c_move(self, a):
        pl = self._pl()
        if len(a) >= 3 and a[-2] == "to":
            path = self._tracks(pl, a[:-2], one=True)[0]
            items = pl.items()
            pos = int(_num(a[-1], 1, len(items), int))
            rest = [p for p in items if p != path]
            pl.set_order(rest[:pos - 1] + [path] + rest[pos - 1:])
            return f"{pl.rel(path)} now at {pos}"
        steps = 1
        if len(a) >= 3 and a[-1].isdigit() and a[-2] in ("up", "down"):
            steps, a = int(a[-1]), a[:-1]
        if len(a) < 2 or a[-1] not in ("up", "down"):
            raise CtlError("move TRACKS up|down [N] | move TRACK to POS")
        paths = self._tracks(pl, a[:-1])
        for _ in range(min(steps, len(pl.items()))):
            pl.move(paths, -1 if a[-1] == "up" else 1)
        items = pl.items()
        return f"{pl.rel(paths[0])} now at {items.index(paths[0]) + 1}"

    def c_add(self, a):
        pl = self._pl()
        path = os.path.abspath(os.path.expanduser(" ".join(a).strip()))
        if not a or not os.path.exists(path):
            raise CtlError(f"not found: {path}")
        n0 = len(pl.items())
        pl.add([path])
        self.want_bpm()
        return f"added {path}: {len(pl.items()) - n0} track(s) more"

    def c_import(self, a):
        pl = self._pl()
        rl = sys.modules[type(pl).__module__]  # radio_lxst, also when it runs as __main__
        path = os.path.abspath(os.path.expanduser(" ".join(a).strip()))
        if not a or not os.path.isfile(path):
            raise CtlError(f"import PLAYLIST_FILE ({' '.join(rl.PLAYLIST_EXTS)}), not found: {path}")
        try:
            files, skipped = rl.read_playlist(path)
        except OSError as e:
            raise CtlError(f"can't read {path}: {e}")
        if files:
            pl.add(files)
            self.want_bpm()
        return "imported " + rl.playlist_report(os.path.basename(path), files, skipped)

    def c_added(self, a):
        pl = self._pl()
        with pl.lock:
            pl._load_lists()
            extra = list(pl.extra)
        if not extra:
            return "nothing added from outside the folder"
        return [f"{i + 1:>3}  {p}" + ("" if os.path.exists(p) else "  (missing now)") for i, p in enumerate(extra)]

    def c_unadd(self, a):
        pl = self._pl()
        with pl.lock:
            pl._load_lists()
            extra = list(pl.extra)
        arg = " ".join(a).strip()
        if arg.isdigit() and 1 <= int(arg) <= len(extra):
            path = extra[int(arg) - 1]
        else:
            path = os.path.abspath(os.path.expanduser(arg)) if arg else ""
            if path not in extra:
                raise CtlError("unadd N|PATH, N from added")
        n0 = len(pl.items())
        pl.remove_added(path)
        return f"forgot {path}: {n0 - len(pl.items())} track(s) less (files stay on disk)"

    def _subfolder(self, pl, arg):
        """A subfolder of the playlist folder: its name inside the folder or its path, never a path outside."""
        path = os.path.abspath(os.path.join(pl.folder, arg))
        if os.path.normcase(path) == os.path.normcase(pl.folder) or not pl._under(path, pl.folder) \
                or ".." in arg.replace("\\", "/").split("/"):
            raise CtlError("not a subfolder of the playlist folder")
        return path

    def c_exclude(self, a):
        pl = self._pl()
        arg = " ".join(a).strip()
        if not arg:
            skip = pl.excluded()
            if not skip:
                return "no subfolder left out (exclude SUBFOLDER)"
            return [f"left out of {pl.folder}:"] + [f"  {i}) {os.path.relpath(d, pl.folder)}" for i, d in enumerate(skip, 1)]
        path = self._subfolder(pl, arg)
        if not os.path.isdir(path):
            raise CtlError(f"no folder {os.path.relpath(path, pl.folder)} in the playlist folder")
        n0 = len(pl.items())
        if not pl.exclude(path):
            return f"{os.path.relpath(path, pl.folder)} is left out already"
        return f"{os.path.relpath(path, pl.folder)} left out: {n0 - len(pl.items())} track(s) less (files stay on disk)"

    def c_include(self, a):
        pl = self._pl()
        arg = " ".join(a).strip()
        skip = pl.excluded()
        if arg.isdigit() and 1 <= int(arg) <= len(skip):
            path = skip[int(arg) - 1]
        elif arg:
            path = self._subfolder(pl, arg)
        else:
            raise CtlError("include N|SUBFOLDER, N from exclude")
        n0 = len(pl.items())
        if not pl.exclude(path, on=False):
            raise CtlError(f"{os.path.relpath(path, pl.folder)} is not left out")
        return f"{os.path.relpath(path, pl.folder)} back: {len(pl.items()) - n0} track(s) more"

    def c_unplayed(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.set_unplayed(paths)
        return f"{len(paths)} track(s) marked not played"

    def c_reshuffle(self, a):
        self._pl().shuffle_now()
        return "list shuffled"

    def c_sort(self, a):
        pl = self._pl()
        if not a or a[0] not in SORTS:
            raise CtlError("sort KEY [desc], KEY: " + " ".join(SORTS))
        key, rev = a[0], len(a) > 1 and a[1] in ("desc", "reverse", "z-a")
        if key == "random":
            pl.shuffle_now()
            return "list shuffled"
        cache = self.bpm
        keys = {"name": None,
                "bpm": lambda p: (cache.get(p) or {}).get("bpm"),
                "len": lambda p: (cache.get(p) or {}).get("dur") or None,
                "plays": lambda p: pl.plays.get(p, 0),
                "fresh": lambda p: int(pl.played(p)[0]),
                "last": lambda p: pl.last_played.get(p, 0)}
        pl.sort_now(key=keys[key], reverse=rev)
        return f"sorted by {SORTS[key]}" + (" (reverse)" if rev else "")

    def c_bpm(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        self.bpm.want(paths, force=True)
        return f"BPM: analysing {len(paths)} track(s) again"

    def c_check(self, a):
        pl = self._pl()
        c = filecheck.for_storage(self.storage)
        if not a:
            items = pl.items()
            bad = [f"{i + 1:>4} ! {pl.rel(p)}  {c.status(p)}" for i, p in enumerate(items) if c.broken(p)]
            todo = sum(1 for p in items if c.status(p) is None)
            head = f"checking {c.done + 1}/{c.total}" if c.running() else \
                f"{len(bad)} broken, {todo} not checked" + (": check all" if todo else "")
            return [head] + bad
        if a == ["stop"]:
            if not c.running():
                return "no check running"
            c.stop()
            return "check stopped, results so far kept"
        if c.running():
            raise CtlError(f"already checking {c.done + 1}/{c.total}: check stop")
        again = a != ["all"]
        c.start(pl.items() if not again else self._tracks(pl, a), force=again,
                done=lambda n, bad: RNS.log(f"Check files: {n} checked, {bad} broken"))
        return f"checking {c.total} file(s), broken ones are not played: check shows the result" if c.total \
            else "all files already checked"

    def c_confirm(self, a):
        if not a:
            return f"confirm {'on' if self.s.get('confirm_play') else 'off'}"
        self.set(confirm_play=_onoff(a[0]))
        return f"confirm {'on' if self.s['confirm_play'] else 'off'}" + self.saved_note()

    def c_rescan(self, a):
        pl = self._pl()
        n0 = len(pl.items())
        pl.rescan()
        self.want_bpm()
        return f"{len(pl.items())} tracks ({len(pl.items()) - n0:+d})"

    # output
    def c_volume(self, a):
        if not a:
            return f"volume {self.radio.gain_db:+.1f} dB"
        g = round(_num(a[0], -24, 12) * 2) / 2
        self.set(gain_db=g)
        self.apply_output()
        return f"volume {g:+.1f} dB" + self.saved_note()

    def c_limiter(self, a):
        self.set(limiter_on=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"limiter {'on' if self.s['limiter_on'] else 'off'}" + self.saved_note()

    def c_ceiling(self, a):
        c = _num(a[0] if a else "", -12, 0)
        self.set(limiter_ceiling_db=c)
        self.apply_output()
        return f"limiter ceiling {c:.1f} dB" + self.saved_note()

    def c_normalize(self, a):
        if not a:
            raise CtlError(f"normalize on|off|LUFS ({rl.NORM_LUFS[0]}..{rl.NORM_LUFS[1]})")
        if a[0].lstrip("-").isdigit():
            self.set(norm_on=True, norm_lufs=int(_num(a[0], rl.NORM_LUFS[0], rl.NORM_LUFS[1], int)))
        else:
            self.set(norm_on=_onoff(a[0]))
        self.apply_output()
        self.want_bpm()
        return ("normalize " + (f"{self.s['norm_lufs']} LUFS" if self.s["norm_on"] else "off")
                + " (from the next track)" + self.saved_note())

    def _master_set(self, a):
        """master set KEY VALUE: one master setting by name, VALUE as JSON of the same type as its default."""
        if len(a) < 2 or a[0] not in mastering.DEFAULTS:
            raise CtlError("master set KEY VALUE, KEY: " + " ".join(mastering.DEFAULTS))
        key, ref = a[0], mastering.DEFAULTS[a[0]]
        try:
            val = json.loads(" ".join(a[1:]))
        except ValueError:
            raise CtlError("master set KEY VALUE: VALUE as JSON (true, 3.5, \"Gentle\", [0, 1, 2])")
        num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
        ok = (isinstance(ref, bool) and isinstance(val, bool)) or (num(ref) and num(val)) or \
            (isinstance(ref, str) and isinstance(val, str) and len(val) <= 40) or \
            (isinstance(ref, list) and isinstance(val, list) and len(val) == len(ref) and all(num(x) for x in val))
        if not ok:
            raise CtlError(f"master set {key}: wrong type, like {json.dumps(ref)}")
        self.set(**{key: int(round(val)) if isinstance(ref, int) and not isinstance(ref, bool) else val})
        self.apply_output()
        return f"master {key} {json.dumps(self.s[key])}" + self.saved_note()

    def c_plugins(self, a):
        h = self.radio.plugins if self.radio else None
        if h is None:
            raise CtlError("the station is not ready yet")
        low = [x.lower() for x in a]
        usage = "plugins | plugins on|off NAME | plugins NAME | plugins set NAME KEY VALUE | plugins apply NAME {JSON} | plugins up|down NAME | plugins reload"
        if not a:
            rows = h.state()
            out = [f"{'on ' if r['on'] else 'off'}  {r['kind'] or '?':7}  {os.path.splitext(r['file'])[0]:18}  {r['name']}"
                   + (f"  {r['ms']:.1f} ms" if r["on"] and r["kind"] == "dsp" else "")
                   + (f"  ERROR {r['error']}" if r["error"] else "") for r in rows]
            return (out or ["no plugins"]) + [f"folder: {h.folder}"]
        if low[0] == "reload" and len(a) == 1:
            h.save_to(self.s)
            h.load()
            self.set(plugins=self.s["plugins"])
            return self.c_plugins([])
        if low[0] in ("on", "off", "up", "down") and len(a) > 1:
            name = " ".join(a[1:])
            p = (h.set_on(self.s, name, low[0] == "on") if low[0] in ("on", "off")
                 else h.move(self.s, name, -1 if low[0] == "up" else 1))
            if p is None:
                raise CtlError(f"no plugin {name}: plugins lists them")
            self.set(plugins=self.s["plugins"])
            if low[0] in ("up", "down"):
                return self.c_plugins([])
            return [f"{p.name} {'on' if p.on else 'off'}" + (f": {p.error}" if p.error else "")]
        if low[0] == "set" and len(a) >= 4:
            p = h.find(a[1])
            if p is None:
                raise CtlError(f"no plugin {a[1]}: plugins lists them")
            if a[2] not in p.spec:
                raise CtlError(f"{p.name} settings: " + (", ".join(p.spec) or "none"))
            sp, raw = p.spec[a[2]], _unquote(" ".join(a[3:]))  # "" = an empty text
            val = (_onoff(raw) if isinstance(sp, bool) else raw if isinstance(sp, (list, str))
                   else _num(raw, sp[0], sp[1]))
            if isinstance(sp, list) and raw not in sp:
                raise CtlError(f"{a[2]}: " + " | ".join(sp))
            h.set_param(self.s, p.file, a[2], val)
            self.set(plugins=self.s["plugins"])
            return self._plugin_lines(p)
        if low[0] == "apply" and len(a) == 3:
            p = h.find(a[1])
            if p is None:
                raise CtlError(f"no plugin {a[1]}: plugins lists them")
            vals = _json_dict(a[2])
            bad = [k for k in vals if k not in p.spec]
            if bad:
                raise CtlError(f"{p.name} has no setting {bad[0]}")
            h.set_params(self.s, p.file, vals)
            self.set(plugins=self.s["plugins"])
            return f"{p.name}: settings applied" + ("" if p.on else " (the plugin is off)")
        p = h.find(" ".join(a))
        if p is None:
            raise CtlError(usage)
        return self._plugin_lines(p)

    def _plugin_lines(self, p):
        out = [f"{p.name} ({p.file}, {p.kind or '?'}) {'on' if p.on else 'off'}" + (f"  ERROR {p.error}" if p.error else "")]
        if p.about:
            out.append("  " + p.about)
        for k, sp in p.spec.items():
            v = p.values.get(k)
            if isinstance(sp, bool):
                out.append(f"  {k:12} {'on' if v else 'off'}   (on|off)")
            elif isinstance(sp, str):
                out.append(f"  {k:12} {v}   (text)")
            elif isinstance(sp, list):
                out.append(f"  {k:12} {v}   ({' | '.join(sp)})")
            else:
                out.append(f"  {k:12} {v:g} {sp[3] if len(sp) > 3 else ''}   ({sp[0]:g}..{sp[1]:g})".rstrip())
        return out

    def c_master(self, a):
        s = self.s
        if a and a[0].lower() == "presets":
            return [f"{n:18} {d}" for n, (d, _) in mastering.all_presets().items()]
        if a and a[0].lower() in ("on", "off"):
            self.set(master_on=_onoff(a[0]))
            self.apply_output()
            return self.master_lines() + ([self.saved_note().strip()] if self.saved_note() else [])
        if a and a[0].lower() == "set":
            return self._master_set(a[1:])
        if a and a[0].lower() in ("export", "save", "import", "delete"):
            return self._master_share(a[0].lower(), " ".join(a[1:]).strip())
        if a and a[0].lower() == "preset":
            name = " ".join(a[1:]).lower()
            hit = next((n for n in mastering.all_presets() if n.lower() == name), None)
            if hit is None:
                raise CtlError("presets: " + ", ".join(mastering.all_presets()))
            self.set(**mastering.preset_settings(hit))
            self.apply_output()
            return self.master_lines() + ([self.saved_note().strip()] if self.saved_note() else [])
        if a:
            self.set(master_preset="Custom")  # any single change: no longer the preset
            what, rest = a[0].lower(), a[1:]
            if what in ("lowcut", "highcut"):
                self.set(**{"master_low_cut" if what == "lowcut" else "master_high_cut": _onoff(rest[0] if rest else "")})
            elif what == "eq":
                self.set(**self._master_eq(rest))
            elif what in ("leveler", "agc"):
                self.set(**self._master_agc(rest))
            elif what == "comp":
                self.set(**self._master_comp(rest))
            elif what == "mono":
                if rest and rest[0].isdigit():
                    self.set(master_mono_bass=True, master_mono_hz=int(_num(rest[0], *mastering.MONO_HZ, int)))
                else:
                    self.set(master_mono_bass=_onoff(rest[0] if rest else ""))
            elif what == "width":
                self.set(master_width=int(_num(rest[0] if rest else "", 0, 200, int)))
            elif what == "deess":
                if rest and rest[0].lstrip("-").isdigit():
                    self.set(master_deess_on=True, master_deess_thr=int(_num(rest[0], -50, -10, int)))
                else:
                    self.set(master_deess_on=_onoff(rest[0] if rest else ""))
            elif what == "mb":
                self.set(**self._master_mb(rest))
            elif what == "sat":
                if rest and rest[0].isdigit():
                    self.set(master_sat_on=True, master_sat_drive=int(_num(rest[0], 0, 100, int)))
                else:
                    self.set(master_sat_on=_onoff(rest[0] if rest else ""))
            else:
                raise CtlError("master lowcut|highcut|mono|width|eq|leveler|deess|comp|mb|sat ... (help lists them)")
            self.apply_output()
        return self.master_lines() + ([self.saved_note().strip()] if a and self.saved_note() else [])

    def _master_eq(self, a):
        if not a:
            raise CtlError("master eq on|off|PRESET|7 gains")
        if len(a) == 1 and a[0].lower() in ("on", "off"):
            return {"master_eq_on": _onoff(a[0])}
        name = " ".join(a).lower()
        for k, g in mastering.EQ_PRESETS.items():
            if k.lower() == name:
                return {"master_eq_on": True, "master_eq": k, "master_eq_gains": list(g)}
        if len(a) == len(mastering.EQ_BANDS):
            r = mastering.EQ_RANGE
            return {"master_eq_on": True, "master_eq": "Custom", "master_eq_gains": [_num(v, -r, r) for v in a]}
        raise CtlError("presets: " + ", ".join(mastering.EQ_PRESETS) + f" or {len(mastering.EQ_BANDS)} gains in dB")

    def _master_agc(self, a):
        if not a:
            raise CtlError("master leveler on|off|target LUFS|range DB|speed slow|medium|fast")
        if a[0].lower() in ("on", "off"):
            return {"master_agc_on": _onoff(a[0])}
        kv, i = {}, 0
        while i < len(a):
            k = a[i].lower()
            v = a[i + 1] if i + 1 < len(a) else ""
            if k == "target":
                kv["master_agc_target"] = int(_num(v, -24, -8, int))
            elif k == "range":
                kv["master_agc_range"] = int(_num(v, 1, 18, int))
            elif k == "speed":
                if v.lower() not in mastering.AGC_SPEEDS:
                    raise CtlError("speed slow|medium|fast")
                kv["master_agc_speed"] = v.lower()
            else:
                raise CtlError(f"not a leveler setting: {a[i]}")
            i += 2
        return kv

    def _master_mb(self, a):
        if not a:
            raise CtlError("master mb PRESET | master mb low|mid|high thr DB ratio N gain DB")
        for k, bands in mastering.MB_PRESETS.items():
            if k.lower() == a[0].lower() and len(a) == 1:
                return {"master_comp_on": True, "master_comp_bands": 3, "master_mb": k,
                        "master_mb_thr": [float(b[0]) for b in bands], "master_mb_ratio": [b[1] for b in bands],
                        "master_mb_gain": [float(b[2]) for b in bands]}
        names = [n.lower() for n in mastering.MB_NAMES]
        if a[0].lower() not in names:
            raise CtlError("presets: " + ", ".join(mastering.MB_PRESETS) + "; or low|mid|high thr DB ratio N gain DB")
        b = names.index(a[0].lower())
        keys = {"thr": ("master_mb_thr", -48, 0), "threshold": ("master_mb_thr", -48, 0),
                "ratio": ("master_mb_ratio", 1, 20), "gain": ("master_mb_gain", -6, 18)}
        kv, i = {"master_comp_on": True, "master_comp_bands": 3, "master_mb": "Custom"}, 1
        while i < len(a):
            k = keys.get(a[i].lower())
            if not k:
                raise CtlError("band settings: thr ratio gain")
            vals = list(kv.get(k[0]) or self.s[k[0]])
            vals[b] = round(_num(a[i + 1] if i + 1 < len(a) else "", k[1], k[2]), 1)
            kv[k[0]] = vals
            i += 2
        return kv

    def _master_comp(self, a):
        if not a:
            raise CtlError("master comp on|off|PRESET|bands 1|3|thr DB ratio N attack MS release MS makeup DB")
        if len(a) == 1 and a[0].lower() in ("on", "off"):
            return {"master_comp_on": _onoff(a[0])}
        if a[0].lower() == "bands":
            if (a[1:] or [""])[0] not in ("1", "3"):
                raise CtlError("master comp bands 1|3")
            return {"master_comp_on": True, "master_comp_bands": int(a[1])}
        for k, (thr, ratio, att, rel, mk) in mastering.COMP_PRESETS.items():
            if k.lower() == a[0].lower() and len(a) == 1:
                return {"master_comp_on": True, "master_comp_bands": 1, "master_comp": k, "master_comp_thr": float(thr), "master_comp_ratio": ratio,
                        "master_comp_attack": att, "master_comp_release": rel, "master_comp_makeup": float(mk)}
        keys = {"thr": ("master_comp_thr", -48, 0), "threshold": ("master_comp_thr", -48, 0),
                "ratio": ("master_comp_ratio", 1, 20), "attack": ("master_comp_attack", 0.5, 200),
                "release": ("master_comp_release", 10, 2000), "makeup": ("master_comp_makeup", -6, 18)}
        kv, i = {"master_comp_on": True, "master_comp": "Custom"}, 0
        while i < len(a):
            k = keys.get(a[i].lower())
            if not k:
                raise CtlError("presets: " + ", ".join(mastering.COMP_PRESETS) + "; or thr ratio attack release makeup")
            kv[k[0]] = round(_num(a[i + 1] if i + 1 < len(a) else "", k[1], k[2]), 1)
            i += 2
        return kv

    def master_lines(self):
        s, r = self.s, self.radio
        st = r.master.state() if r and r.on_air else {}
        onoff = lambda v: "on" if v else "off"
        head = f"master DSP {onoff(s['master_on'])}   preset {s['master_preset']}"
        if not s["master_on"]:
            return [head + "   (limiter and normalize still work)"]
        gains = " ".join(f"{g:+g}" for g in s["master_eq_gains"])
        out = [head, f"low cut {onoff(s['master_low_cut'])} ({mastering.LOW_CUT_HZ} Hz)   "
               f"high cut {onoff(s['master_high_cut'])} ({mastering.HIGH_CUT_HZ // 1000} kHz)   "
               f"mono bass {onoff(s['master_mono_bass'])} ({s['master_mono_hz']} Hz)   width {s['master_width']}%",
               f"eq {onoff(s['master_eq_on'])}  {s['master_eq']}  [{gains}] dB",
               f"leveler {onoff(s['master_agc_on'])}  target {s['master_agc_target']} LUFS  range +-{s['master_agc_range']} dB  "
               f"speed {s['master_agc_speed']}" + (f"  (now {st['agc_db']:+.1f} dB)" if st.get("agc_db") is not None else ""),
               f"comp {onoff(s['master_comp_on'])}  {s['master_comp']}  thr {s['master_comp_thr']:g} dB  ratio {s['master_comp_ratio']:g}  "
               f"attack {s['master_comp_attack']:g} ms  release {s['master_comp_release']:g} ms  makeup {s['master_comp_makeup']:+g} dB"
               + (f"  (now -{st['comp_db']:.1f} dB)" if st.get("comp_db") is not None else "")
               + ("  [1 band]" if int(s["master_comp_bands"]) != 3 else "  [3 bands]"),
               f"3 bands  {s['master_mb']}  " + "  ".join(
                   f"{n.lower()} {t:g}/{r:g}:1/{g:+g}" for n, t, r, g in
                   zip(mastering.MB_NAMES, s["master_mb_thr"], s["master_mb_ratio"], s["master_mb_gain"]))
               + "  (thr/ratio/gain)" + (("  (now " + " ".join(f"-{v:.1f}" for v in st["mb_db"]) + " dB)")
                                         if st.get("mb_db") else ""),
               f"de-esser {onoff(s['master_deess_on'])}  threshold {s['master_deess_thr']} dB"
               + (f"  (now -{st['deess_db']:.1f} dB)" if (st.get("deess_db") or 0) >= 0.05 else ""),
               f"saturator {onoff(s['master_sat_on'])}  drive {s['master_sat_drive']}"]
        if st:
            out.append(f"master out costs {st['ms']:.1f} ms a frame")
        return out

    def _master_share(self, what, rest):
        """master export|save NAME [| DESC], master import TEXT|FILE, master delete NAME."""
        rest = _unquote(rest)
        if what == "import":
            if not rest:
                raise CtlError("master import TEXT (what master export printed) or FILE (terminal only)")
            text = rest
            if not rest.startswith("{"):
                try:
                    with open(os.path.expanduser(rest.strip('"')), encoding="utf-8") as f:
                        text = f.read(200_000)
                except (OSError, UnicodeDecodeError) as e:
                    raise CtlError(f"master import: {e}")
            try:
                name, desc, chain, notes = mastering.read_preset_text(text)
            except ValueError as e:
                raise CtlError(f"master import: {e}")
            name = mastering.save_user_preset(self.storage, name, desc, chain)
            self.set(**mastering.preset_settings(name))
            self.apply_output()
            return [f"master preset {name} imported and on"] + notes[:5] + \
                ([self.saved_note().strip()] if self.saved_note() else [])
        name, _, desc = rest.partition("|")
        name, desc = _unquote(name), _unquote(desc)
        name, desc = " ".join(name.split())[:mastering.NAME_MAX], " ".join(desc.split())[:mastering.DESC_MAX]
        if what == "delete":
            hit = next((n for n in mastering.USER_PRESETS if n.lower() == name.lower()), None)
            if not hit or not mastering.delete_user_preset(self.storage, hit):
                raise CtlError("master delete NAME: one of your presets: " + (", ".join(mastering.USER_PRESETS) or "none yet"))
            if self.s.get("master_preset") == hit:
                self.set(master_preset="Custom")
            return f"master preset {hit} deleted"
        if not name:
            raise CtlError(f"master {what} NAME [| DESCRIPTION]")
        chain = {k: self.s[k] for k in mastering.DEFAULTS}
        if what == "save":
            name = mastering.save_user_preset(self.storage, name, desc, chain)
            self.set(master_preset=name)
            return f"master preset {name} saved, in master presets now" + self.saved_note()
        return json.dumps(json.loads(mastering.preset_text(name, desc, chain)), separators=(",", ":"))

    def c_lyrics(self, a):
        """Lyrics of the track on air: what the station found, sent to players or not, search and pick by hand."""
        import lyrics as L
        r = self.radio
        r.lyrics_remote = time.time()  # asked here: looked up even when nobody else wants them
        what = a[0].lower() if a else ""
        if what == "send":
            if len(a) < 2:
                raise CtlError("lyrics send on|off")
            self.set(send_lyrics=_onoff(a[1]))
            self.apply_output()
            return f"lyrics sent to players {'on' if self.s['send_lyrics'] else 'off'}" + \
                (" - not while titles are hidden (hide off)" if self.s["send_lyrics"] and r.hide_titles else "") + \
                self.saved_note()
        st = r.lyrics_now()
        if what == "search":
            q = " ".join(a[1:]).strip() or (st or {}).get("text", "")
            if not q:
                raise CtlError("lyrics search TEXT (nothing on air to search for)")
            try:
                rows = [x for x in r.lyrics_engine()._get("search", q=q) or [] if isinstance(x, dict)][:15]
            except Exception as e:
                raise CtlError(f"LRCLIB: {e}")
            self.lyr_rows = (st or {}).get("text", ""), rows
            if not rows:
                return f"nothing found for {q}"
            return [f"{i}) {x.get('artistName', '')} - {x.get('trackName', '')}  {int(x.get('duration') or 0) // 60}:"
                    f"{int(x.get('duration') or 0) % 60:02d}  {'synced' if x.get('syncedLyrics') else 'plain' if x.get('plainLyrics') else 'instrumental'}"
                    for i, x in enumerate(rows, 1)] + ["lyrics pick N = use it for the track on air"]
        if what == "pick":
            text, rows = getattr(self, "lyr_rows", ("", []))
            n = int(_num(a[1] if len(a) > 1 else "", 1, max(1, len(rows)), int)) if rows else 0
            if not rows or not text or text != (st or {}).get("text"):
                raise CtlError("lyrics search first, while the same track is on air")
            r.lyrics_engine().pin(text, rows[n - 1])
            return f"lyrics for {text}: {rows[n - 1].get('artistName', '')} - {rows[n - 1].get('trackName', '')}, kept"
        if what == "again":
            if not st:
                raise CtlError("nothing on air to look up")
            r.lyrics_engine().forget(st["text"])
            return f"lyrics of {st['text']}: looked up again"
        send = "sent to players" if self.s.get("send_lyrics") and not r.hide_titles else \
            "not sent (hide is on)" if self.s.get("send_lyrics") else "not sent to players"
        if not st:
            return f"lyrics: nothing to look up on air ({send})"
        head = f"{st['text']}: {st['status']}" + (f" from {st['src']}" if st.get("src") else "") + \
            (", synced" if st.get("synced") else "") + f"  ({send})"
        if what != "show" or st["status"] != "found":
            return head + ("\n(lyrics show = the text, lyrics again, lyrics search TEXT, lyrics send on|off)" if not what else "")
        lines = [l for _, l in st["synced"]] if st.get("synced") else st.get("plain", [])
        return [head] + lines

    def c_name(self, a):
        name = " ".join(a).strip()
        if not name:
            return self.radio.name
        self.set(name=name)
        self.apply_output()
        r = self.radio
        note = ""
        if r.on_air:  # live: players see it with the announce, held ones go out by themselves
            r.name = self.station_name()
            note = " (announced)" if r.announce() else f" (announced in {_mmss(r.announce_wait())})"
        return f"name {self.station_name()}{note}" + self.saved_note()

    def c_show(self, a):
        show = show_clean(" ".join(a))
        if not a:
            return f"show {self.radio.show_name}" if self.radio.show_name else "show off (no transmission name)"
        if show.lower() in ("off", "none", "clear"):
            show = ""
        self.set(show_name=show)
        self.apply_output()
        return (f"show {show}" if show else "show off") + self.saved_note()

    c_transmission = c_show

    @staticmethod
    def _show_json(a):
        """schedule put: the show as JSON, only its own keys, days 0..6."""
        try:
            e = json.loads(" ".join(a))
        except ValueError:
            e = None
        if not isinstance(e, dict) or not isinstance(e.get("path"), str) or not isinstance(e.get("start"), str):
            raise CtlError('schedule put {"days": [0..6], "start": "HH:MM", "end": "HH:MM" or "", "path": "...", '
                           '"show": "...", "shuffle": false, "on": true, "id": "..." to change one}')
        days = e.get("days")
        if not (isinstance(days, list) and days and all(type(d) is int and 0 <= d <= 6 for d in days)):
            raise CtlError("days: a list of 0 (Mon) .. 6 (Sun), at least one")
        out = {k: e[k] for k in ("id", "days", "start", "end", "path", "show", "shuffle", "on") if k in e}
        for k in ("id", "end", "show"):
            if out.get(k) is not None and not isinstance(out[k], str):
                raise CtlError(f"{k}: a text")
        return out

    def _remote_show_ok(self, a):
        """A show from the remote window: its path inside a known folder, or the one it already has."""
        try:
            e = self._show_json(a)
        except CtlError:
            return True  # c_schedule answers what is wrong
        p = os.path.normcase(os.path.abspath(os.path.expanduser(e["path"])))
        old = self.schedule.find(e["id"]) if e.get("id") else None
        if old and old["id"] == e["id"] and os.path.normcase(old["path"]) == p:
            return True
        for k in self.known_folders():
            k = os.path.normcase(k)
            if p == k or p.startswith(k.rstrip("\\/") + os.sep):
                return True
        return False

    def c_schedule(self, a):
        sc = self.schedule
        if not a:
            with sc.lock:
                rows = [f"{i}) {sc.label(e)}  {e['path']}" for i, e in enumerate(sc.entries, 1)]
            return "\n".join([sc.status()] + (rows or ["(empty: schedule add ...)"]))
        what = a[0].lower()
        if what == "add":
            if len(a) < 5:
                raise CtlError("schedule add DAYS HH:MM END PATH [SHOW NAME]")
            if not sched.show_paths(a[4]):
                raise CtlError(f"no audio file in {a[4]}: a file, or a folder with tracks")
            try:
                e = sc.put({"days": a[1], "start": a[2], "end": "" if a[3].lower() == "end" else a[3],
                            "path": a[4], "show": " ".join(a[5:])})
            except ValueError as ex:
                raise CtlError(str(ex))
            return f"scheduled: {sc.label(e)}"
        if what == "put":
            e = self._show_json(a[1:])
            if not sched.show_paths(e["path"]):
                raise CtlError(f"no audio file in {e['path']}: a file, or a folder with tracks")
            if e.get("id") and (sc.find(e["id"]) or {}).get("id") != e["id"]:
                raise CtlError("that show is gone (schedule lists them)")
            try:
                new = sc.put(e)
            except (ValueError, KeyError, TypeError) as ex:
                raise CtlError(f"{ex} (times as HH:MM)")
            return f"{'changed' if e.get('id') else 'scheduled'}: {sc.label(new)}"
        if what == "stop":
            return sc.end_show("by command")
        if len(a) < 2:
            raise CtlError(f"schedule {what} N")
        e = sc.find(" ".join(a[1:]))
        if e is None:
            raise CtlError(f"no show {' '.join(a[1:])} (schedule lists them)")
        if what == "remove":
            sc.remove(e["id"])
            return f"removed: {sc.label(e)}"
        if what in ("on", "off"):
            sc.set_on(e["id"], what == "on")
            return sc.label(e)
        if what == "now":
            return sc.start_show(e, "by command")
        raise CtlError("schedule add|remove|on|off|now|stop")

    def c_hide(self, a):
        if not a:
            return f"hide {'on' if self.radio.hide_titles else 'off'}"
        on = a[0].lower() in ("on", "yes", "1", "true")
        self.set(hide_titles=on)
        self.apply_output()
        warn = " - no show name: listeners see no title (set one with: show NAME)" \
            if on and not self.radio.show_name else ""
        if on and self.s.get("send_lyrics"):
            warn += " - lyrics are not sent to players while titles are hidden"
        return f"hide {'on' if on else 'off'}{warn}" + self.saved_note()

    def c_slots(self, a):
        n = int(_num(a[0] if a else "", 0, 99, int))
        self.set(slots=n)
        self.apply_output()
        return (f"{n} listener slots" if n else "no listener limit") + self.saved_note()

    def c_quality(self, a):
        q = (a[0] if a else "").lower()
        if q not in ("steady", "high"):
            raise CtlError("quality steady (120 ms, up to 28 kbit/s) | high (60 ms, up to 56 kbit/s)")
        self.set(frame_ms=120 if q == "steady" else 60)
        self.apply_output()
        return f"quality {q}" + self.saved_note()

    def c_phone60(self, a):
        self.set(phone_60=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"phones always get 60 ms packets: {'on' if self.s['phone_60'] else 'off'}" + self.saved_note()

    def c_autostart(self, a):
        self.set(auto_start=_onoff(a[0] if a else ""))
        return f"GUI goes on air at start: {'on' if self.s['auto_start'] else 'off'}" + self.saved_note()

    def c_lxmf(self, a):
        if len(a) == 2 and a[0] == "admin":
            self.set(lxmf_admin=_onoff(a[1]))
            self.apply_output()
            return f"LXMF admin commands {'on' if self.s['lxmf_admin'] else 'off'}" + self.saved_note()
        if len(a) == 2 and a[0] == "every":
            h = int(_num(a[1], rl.LXMF_MIN_EVERY_H, 168, int))
            self.set(lxmf_every_h=h)
            self.apply_output()
            return f"LXMF address announced every {h} h" + self.saved_note()
        self.set(lxmf_on=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"LXMF {'on' if self.s['lxmf_on'] else 'off'}" + self.saved_note()

    def c_monitor(self, a):
        r = self.radio
        if len(a) >= 2 and a[0] == "device":
            dev = " ".join(a[1:]).strip()
            self.set(monitor_device="" if dev.lower() == "default" else dev)
            if r.monitor:
                self._monitor(False)
                self._monitor(True)
            return f"monitor device {self.s['monitor_device'] or 'default'}" + self.saved_note()
        on = _onoff(a[0] if a else "")
        return self._monitor(on)

    def _monitor(self, on):
        r = self.radio
        if not on:
            if r.monitor:
                r.monitor.stop()
                r.monitor = None
            return "monitor off"
        if r.monitor:
            return "monitor already on"
        import radio_client as rc
        dev = self.s["monitor_device"]
        src = r.source
        if isinstance(src, rl.LineSource) and src.device.startswith("Loopback: "):
            if src.device[len("Loopback: "):] == (dev or rl.default_output_name()):
                raise CtlError("not started: it would play into the device the input records (feedback)")
        mon = rc.monitor_player(dev or None)
        mon.start()
        r.monitor = mon
        return f"monitor on: {dev or 'default output'}"

    def c_outputs(self, a):
        import radio_client as rc
        return rc.list_devices() or "no output devices found"

    # replies
    def c_replies(self, a):
        saved = sl.load_replies(self.radio.storage)
        return [f"{'+' if k in saved else ' '} {k:<20} {label}" for k, label in sl.ALL_LABELS] + \
               ["placeholders: " + " ".join("{" + p + "}" for p in sl.PLACEHOLDERS),
                "rrc_ keys (room lines): " + " ".join("{" + p + "}" for p in sl.RRC_PLACEHOLDERS)]

    def c_reply(self, a):
        keys = [k for k, _ in sl.ALL_LABELS]
        if not a or a[0] not in keys:
            raise CtlError("reply KEY [TEXT|default], KEY: " + " ".join(keys))
        key = a[0]
        saved = sl.load_replies(self.radio.storage)
        if len(a) == 1:
            return saved.get(key, sl.DEFAULT_REPLIES[key]).replace("\n", "\\n")
        text = " ".join(a[1:])
        if text == "default":
            saved.pop(key, None)
        else:
            saved[key] = text.replace("\\n", "\n")
        try:
            kept = sl.save_replies(self.radio.storage, dict(sl.DEFAULT_REPLIES, **saved))
        except OSError as e:
            raise CtlError(f"not saved: {e}")
        if self.radio.lx:
            self.radio.lx.reload_replies()
        if self.radio.chat:
            self.radio.chat.reload_replies()
        return f"reply {key} " + ("back to default" if key not in kept else "saved") + f" ({len(kept)} custom)"


# local channel
class Server:
    """Text lines in, reply lines out (two spaces in front), then 'ok' or 'err REASON'."""

    def __init__(self, station, storage):
        self.st = station
        self.storage = storage
        self.info_path = os.path.join(storage, CTL_INFO)
        self.sock_path = os.path.join(storage, CTL_SOCK)
        self.token = None
        self.sock = None

    def start(self):
        self._clean()
        if hasattr(socket, "AF_UNIX") and os.name != "nt" and len(self.sock_path.encode()) < 100:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old = os.umask(0o177)  # socket file for the owner only
            try:
                s.bind(self.sock_path)
            finally:
                os.umask(old)
            info = {"unix": self.sock_path}
            where = f"nc -U {self.sock_path}"
        else:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            self.token = secrets.token_hex(16)
            info = {"port": s.getsockname()[1], "token": self.token}
            where = f"127.0.0.1:{info['port']}, token in {self.info_path}"
        s.listen(4)
        self.sock = s
        fd = os.open(self.info_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(info, f)
        threading.Thread(target=self._accept, daemon=True).start()
        return where

    def _clean(self):
        for p in (self.sock_path, self.info_path):
            try:
                os.remove(p)
            except OSError:
                pass

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass
        self._clean()

    def _accept(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    @staticmethod
    def _send(c, lines, end):
        data = "".join(f"  {l}\n" for l in lines) + end + "\n"
        c.sendall(data.encode("utf-8", "replace"))

    def _client(self, c):
        f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
        try:
            if self.token:
                first = f.readline().strip()
                if first != f"auth {self.token}":
                    self._send(c, [], "err auth TOKEN first (token in ctl.json)")
                    return
            self._send(c, [f"radio-lxst {rl.__version__} station {self.st.radio.name}, help lists the commands"], "ok")
            for line in f:
                line = line.strip()
                if not line:
                    continue
                cmd = line.split()[0].lower()
                if cmd in ("quit", "exit", "bye"):
                    self._send(c, ["bye"], "ok")
                    return
                if cmd in STREAMS:
                    self._stream(c, cmd, line.split()[1:])
                    continue
                try:
                    self._send(c, self.st.run(line), "ok")
                except CtlError as e:
                    msg = str(e).split("\n")
                    self._send(c, msg[1:], "err " + msg[0])
                except Exception as e:
                    RNS.log(f"Control command '{line}' failed: {e}", RNS.LOG_ERROR)
                    self._send(c, [], f"err failed: {e}")
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    def _stream(self, c, cmd, a):
        """watch / follow / audiocheck until the client sends a line or goes away."""
        try:
            every = max(1.0, float(a[0])) if cmd != "follow" and a else 2.0 if cmd == "audiocheck" else 5.0
        except ValueError:
            self._send(c, [], f"err {cmd} [SECONDS]")
            return
        seq = self.st.log_seq
        next_t = 0.0
        while not self.st.stop_all.is_set():
            if cmd != "follow" and time.monotonic() >= next_t:
                first = not next_t
                next_t = time.monotonic() + every
                if cmd == "watch":
                    with self.st.lock:
                        lines = [time.strftime("[%H:%M:%S]")] + self.st.c_status([])
                elif first:
                    lines = [f"audiocheck every {every:g} s, values of the last {every:g} s (Enter to stop)"]
                else:
                    lines = self.st.audiocheck(every)
                c.sendall("".join(f"  {l}\n" for l in lines).encode("utf-8", "replace"))
            elif cmd == "follow" and self.st.log_seq != seq:
                new = min(self.st.log_seq - seq, LOG_KEEP)
                seq = self.st.log_seq
                lines = list(self.st.log_lines)[-new:]
                c.sendall("".join(f"  {l}\n" for l in lines).encode("utf-8", "replace"))
            r, _, _ = select.select([c], [], [], 0.3)
            if r:
                break  # Enter (or the line itself) stops it; the reader reads that line and skips it if empty
        self._send(c, [], "ok")


# client side: radio_lxst.py --ctl [COMMAND]
def _open(storage):
    """Socket to the running station; OSError if there is none."""
    try:
        with open(os.path.join(storage, CTL_INFO), encoding="utf-8") as f:
            info = json.load(f)
    except ValueError as e:
        raise OSError(e)
    if "unix" in info:
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.connect(info["unix"])
    else:
        c = socket.create_connection(("127.0.0.1", info["port"]), timeout=10)
        c.settimeout(None)
        c.sendall(f"auth {info['token']}\n".encode())
    return c


def _connect(storage):
    if not os.path.isfile(os.path.join(storage, CTL_INFO)):
        sys.exit(f"no station running with {storage} (or started without the control channel)")
    try:
        return _open(storage)
    except OSError as e:
        sys.exit(f"cannot reach the station ({e}): is it running?")


def query(storage, line):
    """Reply lines of one command to the running station, None if it is not running or says err."""
    try:
        c = _open(storage)
        c.settimeout(10)
        f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
        c.sendall((line + "\n").encode("utf-8"))
        out, greeted = [], False
        for l in f:
            l = l.rstrip("\n")
            if l == "ok" and not greeted:
                greeted, out = True, []
            elif l == "ok":
                c.close()
                return out
            elif l.startswith("err"):
                break
            else:
                out.append(l[2:] if l.startswith("  ") else l)
        c.close()
    except OSError:
        pass
    return None


def _reply(f, show=True):
    """Print reply lines until ok / err; True if ok."""
    for line in f:
        line = line.rstrip("\n")
        if line == "ok":
            return True
        if line.startswith("err"):
            print(line[4:] or "error", file=sys.stderr)
            return False
        if show:
            print(line[2:] if line.startswith("  ") else line, flush=True)
    print("the station closed the connection", file=sys.stderr)
    return False


def _one(c, f, line):
    c.sendall((line + "\n").encode("utf-8"))
    if line.split()[0].lower() in STREAMS:
        try:
            return _reply(f)
        except KeyboardInterrupt:
            c.sendall(b"\n")
            return _reply(f)
    return _reply(f)


def ctl_main(storage, words):
    c = _connect(storage)
    f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
    if not _reply(f, show=not words):
        sys.exit(1)
    if words:
        line = " ".join(f'"{w}"' if (not w or any(ch.isspace() for ch in w)) else w for w in words)
        ok = _one(c, f, line)
        c.close()
        sys.exit(0 if ok else 1)
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.split()[0].lower() in ("quit", "exit", "bye"):
            break
        _one(c, f, line)
        if line.split()[0].lower() == "shutdown":
            break
    c.close()
