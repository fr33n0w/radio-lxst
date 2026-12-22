"""Track notification: a desktop notification when the track changes (Windows, Linux, macOS)."""
import os
import struct
import subprocess
import sys
import tempfile
import threading
import zlib

NAME = "Track notification"
KIND = "general"
WHERE = "player"
ABOUT = ("A desktop notification with the track and the station each time the track changes, with the cover "
         "on Linux. Linux needs notify-send (libnotify).")
PARAMS = {"station": True, "seconds": (3.0, 15.0, 6.0, "s"), "sound": False}
_s = {"win": None, "last": None}


def _app_dir():
    m = sys.modules.get("plugins")
    return os.path.dirname(os.path.abspath(m.__file__)) if m else ""


def event(name, info, p):
    if name not in ("track", "station"):
        return
    track = str(info.get("track") or "").strip()
    station = str(info.get("station") or "").strip()
    if not track or (track, station) == _s["last"]:
        return
    _s["last"] = (track, station)
    body = station if p["station"] else ""
    if sys.platform == "win32":
        _windows(track, body, p)
    elif sys.platform == "darwin":
        q = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
        subprocess.run(["osascript", "-e", f'display notification "{q(body)}" with title "{q(track)}"'],
                       timeout=10, capture_output=True)
    else:
        icon = _png(info.get("cover")) or os.path.join(_app_dir(), "icons", "client-64.png")
        cmd = ["notify-send", "-a", "radio-lxst", "-i", icon, "-t", str(int(p["seconds"] * 1000)), track]
        try:
            subprocess.run(cmd + ([body] if body else []), timeout=10, capture_output=True)
        except FileNotFoundError:
            raise RuntimeError("notify-send not found: install libnotify-bin (Debian, Ubuntu, Mint)")


def _png(img):
    """The cover as a PNG in the temp folder (path), or None."""
    try:
        import numpy as np
        a = np.asarray(img, np.uint8)
        if a.ndim != 3 or a.shape[2] != 3:
            return None
        h, w = a.shape[:2]
        raw = b"".join(b"\0" + a[y].tobytes() for y in range(h))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
        path = os.path.join(tempfile.gettempdir(), "radio-lxst-cover.png")
        with open(path, "wb") as f:
            f.write(data)
        return path
    except Exception:
        return None


# ---------- Windows: a tray icon of our own shows the notification, then goes away ----------

def _windows(title, body, p):
    import ctypes
    from ctypes import wintypes as wt

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                    ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                    ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                    ("uTimeout", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON)]

    u, sh = ctypes.windll.user32, ctypes.windll.shell32
    sh.Shell_NotifyIconW.argtypes = (wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
    u.LoadImageW.restype = wt.HANDLE
    u.LoadImageW.argtypes = (wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT)
    if _s["win"] is None:
        _s["win"] = _window()
    hwnd = _s["win"]
    if not hwnd:
        raise RuntimeError("no window for the notification")
    ico = os.path.join(_app_dir(), "icons", "client.ico")
    icon = u.LoadImageW(None, ico, 1, 0, 0, 0x10 | 0x40) if os.path.exists(ico) else None  # LOADFROMFILE, DEFAULTSIZE
    d = NOTIFYICONDATAW()
    d.cbSize = ctypes.sizeof(d)
    d.hWnd, d.uID = hwnd, 1
    d.uFlags = 0x02 | 0x04 | 0x10  # NIF_ICON, NIF_TIP, NIF_INFO
    d.hIcon = icon
    d.szTip = "radio-lxst"
    d.szInfoTitle = title[:63]
    d.szInfo = (body or " ")[:255]
    d.dwInfoFlags = (0x24 if icon else 0x01) | (0 if p["sound"] else 0x10)  # NIIF_USER+LARGE_ICON or INFO, NOSOUND
    d.hBalloonIcon = icon
    if _s.get("timer"):
        _s["timer"].cancel()
    sh.Shell_NotifyIconW(2, ctypes.byref(d))  # NIM_DELETE: the last one, if still there
    if not sh.Shell_NotifyIconW(0, ctypes.byref(d)):  # NIM_ADD
        raise RuntimeError("Windows refused the notification")
    _s["timer"] = threading.Timer(p["seconds"], lambda: sh.Shell_NotifyIconW(2, ctypes.byref(d)))  # icon away after
    _s["timer"].daemon = True
    _s["timer"].start()


def _window():
    """A hidden window, with its own message loop in a thread, that owns the tray icon."""
    import ctypes
    from ctypes import wintypes as wt
    u = ctypes.windll.user32
    u.CreateWindowExW.restype = wt.HWND
    u.CreateWindowExW.argtypes = (wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
    got = {}
    ready = threading.Event()

    def loop():
        got["hwnd"] = u.CreateWindowExW(0, "STATIC", "radio-lxst notification", 0, 0, 0, 0, 0,
                                        None, None, None, None)
        ready.set()
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    threading.Thread(target=loop, daemon=True, name="notify-window").start()
    ready.wait(5)
    return got.get("hwnd")
