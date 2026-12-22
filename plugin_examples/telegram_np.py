"""Telegram: the track on air posted to a channel or group by your bot."""
import html
import json
import urllib.error
import urllib.parse
import urllib.request

NAME = "Telegram now playing"
KIND = "general"
WHERE = "station"
ABOUT = ("Posts each track on air to Telegram. Token: from @BotFather. Chat: the channel's @name or the chat's number "
         "id (the bot must be admin of the channel, or in the group). With titles hidden only the show is posted.")
PARAMS = {
    "token": "",
    "chat": "",
    "album": True,
    "silent": False,
    "every": (1, 20, 1, "tracks"),
}
API = "https://api.telegram.org/bot{token}/sendMessage"
_s = {"count": 0, "last": None}


def init(rate, p):
    _s.update(count=0, last=None)  # turned on again: the next event is sent


def message(info, p):
    """The text, Telegram HTML: station in bold, track in italics, the parts present only."""
    e = html.escape
    station = info.get("station") or "radio-lxst"
    show = (info.get("show") or "").strip()
    track = "" if info.get("hidden") else (info.get("track") or "").strip()
    if track == "-":
        track = ""
    lines = [f"📻 <b>{e(station)}</b> is now playing:"]
    if show:
        lines.append(f"🎙 {e(show)}")
    if track:
        lines.append(f"🎵 <i>{e(track)}</i>")
    meta = info.get("info") or {}
    if p["album"] and track:
        al, yr = (meta.get("al") or "").strip(), (meta.get("yr") or "").strip()
        alb = f"{al} ({yr})" if al and yr else al or yr
        if alb:
            lines.append(f"💿 {e(alb)}")
    return "\n".join(lines) if show or track else ""


def send(text, p):
    data = urllib.parse.urlencode({"chat_id": p["chat"].strip(), "text": text, "parse_mode": "HTML",
                                   "disable_notification": "true" if p["silent"] else "false",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(API.format(token=p["token"].strip()), data=data)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            answer = json.loads(r.read().decode())
    except urllib.error.HTTPError as err:
        try:
            answer = json.loads(err.read().decode())
        except Exception:
            answer = {"description": f"HTTP {err.code}"}
    except (urllib.error.URLError, OSError):
        return False  # no internet for a moment: tried again at the next event, the plugin stays on
    if not answer.get("ok"):
        raise RuntimeError("Telegram: " + str(answer.get("description") or "no answer")[:120])
    return True


def event(name, info, p):
    if name not in ("on_air", "track") or not p["token"].strip() or not p["chat"].strip():
        return
    text = message(info, p)
    if not text or text == _s["last"]:
        return
    _s["count"] += 1
    if (_s["count"] - 1) % int(p["every"]):
        return
    if send(text, p):
        _s["last"] = text  # only once Telegram took it
