"""Station ID: every N minutes the radio name is said over the music (text to speech), or a jingle file is played
over it; the music goes down under it."""
import os
import random
import shutil
import subprocess
import sys
import threading
import time

import numpy as np

NAME = "Station ID"
KIND = "dsp"
WHERE = "station"
ABOUT = ("Says the radio name over the music every N minutes (text to speech: Windows voices, also from Settings > Speech, espeak-ng on Linux, "
         "say on macOS), or plays a file of the jingle folder over it. My phrases: split by | and said in turn, "
         "{station} = the radio name.")
AUDIO = (".mp3", ".ogg", ".opus", ".wav", ".flac", ".m4a", ".aac", ".wma", ".aiff")
CLIP_MAX_S = 30
DUCK_IN_S, DUCK_OUT_S = 0.35, 0.8
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


ONECORE = ", OneCore)"  # voices of Windows Settings > Speech, seen by WinRT only
WINRT = ("Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
         "[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime] | Out-Null; ")
ONECORE_SAY = (WINRT +
    "[Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null; "
    "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and "
    "$_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
    "function Wait-Op($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }; "
    "$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer; "
    "$s.Voice = ([Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ? { $_.DisplayName -eq $env:RLX_TTS_VOICE })[0]; "
    "$s.Options.SpeakingRate = [double]$env:RLX_TTS_RATE; "
    "$st = Wait-Op ($s.SynthesizeTextToStreamAsync($env:RLX_TTS_TEXT)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]); "
    "$r = New-Object Windows.Storage.Streams.DataReader($st.GetInputStreamAt(0)); $n = [uint32]$st.Size; "
    "Wait-Op ($r.LoadAsync($n)) ([uint32]) | Out-Null; $b = New-Object byte[] $n; $r.ReadBytes($b); "
    "[IO.File]::WriteAllBytes($env:RLX_TTS_OUT, $b)")


def _voices():
    """Voices to pick: Windows (System.Speech, then OneCore), espeak-ng languages on Linux, say voices on macOS."""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                  "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis."
                                  "SpeechSynthesizer).GetInstalledVoices() | % { $_.VoiceInfo.Name + ' (' + $_.VoiceInfo.Culture.Name + ')' }; "
                                  "try { " + WINRT + "[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | "
                                  "% { $_.DisplayName + ' (' + $_.Language + '" + ONECORE + "' } } catch {}"],
                                 capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
            return [v.strip() for v in out.splitlines() if v.strip()][:30]
        if sys.platform == "darwin":
            out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=8).stdout
            voices = []
            for line in out.splitlines():  # 'Alice               it_IT    # Ciao ...'
                parts = line.split("#")[0].split()
                if len(parts) >= 2:
                    voices.append(f"{' '.join(parts[:-1])} ({parts[-1]})")
            return voices[:60]
    except Exception:
        return []
    return ["en (English)", "it (Italiano)", "de (Deutsch)", "fr (Francais)", "es (Espanol)", "pt (Portugues)",
            "nl (Nederlands)"]


def _voice_name(v):
    """'Microsoft Elsa Desktop (it-IT)' -> 'Microsoft Elsa Desktop', 'it (Italiano)' -> 'it'."""
    return v.rsplit(" (", 1)[0] if v.endswith(")") else v


PHRASES = {
    "English": ["You are listening to {station}", "This is {station}", "Stay tuned to {station}",
                "Only on {station}", "{station}"],
    "Italiano": ["Stai ascoltando {station}", "Siete in ascolto di {station}", "Restate sintonizzati su {station}",
                 "Solo su {station}", "Qui {station}"],
}


PARAMS = {
    "source": ["Voice (radio name)", "Jingle files"],
    "every": (1.0, 120.0, 15.0, "min"),
    "phrase": ["Fixed + my phrases (English)", "Fixed + my phrases (Italiano)", "My phrases in turn",
               "All in turn (English)", "All in turn (Italiano)"] + PHRASES["English"] + PHRASES["Italiano"],
    "my_phrases": ("You are tuned to {station} | {station}, 24 hour ambient music | "
                   "24 hour ambient music, only on {station} | {station}, broadcasting over Reticulum | "
                   "Thanks for listening to {station}"),
    "voice": ["Default"] + _voices(),
    "speed": (-50.0, 50.0, -5.0, "%"),
    "volume": (-20.0, 6.0, -3.0, "dB"),
    "duck": (0.0, 30.0, 4.5, "dB"),
    "reverb": (0.0, 100.0, 25.0, "%"),
    "room": (0.3, 5.0, 1.25, "s"),
    "echo": (0.0, 100.0, 20.0, "%"),
    "echo_delay": (50.0, 1000.0, 300.0, "ms"),
    "echo_repeats": (10.0, 80.0, 40.0, "%"),
}
_s = {"rate": None, "turn": 0}
_lock = threading.Lock()


def _phrase(p, station):
    """The phrase to say now; the ones in turn go on by one at every call."""
    text = p["phrase"]
    mine = p.get("my_phrases", "").strip() or PARAMS["my_phrases"]  # empty: the examples
    mine = [l.strip() for l in mine.split("|") if l.strip()] or ["{station}"]
    lines = None
    if text.startswith("My phrases"):
        lines = mine
    elif text.startswith("All in turn"):
        lines = PHRASES[text[text.index("(") + 1:-1]]
    elif text.startswith("Fixed + my"):  # one fixed, one of mine, and so on
        fixed = PHRASES[text[text.index("(") + 1:-1]]
        lines = [x for i in range(max(len(fixed), len(mine)))
                 for x in (fixed[i % len(fixed)], mine[i % len(mine)])]
    if lines:
        text = lines[_s["turn"] % len(lines)]
        _s["turn"] += 1
    return text.replace("{station}", station)


def _tts(text, p, out):
    """Text to a sound file with the voices of the system; False if there are none."""
    env = dict(os.environ, RLX_TTS_TEXT=text, RLX_TTS_VOICE=_voice_name(p["voice"]), RLX_TTS_OUT=out)
    if sys.platform == "win32":
        if p["voice"].endswith(ONECORE):
            env["RLX_TTS_RATE"] = str(1 + p["speed"] / 100)  # 0.5..1.5
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ONECORE_SAY], env=env,
                               capture_output=True, timeout=30, creationflags=NO_WINDOW)
            return r.returncode == 0 and os.path.getsize(out) > 1000
        rate = int(round(p["speed"] / 5))  # -10..10
        cmd = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
               "if ($env:RLX_TTS_VOICE -ne 'Default') { $s.SelectVoice($env:RLX_TTS_VOICE) }; "
               f"$s.Rate = {rate}; $s.SetOutputToWaveFile($env:RLX_TTS_OUT); $s.Speak($env:RLX_TTS_TEXT); $s.Dispose()")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], env=env,
                           capture_output=True, timeout=30, creationflags=NO_WINDOW)
        return r.returncode == 0
    if sys.platform == "darwin":
        cmd = ["say", "-r", str(int(175 * (1 + p["speed"] / 100))), "-o", out, "--data-format=LEI16@22050"]
        if p["voice"] != "Default":
            cmd += ["-v", _voice_name(p["voice"])]
        return subprocess.run(cmd + ["--", text], capture_output=True, timeout=30).returncode == 0
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        return False
    cmd = [exe, "-s", str(int(165 * (1 + p["speed"] / 100))), "-w", out, "--stdin"]
    if p["voice"] != "Default":
        cmd[1:1] = ["-v", _voice_name(p["voice"])]
    return subprocess.run(cmd, input=(text + "\n").encode("utf-8"), capture_output=True, timeout=30).returncode == 0


def _decode(path, rate):
    """Any audio file to float32 (n, 2) at rate, peak at -1 dB, at most CLIP_MAX_S long."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", path, "-t", str(CLIP_MAX_S),
                        "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                       capture_output=True, timeout=60, creationflags=NO_WINDOW)
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    peak = float(np.abs(x).max()) if len(x) else 0.0
    if peak < 1e-4:
        return None
    return (x * (0.89 / peak)).astype(np.float32)


def _reverb(x, rate, mix, room):
    """A hall on the clip, once, off the audio thread: decaying noise (-60 dB at room seconds, highs sooner),
    convolved by FFT; the tail is added to the clip."""
    n = int(rate * room)
    t = np.arange(n) / rate
    rng = np.random.default_rng(5)
    noise = rng.standard_normal((n, 2))
    f = np.fft.rfftfreq(n, 1 / rate)[:, None]
    soft = np.fft.irfft(np.fft.rfft(noise, axis=0) / (1 + (f / 5000) ** 2), n, axis=0)  # darker hall
    ir = soft * 10 ** (-3 * t / room)[:, None]
    ir[: int(rate * 0.005)] *= np.linspace(0, 1, int(rate * 0.005))[:, None]
    ir = np.concatenate([np.zeros((int(rate * 0.02), 2)), ir])  # 20 ms pre-delay
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    m = len(x) + len(ir) - 1
    size = 1 << (m - 1).bit_length()
    wet = np.fft.irfft(np.fft.rfft(x, size, axis=0) * np.fft.rfft(ir, size, axis=0), size, axis=0)[:m]
    dry = np.zeros((m, 2))
    dry[: len(x)] = x
    y = dry + wet * mix * 1.5
    return (y * (0.89 / max(1e-4, np.abs(y).max()))).astype(np.float32)


def _echo(x, rate, mix, delay_ms, repeats):
    """Repeats of the clip every delay, each one repeats times the last, left and right in turn."""
    d = int(rate * delay_ms / 1000)
    k = 1
    while repeats ** (k - 1) * mix > 0.01 and k < 30:
        k += 1
    y = np.zeros((len(x) + d * k, 2), np.float32)
    y[: len(x)] += x
    for i in range(1, k + 1):
        g = mix * repeats ** (i - 1)
        side = np.array([1.0, 0.5] if i % 2 else [0.5, 1.0], np.float32)
        y[i * d: i * d + len(x)] += x * g * side
    return (y * (0.89 / max(1e-4, np.abs(y).max()))).astype(np.float32)


def _make_clip(p, rate):
    clip = _make_dry(p, rate)
    if clip is not None and p["echo"] > 0:
        clip = _echo(clip, rate, p["echo"] / 100, p["echo_delay"], p["echo_repeats"] / 100)
    if clip is not None and p["reverb"] > 0:
        clip = _reverb(clip, rate, p["reverb"] / 100, p["room"])
    return clip


def _make_dry(p, rate):
    now = radio_now() if callable(globals().get("radio_now")) else {}
    if p["source"] == "Jingle files":
        folder = now.get("jingle_folder") or ""
        try:
            files = [os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(AUDIO)]
        except OSError:
            files = []
        if files:
            return _decode(random.choice(files), rate)
    station = (now.get("station") or "").strip()
    if not station:
        return None
    tmp = os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp"
    out = os.path.join(tmp, f"rlx_id_{os.getpid()}.wav")
    try:
        return _decode(out, rate) if _tts(_phrase(p, station), p, out) else None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def _worker(state):
    """Keeps the next clip ready and the radio state fresh, off the audio thread; ends once nobody calls process."""
    while time.monotonic() - state["seen"] < 10:
        if callable(globals().get("radio_now")):
            state["now"] = radio_now()
        if state["clip"] is None and time.monotonic() >= state["retry"]:
            try:
                state["clip"] = _make_clip(dict(state["p"]), state["rate"])
            except Exception:
                state["clip"] = None
            if state["clip"] is None:
                state["retry"] = time.monotonic() + 30
        time.sleep(1)
    with _lock:
        state["thread"] = None


def init(rate, p):
    with _lock:
        if _s.get("rate") != rate:
            _s.update(rate=rate, t=0.0, phase="wait", g=0.0, pos=0, now={}, thread=None)
        _s.update(p=dict(p), clip=None, retry=0.0, seen=time.monotonic())  # new settings: a new clip


def process(block, rate, p):
    if _s.get("rate") != rate:
        init(rate, p)
    _s["seen"] = time.monotonic()
    _s["p"] = p
    with _lock:
        if _s["thread"] is None:
            _s["thread"] = threading.Thread(target=_worker, args=(_s,), daemon=True, name="station-id")
            _s["thread"].start()
    n = len(block)
    dt = n / rate
    if _s["phase"] == "wait":
        _s["t"] += dt
        loud = float(np.sqrt(np.mean(np.square(block)))) > 0.01  # not in a silence or a fade between tracks
        if _s["t"] >= p["every"] * 60 and _s["clip"] is not None and loud and not _s["now"].get("jingle"):
            _s["phase"], _s["delay"] = "in", DUCK_IN_S
    elif _s["phase"] == "in":
        _s["delay"] -= dt
        if _s["delay"] <= 0:
            _s["phase"], _s["pos"], _s["play"] = "talk", 0, _s["clip"]
            _s["clip"] = None  # the worker makes the next one now
            if _s["play"] is None:  # settings changed meanwhile: the music back up, a new try later
                _s["phase"] = "out"

    target = 1.0 if _s["phase"] in ("in", "talk") else 0.0
    g0 = _s["g"]
    step = dt / (DUCK_IN_S if target > g0 else DUCK_OUT_S)
    g1 = min(target, g0 + step) if target > g0 else max(target, g0 - step)
    _s["g"] = g1
    out = block
    if g0 or g1:
        env = np.linspace(g0, g1, n, endpoint=False, dtype=np.float32)[:, None]
        out = block * (10 ** (-p["duck"] * env / 20))
    if _s["phase"] == "talk":
        clip = _s["play"]
        part = clip[_s["pos"]: _s["pos"] + n]
        _s["pos"] += n
        out = out.copy() if out is block else out
        out[: len(part)] += part * np.float32(10 ** (p["volume"] / 20))
        if _s["pos"] >= len(clip):
            _s["phase"], _s["t"], _s["play"] = "out", 0.0, None
    elif _s["phase"] == "out" and g1 == 0:
        _s["phase"] = "wait"
    return out
