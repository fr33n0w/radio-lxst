"""Play log: one row per track aired, in a CSV file of the plugins folder, for the music rights reports (SIAE, SCF, PRS...)."""
import csv
import os
import time

NAME = "Play log"
KIND = "general"
WHERE = "station"
ABOUT = ("Writes each track aired in playlog_YYYY-MM.csv (or one file a day) in the plugins folder: date, time, "
         "seconds aired, artist, title, composer from the tags. Check and complete it before sending it on.")
PARAMS = {
    "format": ["CSV ; (Excel)", "CSV ,", "TSV"],
    "file": ["One a month", "One a day"],
    "min_aired": (0.0, 120.0, 30.0, "s"),
    "jingles": False,
}
FOLDER = os.path.dirname(os.path.abspath(__file__))
COLUMNS = ["Date", "Start", "Aired", "Length", "Artist", "Title", "Composer", "Album", "Year", "Genre",
           "Show", "Source", "Listeners"]
_s = {"cur": None}


def _mmss(s):
    if s is None:
        return ""
    s = int(round(s))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _open_row(info):
    return {"t0": time.time(), "m0": time.monotonic(), "info": dict(info), "listeners": info.get("listeners") or 0}


def _close_row(row, info, p):
    aired = time.monotonic() - row["m0"]
    i = row["info"]
    if aired < p["min_aired"] or (i.get("jingle") and not p["jingles"]):
        return
    listeners = max(row["listeners"], (info or {}).get("listeners") or 0)
    title = i.get("title") or ("" if i.get("artist") else i.get("track") or "")
    t0 = time.localtime(row["t0"])
    values = [time.strftime("%Y-%m-%d", t0), time.strftime("%H:%M:%S", t0), _mmss(aired), _mmss(i.get("duration")),
              i.get("artist") or "", title, i.get("composer") or "", i.get("al") or "", i.get("yr") or "",
              i.get("gn") or "", i.get("show") or "", ("jingle" if i.get("jingle") else i.get("source") or ""), listeners]
    stamp = time.strftime("%Y-%m-%d" if p["file"] == "One a day" else "%Y-%m", t0)
    tsv = p["format"] == "TSV"
    path = os.path.join(FOLDER, f"playlog_{stamp}.{'tsv' if tsv else 'csv'}")
    new = not os.path.exists(path)
    delim = "\t" if tsv else "," if p["format"] == "CSV ," else ";"
    with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:  # BOM: Excel reads the accents
        w = csv.writer(f, delimiter=delim)
        if new:
            w.writerow(COLUMNS)
        w.writerow(values)


def event(name, info, p):
    if name not in ("on_air", "off_air", "track"):
        return
    cur, _s["cur"] = _s["cur"], None
    if cur:
        _close_row(cur, info, p)
    if name == "track" and info.get("on_air"):
        _s["cur"] = _open_row(info)
