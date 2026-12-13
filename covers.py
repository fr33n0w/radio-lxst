# Station logo and track covers: read by ffmpeg, drawn by an effect here (numpy), sent to players as they are.
# A picture = {"w", "h", "ms": [frame ms], "p": palette bytes or absent, "f": zlib(all frames)}, named by a hash.
import hashlib
import os
import re
import subprocess
import threading
import zlib
from collections import OrderedDict

import numpy as np

LOGO_PX = 96    # logo box on the displays (100% UI)
COVER_PX = 64   # track cover box, left of waveform and progress bar
MAX_FRAMES = 16
MAX_BYTES = 120000  # a picture bigger than this once packed is sent as its first frame only
HD_PX = 256         # the big version for the zoom window, made only when a player asks
HD_KEEP = 10
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
FOLDER_NAMES = ("cover", "folder", "front", "album", "artwork")
EFFECTS = (("lkd", "LKD blue"), ("neon", "LKD neon"), ("dots", "Dot matrix"), ("lcd", "LCD"),
           ("scan", "Scanlines"), ("ansi", "ANSI art"), ("original", "Original"))
EFFECT_NAMES = dict(EFFECTS)
NO_WINDOW = 0x08 if os.name == "nt" else 0  # DETACHED_PROCESS: no console for ffmpeg
HERE = os.path.dirname(os.path.abspath(__file__))


def effect_key(text):
    """'LKD blue' / 'lkd' -> 'lkd'; unknown -> None."""
    t = (text or "").strip().lower()
    for k, n in EFFECTS:
        if t in (k, n.lower()):
            return k
    return None


# ---------- reading

def _ffmpeg(args, timeout=20):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *args], capture_output=True, timeout=timeout,
                       creationflags=NO_WINDOW)
    return r.stdout


def _duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
        return float(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def load(path, px, fit="cover", animated=False):
    """[(frame float h x w x 3 in 0..1, ms)] of a picture (or the art inside an audio file), [] if none."""
    vf = (f"scale={px}:{px}:force_original_aspect_ratio=increase:flags=area,crop={px}:{px}" if fit == "cover" else
          f"scale={px}:{px}:force_original_aspect_ratio=decrease:flags=area,pad={px}:{px}:(ow-iw)/2:(oh-ih)/2:black")
    ms = 0
    if animated and path.lower().endswith((".gif", ".webp")):
        d = _duration(path)
        if d > 0.15:
            fps = min(12.0, MAX_FRAMES / d)
            vf = f"fps={fps:.3f}," + vf
            ms = int(1000 / fps)
    try:
        raw = _ffmpeg(["-i", path, "-an", "-frames:v", str(MAX_FRAMES if ms else 1), "-vf", vf + ",format=rgb24",
                       "-f", "rawvideo", "-"])
    except (OSError, subprocess.SubprocessError):
        return []
    n = len(raw) // (px * px * 3)
    if not n:
        return []
    a = np.frombuffer(raw[:n * px * px * 3], np.uint8).reshape(n, px, px, 3).astype(np.float32) / 255
    return [(a[i], ms or 0) for i in range(n)]


def find_cover(track, storage, default="", hidden=False):
    """The picture of a track: user's covers/tracks, covers/folders, the art inside the file, cover.jpg beside it,
    the default cover. Hidden titles: folder pictures and the default only (a track's own picture may tell it)."""
    stem = os.path.splitext(os.path.basename(track))[0]
    folder = os.path.basename(os.path.dirname(track))
    found = _find_cover(track, storage, stem, folder, hidden)
    if found:
        return found
    return default if default and os.path.isfile(default) else None


def _find_cover(track, storage, stem, folder, hidden):
    for sub, name in ((("folders", folder),) if hidden else (("tracks", stem), ("folders", folder))):
        d = os.path.join(storage, "covers", sub)
        for ext in IMAGE_EXT:
            p = os.path.join(d, name + ext)
            if os.path.isfile(p):
                return p
    if not hidden and has_art(track):
        return track
    try:
        here = os.listdir(os.path.dirname(track))
    except OSError:
        return None
    pics = {f.lower(): f for f in here if f.lower().endswith(IMAGE_EXT) and not f.startswith("._")}
    for n in FOLDER_NAMES:
        for ext in IMAGE_EXT:
            if n + ext in pics:
                return os.path.join(os.path.dirname(track), pics[n + ext])
    return None


def has_art(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=index",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
        return bool(r.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


# ---------- effects (float frames 0..1 in, out)

def _luma(a):
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def _norm(l):
    lo, hi = np.percentile(l, 2), np.percentile(l, 98)
    return np.clip((l - lo) / max(0.05, hi - lo), 0, 1)


def _up(a, k):
    return np.repeat(np.repeat(a, k, 0), k, 1)


BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16
LKD_BLUE = np.array([[0.0, 0.02, 0.07], [0.0, 0.25, 0.62], [0.1, 0.6, 1.0], [0.75, 0.95, 1.0]], np.float32)
ANSI16 = np.array([[0, 0, 0], [170, 0, 0], [0, 170, 0], [170, 85, 0], [0, 0, 170], [170, 0, 170], [0, 170, 170],
                   [170, 170, 170], [85, 85, 85], [255, 85, 85], [85, 255, 85], [255, 255, 85], [85, 85, 255],
                   [255, 85, 255], [85, 255, 255], [255, 255, 255]], np.float32) / 255


def _dither_levels(l, n):
    """0..1 -> integer levels 0..n-1 with an ordered dither, like the 4 tones of a car stereo display."""
    h, w = l.shape
    th = np.tile(BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w] - 0.5
    return np.clip(np.floor(l * (n - 1) + 0.5 + th * 0.9), 0, n - 1).astype(int)


def _grid(big, k=2, dark=0.3):
    big[k - 1::k] *= dark
    big[:, k - 1::k] *= dark
    return big


def _sweep(shape, t):
    """Light moving across in a diagonal, t 0..1 (None = no light)."""
    if t is None:
        return 0
    hh, ww = shape
    xx = np.arange(ww)[None, :] + np.arange(hh)[:, None] * 0.5
    pos = t * (ww + hh * 0.5 + 16) - 8
    return np.exp(-((xx - pos) / 4.0) ** 2)


def fx_lkd(a, t=None):
    """Pioneer car stereo: 2x2 pixels, 4 blue tones with dither, the dot grid; t = the light passing."""
    h, w = a.shape[:2]
    small = a.reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
    l = np.clip(_norm(_luma(small)) + _sweep(small.shape[:2], t) * 0.5, 0, 1)
    return _grid(_up(LKD_BLUE[_dither_levels(l, 4)], 2))


def fx_neon(a, t=None):
    h, w = a.shape[:2]
    small = a.reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
    l = _luma(small)[..., None]
    s = np.clip(small + (small - l) * 1.2, 0, 1)
    s = np.clip(s + _sweep(small.shape[:2], t)[..., None] * 0.45 if t is not None else s, 0, 1)
    return _grid(_up(np.round(s * 3) / 3, 2))


def fx_dots(a, t=None, cell=4):
    h, w = a.shape[:2]
    small = a.reshape(h // cell, cell, w // cell, cell, 3).mean((1, 3))
    yy, xx = np.mgrid[0:cell, 0:cell] + 0.5
    d = np.hypot(yy - cell / 2, xx - cell / 2) / (cell / 2)
    mask = np.tile(np.clip((0.95 - d) * 4, 0, 1), (h // cell, w // cell))[..., None]
    return _up(small, cell) * mask + np.array([0.02, 0.02, 0.04]) * (1 - mask)


def fx_lcd(a, t=None):
    on = _dither_levels(_norm(_luma(a)), 2).astype(bool)
    return np.where(on[..., None], np.array([0.45, 1.0, 0.55]), np.array([0.02, 0.06, 0.03]))


def fx_scan(a, t=None):
    out = a.copy()
    out[1::2] *= 0.45
    out[..., 0] = np.roll(out[..., 0], 1, 1)
    out[..., 2] = np.roll(out[..., 2], -1, 1)
    return np.clip(out * 1.15, 0, 1)


def fx_ansi(a, t=None, cw=4):
    h, w = a.shape[:2]
    small = a.reshape(h // cw, cw, w // cw, cw, 3).mean((1, 3))
    q = ANSI16[((small[..., None, :] - ANSI16) ** 2).sum(-1).argmin(-1)]
    out = _up(q, cw)
    out[cw * 2 - 1::cw * 2] *= 0.82
    return out


FX = {"lkd": fx_lkd, "neon": fx_neon, "dots": fx_dots, "lcd": fx_lcd, "scan": fx_scan, "ansi": fx_ansi,
      "original": lambda a, t=None: a}
SWEEP = ("lkd", "neon")  # effects with the passing light
SWEEP_FRAMES, SWEEP_MS, HOLD_MS = 12, 70, 4000


INK = {"lkd": LKD_BLUE[3], "lcd": np.array([0.45, 1.0, 0.55])}  # small letters on top: the effect's brightest tone


def render(frames, effect):
    """[(frame, ms)] -> [(uint8 frame, ms)] with the effect; a still picture under LKD gets the passing light.
    A frame may carry a third item, a mask of small letters painted afterwards in the effect's ink."""
    f = FX.get(effect, fx_lkd)
    mask = frames[0][2] if len(frames[0]) > 2 else None
    if len(frames) == 1 and effect in SWEEP:
        a = frames[0][0]
        out = [(f(a), HOLD_MS)] + [(f(a, (i + 1) / (SWEEP_FRAMES + 1)), SWEEP_MS) for i in range(SWEEP_FRAMES)]
    else:
        out = [(f(a), (fr[1] or HOLD_MS)) for fr in frames for a in (fr[0],)]
    if mask is not None:
        ink = INK.get(effect, np.array([1.0, 1.0, 1.0]))
        out = [(np.where(mask[..., None], ink, a), ms) for a, ms in out]
    return [((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8), ms) for a, ms in out]


# ---------- generic pictures: the station's name with the icon, the missing cover

FONT5 = {  # 5x7, rows top to bottom
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01111 10000 10000 10000 10000 10000 01111", "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01111 10000 10000 10011 10001 10001 01111", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "01110 00100 00100 00100 00100 00100 01110", "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 11001 10101 10011 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 10101 01010", "X": "10001 10001 01010 00100 01010 10001 10001",
    "Y": "10001 10001 01010 00100 00100 00100 00100", "Z": "11111 00001 00010 00100 01000 10000 11111",
    "0": "01110 10011 10101 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    "-": "00000 00000 00000 11111 00000 00000 00000", ".": "00000 00000 00000 00000 00000 01100 01100",
    "!": "00100 00100 00100 00100 00100 00000 00100", "?": "01110 10001 00001 00010 00100 00000 00100",
    "&": "01100 10010 10100 01000 10101 10010 01101", "'": "00100 00100 01000 00000 00000 00000 00000",
    ":": "00000 01100 01100 00000 01100 01100 00000", "+": "00000 00100 00100 11111 00100 00100 00000",
    "/": "00001 00010 00010 00100 01000 01000 10000", "@": "01110 10001 10111 10101 10111 10000 01111",
    "#": "01010 01010 11111 01010 11111 01010 01010", " ": "00000 00000 00000 00000 00000 00000 00000",
}


def _text_lines(name, cols):
    words = []
    for wd in re.sub(r"[^A-Z0-9\-\.!\?&':\+/@# ]", " ", (name or "").upper()).split():
        if len(wd) > cols and "-" in wd:  # RADIO-LXST: break after the dash
            parts = wd.split("-")
            words += [p + "-" for p in parts[:-1]] + [parts[-1]]
        else:
            words.append(wd)
    lines, cur = [], ""
    for wd in words:
        while len(wd) > cols:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(wd[:cols])
            wd = wd[cols:]
        if not cur:
            cur = wd
        elif cur.endswith("-") and len(cur) + len(wd) <= cols:
            cur += wd
        elif len(cur) + 1 + len(wd) <= cols:
            cur += " " + wd
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines or ["RADIO-LXST"]


def _draw_text(img, lines, y0, k, colour):
    px = img.shape[0]
    for i, line in enumerate(lines):
        x0 = (px - len(line) * 6 * k + k) // 2
        x0 -= x0 % 2  # on the 2 px grid
        for j, ch in enumerate(line):
            rows = FONT5.get(ch, FONT5[" "]).split()
            for r, bits in enumerate(rows):
                for b, on in enumerate(bits):
                    if on == "1":
                        y, x = y0 + (i * 9 + r) * k, x0 + (j * 6 + b) * k
                        img[y:y + k, x:x + k] = colour


def generic_logo(name, px=LOGO_PX):
    """The station's name under the radio-lxst icon, in pixel letters: big ones on the 2 px grid of the LKD
    effects; a long name gets a smaller icon, then small letters."""
    name = (name or "").strip() or "radio-lxst"
    for icon_px, k in ((px // 2, 2), (px // 3, 2), (px // 2, 1), (px // 3, 1)):
        top = 4 + icon_px + 4
        room = px - top - 2
        cols = (px - 4) // (6 * k)
        lines = _text_lines(name, cols)
        whole = all(len(w) <= cols for w in re.split(r"[ \-]", name.upper()) if w)
        if len(lines) * 9 * k - 2 * k <= room and (whole or k == 1):
            break
    lines = lines[:max(1, (room + 2 * k) // (9 * k))]
    img = np.zeros((px, px, 3), np.float32)
    plain = os.path.join(HERE, "icons", "station-plain-256.png")  # without the app tile behind
    icon = load(plain if os.path.isfile(plain) else os.path.join(HERE, "icons", "station-256.png"), icon_px, "fit")
    if icon:
        x = (px - icon_px) // 2
        img[4:4 + icon_px, x:x + icon_px] = icon[0][0]
    y = top + max(0, (room - (len(lines) * 9 * k - 2 * k)) // 2)
    if k == 2:  # big letters go through the effect with the icon
        _draw_text(img, lines, y - y % 2, k, np.array([1.0, 1.0, 1.0]))
        return [(img, 0)]
    mask = np.zeros((px, px, 3), np.float32)  # small ones are drawn on top afterwards, sharp
    _draw_text(mask, lines, y, 1, np.array([1.0, 1.0, 1.0]))
    return [(img, 0, mask[..., 0] > 0)]


def missing_cover(px=COVER_PX):
    """A grey record: the track has no picture."""
    yy, xx = np.mgrid[0:px, 0:px] + 0.5
    r = np.hypot(yy - px / 2, xx - px / 2) / (px / 2)
    img = np.zeros((px, px, 3), np.float32)
    disc = r < 0.94
    grooves = 0.22 + 0.06 * (np.sin(r * 60) > 0)
    img[disc] = grooves[disc, None]
    img[(r < 0.34) & disc] = 0.55
    img[r < 0.06] = 0.0
    return [(img, 0)]


# ---------- packing for the network

def _quantize(arr):
    """uint8 frames -> at most 6x7x6 colours, ordered dither (a photo at HD size, small once packed)."""
    h, w = arr.shape[1:3]
    bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5
    t = np.tile(bayer, (h // 4 + 1, w // 4 + 1))[:h, :w][None, ..., None]
    lv = np.array([5, 6, 5], np.float32)
    q = np.clip(np.round(arr.astype(np.float32) / 255 * lv + t), 0, lv)
    return (q / lv * 255 + 0.5).astype(np.uint8)


def pack(frames, quantize=False):
    """[(uint8 frame, ms)] -> dict to send; palette when 256 colours or fewer (quantize: always)."""
    arr = np.stack([f for f, _ in frames])
    n, h, w, _ = arr.shape
    flat = arr.reshape(-1, 3)
    cols, idx = np.unique(flat, axis=0, return_inverse=True)
    if len(cols) > 256 and quantize:
        arr = _quantize(arr)
        flat = arr.reshape(-1, 3)
        cols, idx = np.unique(flat, axis=0, return_inverse=True)
    if len(cols) <= 256:
        out = {"w": w, "h": h, "ms": [int(ms) for _, ms in frames], "p": cols.astype(np.uint8).tobytes(),
               "f": zlib.compress(idx.astype(np.uint8).tobytes(), 9)}
    else:
        out = {"w": w, "h": h, "ms": [int(ms) for _, ms in frames], "f": zlib.compress(arr.tobytes(), 9)}
    if len(out["f"]) > MAX_BYTES and n > 1:
        return pack(frames[:1], quantize)
    return out


def unpack(d):
    """Sent dict -> [(uint8 frame h x w x 3, ms)], [] if broken."""
    try:
        w, h, ms = int(d["w"]), int(d["h"]), [int(x) for x in d["ms"]]
        if not (0 < w <= 512 and 0 < h <= 512 and 0 < len(ms) <= MAX_FRAMES + SWEEP_FRAMES + 1):
            return []
        raw = zlib.decompressobj().decompress(d["f"], w * h * 3 * len(ms) + 1)
        if d.get("p"):
            pal = np.frombuffer(d["p"], np.uint8).reshape(-1, 3)
            arr = pal[np.frombuffer(raw, np.uint8).reshape(len(ms), h, w)]
        else:
            arr = np.frombuffer(raw, np.uint8).reshape(len(ms), h, w, 3)
        return [(arr[i], ms[i]) for i in range(len(ms))]
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, zlib.error):
        return []


def pic_hash(d):
    return hashlib.sha256(d["f"] + (d.get("p") or b"") + repr((d["w"], d["h"], d["ms"])).encode()).hexdigest()[:16]


def to_ppm(frame, px=None):
    """uint8 frame -> PPM bytes for Tk PhotoImage, scaled to px by nearest pixel (the pixels stay sharp)."""
    if px and px != frame.shape[0]:
        ix = (np.arange(px) * frame.shape[0] / px).astype(int)
        frame = frame[ix][:, ix]
    h, w = frame.shape[:2]
    return b"P6 %d %d 255\n" % (w, h) + np.ascontiguousarray(frame).tobytes()


# ---------- the station's side

class Covers:
    """Pictures the station has made: by hash, made in the background, the last ones kept."""
    KEEP = 40

    def __init__(self, storage, log=None):
        self.storage = storage
        self.log = log or (lambda m: None)
        self.lock = threading.Lock()
        self.pics = OrderedDict()  # hash -> packed dict
        self.made = {}             # (kind, source, effect, mtime, name) -> hash ("" = none)
        self.busy = set()
        self.recipes = OrderedDict()  # hash -> make(px): the same picture drawn bigger
        self.hd_pics = OrderedDict()  # hash of the small one -> packed big one
        self.hd_busy = set()
        self.hd_fail = set()
        os.makedirs(os.path.join(storage, "covers", "tracks"), exist_ok=True)
        os.makedirs(os.path.join(storage, "covers", "folders"), exist_ok=True)
        os.makedirs(os.path.join(storage, "covers", "station"), exist_ok=True)

    def get(self, h):
        with self.lock:
            return self.pics.get(h)

    def _store(self, key, frames, make=None):
        d = pack(frames)
        h = pic_hash(d)
        with self.lock:
            if make:
                self.recipes[h] = make
                self.recipes.move_to_end(h)
                while len(self.recipes) > 200:
                    self.recipes.popitem(last=False)
            self.pics[h] = d
            self.pics.move_to_end(h)
            while len(self.pics) > self.KEEP:
                self.pics.popitem(last=False)
            self.made[key] = h
            self.busy.discard(key)
        return h

    def _want(self, key, make):
        """Hash when made, None while it is being made (once, in a thread)."""
        with self.lock:
            if key in self.made and (not self.made[key] or self.made[key] in self.pics):
                return self.made[key]
            if key in self.busy:
                return None
            self.busy.add(key)

        def work():
            try:
                frames = make()
                if frames:
                    self._store(key, frames, make)
                    return
            except Exception as e:
                self.log(f"Cover: {type(e).__name__}: {e}")
            with self.lock:
                self.made[key] = ""
                self.busy.discard(key)
        threading.Thread(target=work, daemon=True).start()
        return None

    def logo(self, path, effect, name):
        """Hash of the station logo (picture or the name with the icon), None while making it."""
        path = path if path and os.path.isfile(path) else ""
        try:
            mt = os.path.getmtime(path) if path else 0
        except OSError:
            mt = 0
        key = ("logo", path, effect, mt, "" if path else (name or ""))

        def make(px=LOGO_PX):
            src = load(path, px, "fit", animated=True) if path else []
            if path and not src:
                self.log(f"Logo: could not read {path}, the name is shown instead")
            return render(src or generic_logo(name, LOGO_PX), effect)  # pixel letters: same at every size
        h = self._want(key, make) or None
        if h:
            self.hd(h)  # the big logo made ahead: the zoom window gets it at once
        return h

    def cover(self, track, effect, default="", hidden=False):
        """Hash of a track's cover (or the grey record), None while making it. Hidden titles: folder or default
        cover only, nothing (logo alone) without one."""
        if not track:
            return None
        if hidden:  # same folder, same picture: one key per folder, not per track
            track = os.path.join(os.path.dirname(track), "")
        mt = []  # a picture added or changed is seen at the next track
        for p in (default, os.path.dirname(track), os.path.join(self.storage, "covers", "folders"),
                  os.path.join(self.storage, "covers", "tracks")):
            try:
                mt.append(os.path.getmtime(p) if p else 0)
            except OSError:
                mt.append(0)
        key = ("cover", track, effect, tuple(mt), (default, hidden))

        def make(px=COVER_PX):
            p = find_cover(track, self.storage, default, hidden)
            src = load(p, px, "cover") if p else []
            if hidden and not src:
                return []
            return render(src or missing_cover(px), effect)
        return self._want(key, make) or None

    def hd(self, h):
        """The big version (HD_PX) of a picture made here, by the small one's hash; None while making it."""
        with self.lock:
            d = self.hd_pics.get(h)
            if d is not None:
                self.hd_pics.move_to_end(h)
                return d
            make = self.recipes.get(h)
            if make is None or h in self.hd_busy or h in self.hd_fail:
                return None
            self.hd_busy.add(h)

        def work():
            try:
                frames = make(HD_PX)
                if frames:
                    d = pack(frames, quantize=True)
                    with self.lock:
                        self.hd_pics[h] = d
                        while len(self.hd_pics) > HD_KEEP:
                            self.hd_pics.popitem(last=False)
            except Exception as e:
                self.hd_fail.add(h)  # not tried again at every call
                self.log(f"Cover HD: {type(e).__name__}: {e}")
            finally:
                with self.lock:
                    self.hd_busy.discard(h)
        threading.Thread(target=work, daemon=True).start()
        return None

    def save_logo(self, path, name="logo"):
        """A picture picked as logo (or default cover): copied into storage/covers/station (kept if the original
        moves)."""
        ext = os.path.splitext(path)[1].lower()
        if ext not in IMAGE_EXT:
            raise ValueError("not a picture (png, jpg, gif, webp, bmp)")
        dst = os.path.join(self.storage, "covers", "station", name + ext)
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(dst)):
            return dst
        for e in IMAGE_EXT:
            old = os.path.join(self.storage, "covers", "station", name + e)
            if os.path.isfile(old) and old != dst:
                os.remove(old)
        with open(path, "rb") as f, open(dst, "wb") as g:
            g.write(f.read())
        return dst
