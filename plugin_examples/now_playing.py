"""Now playing: the track on air in a text file, for OBS or a web page."""
import os

NAME = "Now playing file"
KIND = "general"
ABOUT = "Writes the track on air in now_playing.txt in the plugins folder (OBS: Text source, Read from file)."
PARAMS = {"format": ["track", "station - track", "track (station)"]}
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "now_playing.txt")


def event(name, info, p):
    if name == "off_air":
        text = ""
    elif name in ("on_air", "track", "station"):
        track, station = info.get("track") or "", info.get("station") or ""
        text = {"station - track": f"{station} - {track}", "track (station)": f"{track} ({station})"}.get(p["format"], track)
    else:
        return
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, FILE)
