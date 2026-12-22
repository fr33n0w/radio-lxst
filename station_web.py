# Web control page of a station: the remote control window in a browser, behind a password.
# Off by default; 127.0.0.1 only unless "lan" is on. Same commands and limits as the remote window.

import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import RNS

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "webui")
STATIC = {"app.js": "text/javascript", "themefx.js": "text/javascript", "themeedit.js": "text/javascript", "app.css": "text/css", "index.html": "text/html"}
FILES = {"font.ttf": (os.path.join(HERE, "fonts", "DejaVuSansMono.ttf"), "font/ttf"),
         "icon.png": (os.path.join(HERE, "icons", "station-64.png"), "image/png")}
PW_MIN = 6
PW_ROUNDS = 200_000
SESS_FILE = "web_sessions.json"
COOKIE = "rlxweb"
IDLE_S = 7 * 86400      # a browser not seen for a week logs in again
MAX_AGE_S = 30 * 86400  # and every 30 days anyway
FAIL_MAX, FAIL_BLOCK_S = 5, 60
FAIL_FORGET_S, FAILS_MAX = 3600, 4096  # forget a quiet IP after an hour; hard cap on remembered IPs
BODY_MAX = 512 * 1024  # an imported custom_themes.json can be big
CONN_MAX, CONN_PER_IP = 64, 16  # open connections at once: a slow sender cannot tie up threads without end
COLOR_KEYS = ("BG", "PANEL", "EDGE", "TEXT", "DIM", "LCD_BG", "LCD", "LCD_DIM", "RED", "AMBER", "CYAN", "VIOLET",
              "ACTIVE", "VU_OFF")
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

_live = []  # running WebUI objects: web logout / a new password reach them


def hash_password(pw):
    salt = secrets.token_bytes(16)
    d = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PW_ROUNDS)
    return f"pbkdf2_sha256${PW_ROUNDS}${salt.hex()}${d.hex()}"


def check_password(stored, pw):
    try:
        kind, rounds, salt, want = str(stored).split("$")
        if kind != "pbkdf2_sha256":
            return False
        d = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(d.hex(), want)
    except (ValueError, TypeError):
        return False


def forget_sessions(storage):
    """Every browser logs in again."""
    for w in list(_live):
        if w.storage == storage:
            with w.lock:
                w.sessions.clear()
    try:
        os.remove(os.path.join(storage, SESS_FILE))
    except OSError:
        pass


def lan_ip():
    """This computer's address on the local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


_builtin = None
_meta = None
THEME_TAG = "radio-lxst-theme"  # marks an exported theme file, as in the station window


def _ui_src():
    with open(os.path.join(HERE, "ui_common.py"), encoding="utf-8") as f:
        return f.read()


def _theme_meta():
    """Bar styles and effects (choices, and those of the built-in themes) read from ui_common.py, no Tk."""
    global _meta
    if _meta is None:
        ns = {}
        try:
            src = _ui_src()
            a, b = src.index("\nBAR_STYLES = {"), src.index("\n\n\ndef _gaps(")
            exec(compile(src[a:b], "ui_common bars", "exec"), {"__builtins__": {}}, ns)
            _meta = {k: ns[k] for k in ("BAR_STYLES", "FX_STYLES", "BAR_CHOICES", "FX_CHOICES")}
        except Exception as e:
            RNS.log(f"Web control: bar styles not read ({e})", RNS.LOG_WARNING)
            _meta = {"BAR_STYLES": {}, "FX_STYLES": {}, "BAR_CHOICES": ("classic",), "FX_CHOICES": ("none",)}
    return _meta


def _builtin_themes():
    """Built-in themes, all their parts, read from ui_common.py without importing it: a station without windows
    loads no Tk."""
    global _builtin
    if _builtin is None:
        ns = {}
        m = _theme_meta()
        try:
            src = _ui_src()
            a = src.index('\nBG = "')
            b = src.index('\nTHEME = "Classic"')
            exec(compile(src[a:b], "ui_common themes", "exec"), {"__builtins__": {"dict": dict}}, ns)
            base = {k: ns[k] for k in COLOR_KEYS}
            _builtin = {}
            for n, t in ns["THEMES"].items():
                p = {k: t.get(k, base[k]) for k in COLOR_KEYS}
                p.update(UI=list(t.get("UI", ())), MONO=list(t.get("MONO", ())), BOLD=bool(t.get("BOLD", False)),
                         SNOW=bool(t.get("SNOW", False)), BAR=m["BAR_STYLES"].get(n, "classic"),
                         FX=m["FX_STYLES"].get(n, "none"))
                _builtin[n] = p
        except Exception as e:
            RNS.log(f"Web control: themes not read ({e}), Classic only", RNS.LOG_WARNING)
            _builtin = {"Classic": dict(BG="#202028", PANEL="#2b2b35", EDGE="#4b4b5c", TEXT="#d6d6e0", DIM="#8a8a9a",
                                        LCD_BG="#050805", LCD="#2cff4a", LCD_DIM="#145a1e", RED="#ff3b30",
                                        AMBER="#ffb020", CYAN="#8be3ff", VIOLET="#b48cff", ACTIVE="#5c5c70",
                                        VU_OFF="#0d1a0d", UI=[], MONO=[], BOLD=False, SNOW=False, BAR="classic",
                                        FX="none")}
    return _builtin


def _is_color(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])


def clean_parts(p):
    """A theme as the station window keeps it: anything missing or wrong comes from Classic."""
    m = _theme_meta()
    q = json.loads(json.dumps(_builtin_themes()["Classic"]))
    if not isinstance(p, dict):
        return q
    for k in COLOR_KEYS:
        if _is_color(p.get(k)):
            q[k] = p[k].lower()
    for k in ("UI", "MONO"):
        if isinstance(p.get(k), list):
            q[k] = [str(f)[:40] for f in p[k] if isinstance(f, str)][:3]
    q["BOLD"], q["SNOW"] = bool(p.get("BOLD", False)), bool(p.get("SNOW", False))
    q["BAR"] = p.get("BAR") if p.get("BAR") in m["BAR_CHOICES"] else "classic"
    q["FX"] = p.get("FX") if p.get("FX") in m["FX_CHOICES"] else "none"
    return q


def _custom_file():
    return os.path.join(HERE, "custom_themes.json")


def _read_custom():
    try:
        with open(_custom_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def _write_custom(data):
    tmp = _custom_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, _custom_file())


_theme_lock = threading.Lock()


def save_themes(items, replace=True):
    """[(name, parts)] into custom_themes.json, the file the station, player and remote windows share.
    replace False: a name taken gets ' 2', ' 3'... Returns the names used."""
    builtin = _builtin_themes()
    U = sys.modules.get("ui_common")
    with _theme_lock:
        data = _read_custom()
        out = []
        for name, parts in items:
            name = str(name or "").strip()[:24] or "Imported"
            if name in builtin or (not replace and name in data):
                base, n, new = name[:21], 2, name
                while new in builtin or new in data:
                    new = f"{base} {n}"
                    n += 1
                name = new
            data[name] = clean_parts(parts)
            out.append(name)
        if U is not None:  # the station window keeps its own list: it saves the same file
            U.load_custom_themes()
            for name in out:
                U._register(name, U._clean_parts(data[name]))
            U._save_custom_file()
        else:
            _write_custom(data)
    return out


def delete_theme(name):
    U = sys.modules.get("ui_common")
    with _theme_lock:
        if U is not None:
            U.delete_custom_theme(name)
            return
        data = _read_custom()
        data.pop(name, None)
        _write_custom(data)


def read_theme_text(text):
    """[(name, parts, notes)] from an exported theme or a whole custom_themes.json, also with words around it."""
    if not isinstance(text, str) or len(text) > 1_000_000:
        raise ValueError("too much text for a theme")
    a, b = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[a:b + 1]) if 0 <= a < b else None
    except ValueError:
        data = None
    if data is None:
        raise ValueError("no theme in it (copy one with Copy in the theme editor)")
    if isinstance(data, dict) and THEME_TAG in data:
        items = [(data.get("name"), data.get("theme"))]
    elif isinstance(data, dict):
        items = list(data.items())
    else:
        raise ValueError("not a theme file")
    m, out = _theme_meta(), []
    for name, p in items:
        name = str(name or "").strip()[:24] or "Imported"
        if not isinstance(p, dict):
            raise ValueError(f"{name}: not a theme")
        bad = [k for k in COLOR_KEYS if not _is_color(p.get(k))]
        if bad:
            raise ValueError(f"{name}: missing or wrong colours: " + ", ".join(bad))
        notes = []
        if "BAR" in p and p["BAR"] not in m["BAR_CHOICES"]:
            notes.append(f"unknown bar {str(p['BAR'])[:20]!r}, classic used")
        if "FX" in p and p["FX"] not in m["FX_CHOICES"]:
            notes.append(f"unknown effect {str(p['FX'])[:20]!r}, none used")
        out.append((name, clean_parts(p), notes))
    if not out:
        raise ValueError("no themes in it")
    return out


def themes(current):
    """Every theme with all its parts (built-in and custom_themes.json), and the choices of the editor."""
    m = _theme_meta()
    builtin = _builtin_themes()
    U = sys.modules.get("ui_common")
    out = dict(builtin)
    if U is not None:  # the station window: its own list, custom themes read again
        custom = [n for n in U.theme_names() if n in U.CUSTOM_THEMES]
        for n in custom:
            out[n] = clean_parts(U.theme_parts(n))
    else:
        custom = []
        for name, p in _read_custom().items():
            name = str(name).strip()[:24]
            if name and name not in out and isinstance(p, dict):
                out[name] = clean_parts(p)
                custom.append(name)
    return {"current": current if current in out else "Classic", "themes": out, "custom": custom,
            "bars": list(m["BAR_CHOICES"]), "fx": list(m["FX_CHOICES"]), "labels": dict(COLOR_NAMES),
            "tag": THEME_TAG}


COLOR_NAMES = {"BG": "Window", "PANEL": "Panels", "EDGE": "Borders, buttons", "TEXT": "Text", "DIM": "Dim text",
               "LCD_BG": "Display background", "LCD": "Display text", "LCD_DIM": "Display dim",
               "RED": "Red (on air, peaks)", "AMBER": "Amber (warnings)", "CYAN": "Cyan", "VIOLET": "Violet",
               "ACTIVE": "Button under mouse", "VU_OFF": "Meter, unlit"}


_use = {"t": 0.0, "v": None, "procs": {}}
_use_lock = threading.Lock()


def usage():
    """[CPU % of the PC, RAM MB] of the station and its children, as the station window shows them; every 2 s."""
    with _use_lock:
        now = time.monotonic()
        if now - _use["t"] < 2:
            return _use["v"]
        _use["t"] = now
        try:
            import psutil
            procs = _use["procs"]
            me = procs.get("me") or procs.setdefault("me", psutil.Process())
            cpu, ram, seen = 0.0, 0, {"me"}
            for p in [me] + me.children(recursive=True):
                q = procs.setdefault(p.pid, p)  # same object: cpu_percent counts since the last call
                seen.add(p.pid)
                try:
                    cpu += q.cpu_percent(None)
                    ram += q.memory_info().rss if q is me else q.memory_full_info().uss
                except psutil.Error:
                    pass
            for k in set(procs) - seen:
                del procs[k]
            _use["v"] = [round(cpu / (psutil.cpu_count() or 1), 1), round(ram / 2**20)]
        except Exception:
            _use["v"] = None
        return _use["v"]


def _jsonable(o):
    if isinstance(o, (bytes, bytearray)):
        return base64.b64encode(bytes(o)).decode("ascii")
    if isinstance(o, (set, frozenset)):
        return list(o)
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:
        pass
    return str(o)


CURVE_N = 160  # points of the EQ curve, 20 Hz .. 22 kHz


def _master_consts():
    """What the MASTER OUT tab needs to build itself: presets, ranges, names (as master_tab.py uses them)."""
    import master as m
    return {"eq_presets": {k: list(v) for k, v in m.EQ_PRESETS.items()},
            "comp_presets": {k: list(v) for k, v in m.COMP_PRESETS.items()},
            "mb_presets": {k: [list(b) for b in v] for k, v in m.MB_PRESETS.items()},
            "chains": {k: v[0] for k, v in m.CHAIN_PRESETS.items()}, "chain_settings": {k: v[1] for k, v in m.CHAIN_PRESETS.items()},
            "agc_speeds": list(m.AGC_SPEEDS), "mb_names": list(m.MB_NAMES), "mono_hz": list(m.MONO_HZ),
            "eq_range": m.EQ_RANGE, "low_cut": m.LOW_CUT_HZ, "high_cut": m.HIGH_CUT_HZ,
            "ranges": {k: list(v) for k, v in m.RANGES.items()}, "keys": list(m.DEFAULTS), "name_max": m.NAME_MAX,
            "desc_max": m.DESC_MAX}


BROWSE_MAX = 3000  # entries of one folder at most
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


def _roots():
    if os.name == "nt":
        import string
        return [f"{c}:\\" for c in string.ascii_uppercase if os.path.isdir(f"{c}:\\")]
    return ["/", os.path.expanduser("~")]


def browse(path, kind, start=None):
    """One folder of the station's computer for the page's file picker: folders, and the files of that kind."""
    rl = __import__("radio_lxst")
    exts = {"audio": rl.AUDIO_EXTS, "playlist": rl.PLAYLIST_EXTS, "image": IMAGE_EXTS}.get(kind, ())
    if not (isinstance(path, str) and path.strip()):
        path = start if start and os.path.isdir(start) else os.path.expanduser("~")
    path = os.path.abspath(os.path.expanduser(path))
    while not os.path.isdir(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    dirs, files, err = [], [], ""
    try:
        with os.scandir(path) as it:
            for e in it:
                if e.name.startswith((".", "$")) or len(dirs) + len(files) >= BROWSE_MAX:
                    continue
                try:
                    if e.is_dir():
                        dirs.append(e.name)
                    elif exts and e.name.lower().endswith(exts):
                        files.append(e.name)
                except OSError:
                    pass
    except OSError as e:
        err = e.strerror or str(e)
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent != path else "", "sep": os.sep, "roots": _roots(), "err": err,
            "dirs": sorted(dirs, key=str.lower), "files": sorted(files, key=str.lower)}


class _Server(ThreadingHTTPServer):
    def __init__(self, *a, **kw):
        self.conns = {}  # ip -> open connections
        self.conns_lock = threading.Lock()
        super().__init__(*a, **kw)

    def process_request(self, request, client_address):
        ip = client_address[0]
        with self.conns_lock:
            full = sum(self.conns.values()) >= CONN_MAX or self.conns.get(ip, 0) >= CONN_PER_IP
            if not full:
                self.conns[ip] = self.conns.get(ip, 0) + 1
        if full:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._done(ip)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done(client_address[0])

    def _done(self, ip):
        with self.conns_lock:
            n = self.conns.get(ip, 0) - 1
            if n > 0:
                self.conns[ip] = n
            else:
                self.conns.pop(ip, None)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # a browser gone mid-request: nothing to say
            super().handle_error(request, client_address)


def picture_json(d):
    """A station picture (covers.pack dict) as frames of raw RGB for a canvas."""
    import covers
    frames = covers.unpack(d) if isinstance(d, dict) else []
    if not frames:
        return None
    h, w = frames[0][0].shape[:2]
    return {"w": int(w), "h": int(h), "ms": [int(ms) for _, ms in frames],
            "f": [base64.b64encode(f.tobytes()).decode("ascii") for f, _ in frames]}


class WebUI:
    def __init__(self, radio, st):
        self.radio = radio
        self.st = st
        self.storage = st.storage
        self.lock = threading.Lock()
        self.httpd = None
        self.bound = None   # (host, port) serving now
        self.state = "off"
        self.sessions = {}  # sha256(token) -> {"t": created, "last": seen, "ip": ip}
        self.fails = {}     # ip -> [count, blocked until, last seen]
        self._saved = 0.0
        self._load()
        _live.append(self)

    # sessions
    def _path(self):
        return os.path.join(self.storage, SESS_FILE)

    def _load(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                d = json.load(f)
            now = time.time()
            self.sessions = {k: v for k, v in d.items() if isinstance(v, dict)
                             and now - v.get("last", 0) < IDLE_S and now - v.get("t", 0) < MAX_AGE_S}
        except (OSError, ValueError, AttributeError):
            self.sessions = {}

    def _save(self):
        self._saved = time.time()
        with self.lock:
            d = dict(self.sessions)
        try:
            tmp = self._path() + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self._path())
        except OSError as e:
            RNS.log(f"Web control: could not save the logins: {e}", RNS.LOG_WARNING)

    def session(self, token):
        """The session key of a valid cookie token, else None."""
        if not token:
            return None
        k = hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()
        now = time.time()
        with self.lock:
            s = self.sessions.get(k)
            if s is None:
                return None
            if now - s["last"] > IDLE_S or now - s["t"] > MAX_AGE_S:
                self.sessions.pop(k, None)
                return None
            s["last"] = now
        if now - self._saved > 600:
            self._save()
        return k

    def _prune_fails(self, now):
        """Keep the wrong-password memory bounded: forget quiet IPs, then cap the total (caller holds the lock)."""
        for ip in [k for k, v in self.fails.items() if v[1] <= now and now - v[2] > FAIL_FORGET_S]:
            del self.fails[ip]
        if len(self.fails) >= FAILS_MAX:  # make room before the caller adds one, so the total stays within the cap
            old = sorted((k for k, v in self.fails.items() if v[1] <= now), key=lambda k: self.fails[k][2])
            for ip in old[:len(self.fails) - FAILS_MAX + 1]:
                del self.fails[ip]

    def login(self, ip, pw):
        """(token or None, error text)."""
        now = time.time()
        with self.lock:  # the try counts before the slow check: many at once cannot get past FAIL_MAX
            f = self.fails.get(ip)
            if f and f[1] > now:
                return None, f"too many wrong passwords, try again in {int(f[1] - now) + 1} s"
            self._prune_fails(now)
            f = self.fails.setdefault(ip, [0, 0.0, now])
            f[0] += 1
            f[2] = now
            if f[0] > FAIL_MAX:
                f[:] = [0, now + FAIL_BLOCK_S, now]
                return None, f"too many wrong passwords, try again in {FAIL_BLOCK_S} s"
        stored = self.st.s.get("web_pw")
        if not stored or not check_password(stored, pw if isinstance(pw, str) else ""):
            with self.lock:
                f = self.fails.get(ip)
                if f and f[1] <= now and f[0] >= FAIL_MAX:
                    f[:] = [0, now + FAIL_BLOCK_S, now]
            RNS.log(f"Web control: wrong password from {ip}", RNS.LOG_WARNING)
            return None, "wrong password"
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.fails.pop(ip, None)
            self.sessions[hashlib.sha256(token.encode()).hexdigest()] = {"t": now, "last": now, "ip": ip}
        self._save()
        RNS.log(f"Web control: login from {ip}", RNS.LOG_NOTICE)
        return token, ""

    def logout(self, key):
        with self.lock:
            self.sessions.pop(key, None)
        self._save()

    # server
    def want(self):
        s = self.st.s
        try:
            port = int(s.get("web_port") or 8580)
        except (TypeError, ValueError):
            port = 8580
        return bool(s.get("web_on")), ("0.0.0.0" if s.get("web_lan") else "127.0.0.1", port)

    def urls(self):
        if not self.bound:
            return []
        host, port = self.bound
        out = [f"http://127.0.0.1:{port}/"]
        ip = lan_ip() if host == "0.0.0.0" else None
        if ip:
            out.append(f"http://{ip}:{port}/")
        return out

    def apply(self):
        """Start, stop or move the server as the settings say; the state as text."""
        on, where = self.want()
        if on and not self.st.s.get("web_pw"):
            self._stop()
            self.state = "off, set a password first"
            return self.state
        if self.httpd is not None and (not on or where != self.bound):
            self._stop()
        if on and self.httpd is None:
            try:
                srv = _Server(where, _handler(self))
            except OSError as e:
                self.state = f"off, port {where[1]} not free ({e.strerror or e})"
                RNS.log(f"Web control: {self.state}", RNS.LOG_ERROR)
                return self.state
            srv.daemon_threads = True
            self.httpd, self.bound = srv, where
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True).start()
            RNS.log(f"Web control page on {' and '.join(self.urls())}", RNS.LOG_NOTICE)
        self.state = ("on, " + " ".join(self.urls())) if self.httpd else "off"
        return self.state

    def _stop(self):
        srv, self.httpd, self.bound = self.httpd, None, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()
            RNS.log("Web control page off", RNS.LOG_NOTICE)

    def close(self):
        self._stop()
        if self in _live:
            _live.remove(self)


def _handler(web):
    class H(BaseHTTPRequestHandler):
        server_version = "radio-lxst"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 20  # drop a stalled/slow connection instead of tying up a thread (slowloris)

        def log_message(self, *a):
            pass

        def _ip(self):
            return self.client_address[0]

        def _local(self):
            """The page opened on the station's computer itself: no proxy or tunnel in between."""
            if self._ip() not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return False
            if any(self.headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "Via", "X-Real-IP", "CF-Connecting-IP")):
                return False
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            return host in ("127.0.0.1", "localhost", "::1")

        def _host_ok(self):
            """127.0.0.1 only: the Host must be this computer (a page elsewhere cannot rebind its name to us)."""
            if web.bound and web.bound[0] == "0.0.0.0":
                return True
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            return host in ("127.0.0.1", "localhost", "::1")

        def _send(self, code, body, ctype="application/json", extra=None, cache=False):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, default=_jsonable, separators=(",", ":")).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text", "application/json")) else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "private, max-age=86400" if cache else "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _cookie(self):
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    return v
            return None

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > BODY_MAX:
                return None
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, RecursionError):  # malformed or deeply nested JSON
                return None
            return d if isinstance(d, dict) else None

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"err": "host"})
            path = urlsplit(self.path).path
            if path in ("/", "/index.html"):
                return self._file(os.path.join(WEB_DIR, "index.html"), "text/html")
            if path.startswith("/static/"):
                name = path[8:]
                if name in STATIC:
                    return self._file(os.path.join(WEB_DIR, name), STATIC[name])
                if name in FILES:
                    return self._file(*FILES[name], cache=True)
                return self._send(404, {"err": "not found"})
            key = web.session(self._cookie())
            if path == "/api/session":
                r = web.radio
                return self._send(200, {"logged": bool(key), "name": r.name if key else None, "local": self._local(),
                                        "v": __import__("radio_lxst").__version__})
            if not key:
                return self._send(401, {"err": "login"})
            if path == "/api/theme":
                return self._send(200, themes(web.st.s.get("theme")))
            if path == "/api/consts":
                import client_lxmf  # the same ready commands as the remote window's Console
                import covers
                import station_ctl
                import station_lxmf as sl
                import station_page as sp
                import station_rrc as sr
                import station_schedule as sch
                import station_webmon
                rl = __import__("radio_lxst")
                return self._send(200, {
                    "presets": list(client_lxmf.ADMIN_PRESETS + client_lxmf.REMOTE_PRESETS),
                    "effects": list(covers.EFFECTS), "beat": list(station_ctl.BEAT_CHOICES),
                    "loop_n": list(rl.LOOP_CHOICES), "loop_times": list(rl.LOOP_TIMES),
                    "jingle_fades": list(rl.JINGLE_FADES), "ann_min": rl.ANNOUNCE_MIN_EVERY,
                    "ann_gap": rl.ANNOUNCE_MIN_GAP, "lxmf_min_h": rl.LXMF_MIN_EVERY_H, "master": _master_consts(),
                    "norm_lufs": list(rl.NORM_LUFS),
                    "replies": {"lxmf": [list(x) for x in sl.REPLY_LABELS], "rrc": [list(x) for x in sl.RRC_LABELS],
                                "ph": list(sl.PLACEHOLDERS), "rrc_ph": list(sl.RRC_PLACEHOLDERS),
                                "rrc_extra": {k: list(v) for k, v in sl.RRC_EXTRA.items()},
                                "defaults": dict(sl.DEFAULT_REPLIES)},
                    "np_min": sr.NP_MIN, "palettes": list(sp.PALETTES), "page_ann_min": sp.ANNOUNCE_MIN,
                    "days": list(sch.DAYS),
                    "mon_q": [[k, v[0]] for k, v in station_webmon.QUALITIES.items()],
                    "mon_default": station_webmon.DEFAULT_QUALITY})
            if path.startswith("/api/pic/"):
                h = path[9:]
                if len(h) != 16 or any(c not in "0123456789abcdef" for c in h):
                    return self._send(404, {"err": "not found"})
                d = picture_json(web.radio.picture(h))
                return self._send(200, d, cache=True) if d else self._send(404, {"err": "not found"})
            if path == "/api/monitor":
                return self._monitor(self._cookie())
            if path in ("/api/art_preview", "/api/art_list", "/api/art_img"):
                return self._art(path)
            return self._send(404, {"err": "not found"})

        def _art(self, path):
            """Cover studio of the art plugin: preview through an effect, the kept and backup pictures."""
            from urllib.parse import parse_qs
            import covers
            import numpy as np
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            r = web.radio
            h, stu = getattr(r, "plugins", None), getattr(r, "art_studio", None)
            if h is None or stu is None:
                return self._send(503, {"err": "the station is not ready yet"})

            def pj(a):
                return {"w": int(a.shape[1]), "h": int(a.shape[0]), "ms": [0],
                        "f": [base64.b64encode(np.ascontiguousarray(a, np.uint8).tobytes()).decode("ascii")]} \
                    if a is not None else None
            if path == "/api/art_preview":
                try:
                    px = max(32, min(256, int(q.get("px") or 160)))
                except ValueError:
                    px = 160
                try:
                    vals = json.loads(q["v"]) if q.get("v") else None
                except ValueError:
                    return self._send(400, {"err": "bad settings"})
                lg, cv, err = h.art_preview(q.get("file") or "", px, q.get("fx") or "original", vals)
                return self._send(200, {"logo": pj(lg), "cover": pj(cv), "err": err})
            kind = "kept" if q.get("kind") != "backup" else "backup"
            if path == "/api/art_list":
                items = []
                for n in (stu.kept() if kind == "kept" else stu.backups()):
                    label = n
                    if kind == "backup":
                        try:
                            what, folder = stu.backup_target(n)
                            label = {"logo": "Logo", "default": "Default cover"}.get(what, f"Cover of {folder}")
                        except ValueError:
                            pass
                    items.append({"name": n, "label": label})
                return self._send(200, {"items": items[:200]})
            p = stu.path(kind, q.get("name") or "")
            fr = covers.load(p, 96, "fit") if p else []
            if not fr:
                return self._send(404, {"err": "not found"})
            return self._send(200, pj((fr[0][0] * 255 + 0.5).astype(np.uint8)), cache=True)

        def _themes(self, path, d):
            """Theme editor: save (one theme, or the many of an imported file), delete, read a pasted/loaded text."""
            name = str(d.get("name") or "").strip()[:24]
            try:
                if path == "/api/theme_read":
                    items = read_theme_text(d.get("text"))
                    return self._send(200, {"items": [[n, p, notes] for n, p, notes in items]})
                if path == "/api/theme_save":
                    many = d.get("items")
                    if isinstance(many, list):  # a whole custom_themes.json: all kept, none replaced
                        names = save_themes([(i[0], i[1]) for i in many[:200] if isinstance(i, list) and len(i) >= 2],
                                            replace=False)
                    else:
                        if not name:
                            return self._send(400, {"err": "Give the theme a name"})
                        if name in _builtin_themes():
                            return self._send(400, {"err": f"{name} is a built-in theme: choose another name"})
                        names = save_themes([(name, d.get("parts"))])
                    RNS.log(f"Web control: theme {', '.join(names)} saved from {self._ip()}", RNS.LOG_NOTICE)
                    return self._send(200, {"names": names, **themes(web.st.s.get("theme"))})
                if name not in themes(None)["custom"]:
                    return self._send(400, {"err": f"{name or 'That'} is not a custom theme"})
                delete_theme(name)
                RNS.log(f"Web control: theme {name} deleted from {self._ip()}", RNS.LOG_NOTICE)
                return self._send(200, themes(web.st.s.get("theme")))
            except ValueError as e:
                return self._send(400, {"err": str(e)})
            except OSError as e:
                return self._send(500, {"err": f"Could not save: {e}"})

        def _monitor(self, token):
            """What goes on air as Ogg Opus, for an <audio> of the page, until the page goes away."""
            from urllib.parse import parse_qs
            import station_webmon
            if self.command == "HEAD":
                return self._send(200, b"", "audio/ogg")
            qs = parse_qs(urlsplit(self.path).query)
            r = web.radio
            with _use_lock:
                if r.web_monitor is None:
                    r.web_monitor = station_webmon.WebMonitor()
            s = r.web_monitor.open((qs.get("page") or [""])[0], (qs.get("q") or [""])[0])
            if s is None:
                return self._send(429, {"err": f"{station_webmon.MAX_STREAMS} browsers listen already"})
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "audio/ogg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
                checked = time.monotonic()
                for chunk in r.web_monitor.chunks(s):
                    if time.monotonic() - checked > 5:  # logged out, or a new password: the audio stops too
                        checked = time.monotonic()
                        if not web.session(token):
                            break
                    if chunk:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    s.sent = time.monotonic()
            except (OSError, ValueError):
                pass  # the browser went away
            finally:
                r.web_monitor.close(s)

        def _file(self, p, ctype, cache=False):
            try:
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                return self._send(404, {"err": "not found"})
            self._send(200, data, ctype, cache=cache)

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {"err": "host"})
            # a page of another site cannot add this header without asking first (and nobody answers it)
            if self.headers.get("X-Radio-Lxst") != "1":
                return self._send(403, {"err": "header"})
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self._send(403, {"err": "origin"})
            path = urlsplit(self.path).path
            d = self._body()
            if d is None:
                return self._send(400, {"err": "bad request"})
            if path == "/api/login":
                token, err = web.login(self._ip(), d.get("pw"))
                if not token:
                    return self._send(403, {"err": err})
                return self._send(200, {"ok": 1}, extra={
                    "Set-Cookie": f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={MAX_AGE_S}"})
            key = web.session(self._cookie())
            if not key:
                return self._send(401, {"err": "login"})
            remote = getattr(web.radio, "remote", None)
            if path == "/api/logout":
                web.logout(key)
                return self._send(200, {"ok": 1}, extra={
                    "Set-Cookie": f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
            if remote is None:
                return self._send(503, {"err": "the station is not ready yet"})
            if path in ("/api/theme_save", "/api/theme_delete", "/api/theme_read"):
                return self._themes(path, d)
            if path == "/api/state":
                out = remote.web_state("web:" + key[:16], f"web {self._ip()}", d)
                out["use"] = usage()
                wm, page = getattr(web.radio, "web_monitor", None), d.get("mon_page")
                if wm is not None and isinstance(page, str) and page:
                    out["mon"] = wm.info(page[:32])
                if out.get("bands") is not None:
                    out["bands"] = list(out["bands"])
                pl = out.get("pl")
                if isinstance(pl, dict) and isinstance(pl.get("rows"), (bytes, bytearray)):
                    import zlib  # the remote window gets it compressed for the Link, the browser as JSON
                    pl = out["pl"] = dict(pl)
                    pl["rows"] = json.loads(zlib.decompress(pl["rows"]).decode("utf-8"))
                return self._send(200, out)
            if path == "/api/master_curve":
                import master as mastering
                import numpy as np
                g = d.get("gains")
                gains = [max(-12.0, min(12.0, float(x))) for x in g][:7] if isinstance(g, list) and len(g) == 7 \
                    and all(isinstance(x, (int, float)) for x in g) else None
                fr = 20 * (22000 / 20) ** (np.arange(CURVE_N) / (CURVE_N - 1))
                db = mastering.response_db(fr, bool(d.get("low_cut")), bool(d.get("high_cut")), gains)
                return self._send(200, {"db": [round(float(x), 2) for x in np.clip(db, -15, 15)]})
            if path == "/api/browse":
                if not self._local():
                    return self._send(403, {"err": "only on the station's computer"})
                return self._send(200, browse(d.get("path"), d.get("kind"), web.st.s.get("folder")))
            if path == "/api/ctl":
                return self._send(200, remote.web_ctl("web:" + key[:16], f"remote web {self._ip()}",
                                                      {"line": d.get("line"), "order": d.get("order")}
                                                      if d.get("order") is not None else d.get("line"), local=self._local()))
            return self._send(404, {"err": "not found"})
    return H
