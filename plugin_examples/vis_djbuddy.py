"""DJ Buddy: a little DJ walks on the spectrum, hops on the kicks, stops now and then to shout something."""
import random
import unicodedata

import numpy as np

NAME = "DJ Buddy"
KIND = "vis"
PLACE = "display"  # lives in the player's display, never in a window
ABOUT = ("A little DJ with headphones and shades walks on the spectrum, hops on the kicks, stops to shout DJ lines "
         "and says the track on air. Your lines: separate them with |.")
PARAMS = {
    "speed": (0.2, 3.0, 1.0, "x"),
    "talk_every": (5.0, 120.0, 20.0, "s"),
    "say_track": True,
    "shirt": ["red", "blue", "green", "purple", "orange", "black"],
    "skin": ["light", "medium", "tan", "brown", "dark"],
    "bars": ["green", "amber", "blue", "rainbow", "off"],
    "my_lines": "",
}
LINES = [
    "PUMP IT!", "HANDS UP!", "CLAP YOUR HANDS FOLKS!", "DJ BUDDY FOR YOU BABY", "DROP THE BASS!", "MAKE SOME NOISE!",
    "LOUDER!", "ONE MORE TIME!", "FEEL THE BEAT", "WHAT A TUNE!", "EVERYBODY DANCE!", "TURN IT UP!",
    "IS EVERYBODY READY?", "BOOM BOOM BOOM!", "NO SLEEP TONIGHT", "JUMP JUMP JUMP!", "THIS ONE IS FIRE",
    "BASS IN YOUR FACE", "LET'S GO!", "PARTY PEOPLE!", "SAY YEAH!", "KEEP ON MOVING", "RESPECT THE GROOVE",
    "SHAKE IT!", "WE'RE ON AIR, BABY", "STAY TUNED!", "I LOVE THIS TRACK", "REWIND!", "PUT YOUR HANDS IN THE AIR",
    "CAN YOU FEEL IT?", "GROOVE IS IN THE HEART", "DANCE LIKE NOBODY'S WATCHING", "WHO'S IN THE HOUSE?",
    "FROM THE MESH WITH LOVE", "NO WIFI, NO PROBLEM", "OFF THE GRID, ON THE BEAT", "BEST RADIO IN THE MESH",
    "WAVE YOUR HANDS!", "LOVE YOU, LISTENERS!", "DON'T STOP THE MUSIC", "OH YEAH!", "FEEL GOOD MUSIC",
]
TRACK_LINES = ["NOW PLAYING: {t}", "{t} - WHAT A TUNE!", "THIS IS {t}!", "TURN IT UP: {t}", "{t}, BABY!"]
STATION_LINES = ["YOU'RE ON {s}!", "{s} ON AIR!", "STAY WITH {s}"]

FONT = {  # 5x7 block letters
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01110 10001 10000 10000 10000 10001 01110", "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01110 10001 10000 10111 10001 10001 01111", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "01110 00100 00100 00100 00100 00100 01110", "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 11001 10101 10011 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 10101 01010", "X": "10001 10001 01010 00100 01010 10001 10001",
    "Y": "10001 10001 01010 00100 00100 00100 00100", "Z": "11111 00001 00010 00100 01000 10000 11111",
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    "!": "00100 00100 00100 00100 00100 00000 00100", "?": "01110 10001 00001 00010 00100 00000 00100",
    "'": "00100 00100 01000 00000 00000 00000 00000", ".": "00000 00000 00000 00000 00000 01100 01100",
    ",": "00000 00000 00000 00000 01100 00100 01000", "-": "00000 00000 00000 11111 00000 00000 00000",
    "&": "01100 10010 10100 01000 10101 10010 01101", "+": "00000 00100 00100 11111 00100 00100 00000",
    ":": "00000 01100 01100 00000 01100 01100 00000", "/": "00001 00010 00010 00100 01000 01000 10000",
    "(": "00010 00100 01000 01000 01000 00100 00010", ")": "01000 00100 00010 00010 00010 00100 01000",
    "#": "01010 11111 01010 01010 11111 01010 00000", " ": "00000 00000 00000 00000 00000 00000 00000",
}

# the buddy, 12 x 20 cells. . = clear, letters = colours below
HEAD_SIDE = ["....EEEE....", "...EHHHHE...", "...HHHHHHHH.", "...RSSSSS...", "..RRSGGGGg..", "..RRSSSSSS..",
             "...SSSSMS...", "....SSSS...."]
BODY_SIDE = ["...cCCCCc...", "..cCCCCCCc..", "..CCCCCCCC..", "...CCCCCCS..", "...CCCCCS...", "...PPPPPP..."]
HEAD_FRONT = ["....EEEE....", "...EHHHHE...", "..EHHHHHHE..", ".RRSSSSSSRR.", ".RRGgGGgGRR.", ".RRSSSSSSRR.",
              "...SSMMSS...", "....SSSS...."]
HEAD_TALK = HEAD_FRONT[:6] + ["...SMKKMS...", "....SMMS...."]
BODY_FRONT = ["..cCCCCCCc..", ".SCCCCCCCCS.", ".SCCCCCCCCS.", ".S.CCCCCC.S.", "...CCCCCC...", "...PPPPPP..."]
BODY_UP = ["ScCCCCCCCCcS", "..CCCCCCCC..", "..CCCCCCCC..", "...CCCCCC...", "...CCCCCC...", "...PPPPPP..."]
ARMS_UP = ["S..........S", "c..........c", "c..........c"]  # over the head rows 5..7
LEGS_WALK = [
    ["...PP..PP...", "..PP....PP..", "..PP....PP..", ".PP......PP.", ".PP......PP.", ".BB......BBB"],
    ["....PPPP....", "....PPPP....", "....PPPP....", "....PP.PP...", "....PP.PP...", "....BBBBBB.."],
    ["....PP.PP...", "...PP...PP..", "...PP...PP..", "..PP.....PP.", "..PP.....PP.", "..BB.....BBB"],
    ["....PPPP....", "....PPPP....", "....PPPP....", "....PP.PP...", "....PP.PP...", "....BBBBBB.."],
]
LEGS_FRONT = ["...PP..PP...", "...PP..PP...", "...PP..PP...", "...PP..PP...", "...PP..PP...", "..BBB..BBB.."]
SHIRTS = {"red": (215, 40, 50), "blue": (40, 90, 215), "green": (40, 170, 70), "purple": (140, 60, 200),
          "orange": (240, 130, 30), "black": (35, 35, 40)}
SKINS = {"light": (250, 215, 185), "medium": (230, 180, 140), "tan": (200, 145, 100), "brown": (150, 100, 65),
         "dark": (100, 65, 45)}
BARS = {"green": (40, 220, 90), "amber": (255, 170, 30), "blue": (60, 140, 255)}
_s = {"key": None}


def _clean(text, most=60):
    """Text the font can write: accents dropped, upper case, cut with ... when long."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().upper()
    t = " ".join("".join(c if c in FONT else " " for c in t).split())
    return t if len(t) <= most else t[:most - 3].rstrip() + "..."


def _text(t, s):
    key = (t, s)
    if key not in _s["texts"]:
        cols = []
        for ch in t:
            cols += [np.array([[c == "1" for c in row] for row in FONT[ch].split()]), np.zeros((7, 1), bool)]
        m = np.hstack(cols[:-1]) if cols else np.zeros((7, 1), bool)
        _s["texts"][key] = m.repeat(s, 0).repeat(s, 1)
    return _s["texts"][key]


def _sprite(rows, u, pal):
    h, w = len(rows), len(rows[0])
    rgb = np.zeros((h, w, 3), np.uint8)
    mask = np.zeros((h, w), bool)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != ".":
                rgb[y, x] = pal[c]
                mask[y, x] = True
    return rgb.repeat(u, 0).repeat(u, 1), mask.repeat(u, 0).repeat(u, 1)


def _setup(h, w, p):
    u = max(1, int(h * 0.62 / 20))
    shirt = np.array(SHIRTS[p["shirt"]])
    pal = {"E": (95, 95, 110), "H": (30, 30, 40), "R": (230, 40, 80), "S": SKINS[p["skin"]], "G": (15, 15, 20),
           "g": (170, 200, 255), "M": (150, 40, 50), "K": (25, 10, 10), "C": tuple(shirt),
           "c": tuple((shirt * 0.7).astype(int)), "P": (40, 50, 95), "B": (240, 240, 240)}
    up_head = [r[:] for r in HEAD_TALK]
    for i, r in enumerate(ARMS_UP):
        row = list(up_head[5 + i])
        row[0], row[11] = r[0], r[11]
        up_head[5 + i] = "".join(row)
    sp = {
        "walk": [_sprite(HEAD_SIDE + BODY_SIDE + legs, u, pal) for legs in LEGS_WALK],
        "front": _sprite(HEAD_FRONT + BODY_FRONT + LEGS_FRONT, u, pal),
        "talk": _sprite(HEAD_TALK + BODY_FRONT + LEGS_FRONT, u, pal),
        "up": _sprite(up_head + BODY_UP + LEGS_FRONT, u, pal),
    }
    old = _s
    _s.update({"key": (h, w, p["shirt"], p["skin"]), "u": u, "sp": sp, "texts": {},
               "x": old.get("x", w * 0.3) % max(1, w), "dir": old.get("dir", 1), "dist": 0.0, "last_t": None,
               "mode": "walk", "until": 0.0, "say": "", "next": 3.0, "hop": 0.0, "quiet": 0.0, "track": None,
               "said_track": "", "start": 0.0, "recent": []})


def _bars(img, a, p):
    h, w, _ = img.shape
    img[:] = (6, 10, 8)
    if p["bars"] == "off":
        return
    n = len(a.bands)
    bw = w / n
    seg = max(2, h // 26)
    ys = np.arange(h)[:, None]
    for i, v in enumerate(a.bands):
        top = int(h - 2 - v * h * 0.85)
        x0, x1 = int(i * bw + 1), int((i + 1) * bw - 1)
        if x1 <= x0 or top >= h - 2:
            continue
        if p["bars"] == "rainbow":
            c = np.array(255 * (0.5 + 0.5 * np.cos(6.283 * (i / n + np.array([0, 0.33, 0.67])))))
        else:
            c = np.array(BARS[p["bars"]])
        col = img[top:h - 1, x0:x1]
        lit = ((ys[top:h - 1] - top) % seg) != seg - 1  # LED segments
        col[np.broadcast_to(lit, col.shape[:2])] = (c * 0.45).astype(np.uint8)


def _blit(img, spr, x, y, flip=False):
    rgb, mask = spr
    if flip:
        rgb, mask = rgb[:, ::-1], mask[:, ::-1]
    h, w = img.shape[:2]
    sh, sw = mask.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + sw), min(h, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    m = mask[y0 - y:y1 - y, x0 - x:x1 - x]
    img[y0:y1, x0:x1][m] = rgb[y0 - y:y1 - y, x0 - x:x1 - x][m]


def _bubble(img, text, hx, top, t0, t):
    """A speech bubble over the head at hx (centre), its bottom at top; long text scrolls inside it."""
    h, w = img.shape[:2]
    s = max(1, _s["u"] - 1)
    m = _text(text, s)
    pad = 2 + s
    room = min(w - 12 - 2 * pad, max(int(w * 0.6), 40 * s))
    if m.shape[1] > room:  # too long: scrolls
        gap = np.zeros((m.shape[0], 30 * s), bool)
        loop = np.hstack([m, gap, m])
        off = int((t - t0 - 0.8) * 40 * s) % (m.shape[1] + gap.shape[1]) if t - t0 > 0.8 else 0
        m = loop[:, off:off + room]
    bw, bh = m.shape[1] + 2 * pad, m.shape[0] + 2 * pad
    tail = max(2, s * 2)
    if room < 8 or bw > w - 8 or bh + tail > h:
        return  # no room for a bubble
    y0 = max(0, top - bh - tail)
    x0 = int(min(max(4, hx - bw / 2), w - 4 - bw))
    y1, x1 = min(h, y0 + bh), min(w, x0 + bw)
    img[y0:y1, x0:x1] = (20, 20, 25)
    img[y0 + 1:y1 - 1, x0 + 1:x1 - 1] = (250, 250, 240)
    for c in ((y0, x0), (y0, x1 - 1), (y1 - 1, x0), (y1 - 1, x1 - 1)):
        img[c] = (6, 10, 8)
    area = img[y0 + pad:y0 + pad + m.shape[0], x0 + pad:x0 + pad + m.shape[1]]
    mm = m[:area.shape[0], :area.shape[1]]
    area[mm] = (25, 25, 35)
    tx = int(min(max(x0 + 3, hx), x1 - 4))
    for i in range(tail):  # the tail, down to the head
        y = y1 - 1 + i
        if 0 <= y < h:
            img[y, max(0, tx - (tail - i)):tx + 1] = (20, 20, 25) if i == tail - 1 else (250, 250, 240)
            img[y, max(0, tx - (tail - i))] = (20, 20, 25)
            img[y, min(w - 1, tx + 1)] = (20, 20, 25)


def _pick_line(a, p):
    track, station = _clean(a.track, 48), _clean(a.station, 30)
    r = random.random()
    if p["say_track"] and track and r < 0.25:
        return random.choice(TRACK_LINES).format(t=track)
    if station and r < 0.32:
        return random.choice(STATION_LINES).format(s=station)
    mine = [_clean(x) for x in str(p["my_lines"]).split("|") if _clean(x)]
    pool = [x for x in LINES + mine * 3 if x not in _s["recent"]] or LINES
    line = random.choice(pool)
    _s["recent"] = (_s["recent"] + [line])[-8:]
    return line


def _talk(text, t, secs=None):
    _s.update(mode="talk", say=text, start=t, until=t + (secs or 2.6 + len(text) * 0.07))


def draw(img, a, p):
    h, w, _ = img.shape
    if h < 16 or w < 48:  # the display while the window opens: nothing fits yet
        img[:] = (6, 10, 8)
        return
    if _s["key"] != (h, w, p["shirt"], p["skin"]):
        _setup(h, w, p)
    t = a.t
    dt = 0.0 if _s["last_t"] is None else min(0.2, max(0.0, t - _s["last_t"]))
    _s["last_t"] = t
    _bars(img, a, p)
    u, sp = _s["u"], _s["sp"]
    sw = sp["front"][1].shape[1]
    sh = sp["front"][1].shape[0]
    # quiet for a while: a nap; music back: wakes up
    _s["quiet"] = _s["quiet"] + dt if a.level < 0.015 else 0.0
    if _s["quiet"] > 6 and _s["mode"] != "sleep":
        _s.update(mode="sleep", say="Z Z Z...", start=t)
    elif _s["mode"] == "sleep" and _s["quiet"] == 0:
        _talk("I'M BACK!", t, 2.0)
    # a new track: announced
    if p["say_track"] and a.track and a.track != _s["track"]:
        _s["track"] = a.track
        _s["next"] = min(_s["next"], t + 1.5)
        _s["said_track"] = "pending"
    if _s["mode"] == "walk" and t >= _s["next"]:
        if _s["said_track"] == "pending" and a.track:
            _talk(f"NOW PLAYING: {_clean(a.track, 90)}", t)
            _s["said_track"] = a.track
        else:
            _talk(_pick_line(a, p), t)
    if _s["mode"] == "talk" and t >= _s["until"]:
        _s["mode"] = "walk"
        _s["next"] = t + p["talk_every"] * random.uniform(0.6, 1.4)
    if a.beat:
        _s["hop"] = t + 0.18
    ground = h - 1
    hop = u * 2 if t < _s["hop"] else 0
    if _s["mode"] == "walk":
        v = w * 0.05 * p["speed"] * (0.6 + a.level * 1.2)
        _s["x"] += _s["dir"] * v * dt
        _s["dist"] += v * dt
        if _s["x"] < 2:
            _s["x"], _s["dir"] = 2, 1
        elif _s["x"] > w - sw - 2:
            _s["x"], _s["dir"] = w - sw - 2, -1
        spr = sp["walk"][int(_s["dist"] / (u * 3)) % 4]
        x, y = int(_s["x"]), ground - sh - hop
        _blit(img, spr, x, y, flip=_s["dir"] < 0)
        return
    x = int(_s["x"])
    if _s["mode"] == "sleep":
        _blit(img, sp["front"], x, ground - sh)
        _bubble(img, _s["say"][:1 + int((t - _s["start"]) * 2) % len(_s["say"])], x + sw // 2, ground - sh, t, t)
        return
    text = _s["say"]
    clap = any(k in text for k in ("CLAP", "HANDS", "AIR", "WAVE", "UP!", "JUMP"))
    arms = (int(t * 5) % 2 == 0) if clap else t < _s["hop"]
    mouth = int(t * 7) % 2 == 0
    spr = sp["up"] if arms else (sp["talk"] if mouth else sp["front"])
    y = ground - sh - hop
    _blit(img, spr, x, y)
    _bubble(img, text, x + sw // 2, y, _s["start"], t)
