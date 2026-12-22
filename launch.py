"""How a radio-lxst program starts another one: python + the script from the sources, the same exe + a name compiled."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
COMPILED = "__compiled__" in globals() or bool(getattr(sys, "frozen", False))
VERSION = "1.1"  # the same as radio_lxst.__version__ (sync_publish checks it)
if COMPILED and sys.platform.startswith("linux") and not os.path.isfile(sys.executable or ""):
    sys.executable = os.path.realpath("/proc/self/exe")  # Nuitka: <dist>/python until multiprocessing is imported
if COMPILED and sys.platform.startswith("linux"):
    os.environ["XMODIFIERS"] = "@im=none"  # the bundled libX11 hangs on ibus XIM before Tk opens a window

# name -> script and the arguments it starts with
APPS = {
    "station": ("radio_gui.py",),
    "remote": ("radio_gui.py", "--remote"),
    "player": ("radio_client_gui.py",),
    "relay": ("radio_relay.py",),
    "lrctool": ("lrctool.py",),
    "server": ("radio_lxst.py",),
    "client": ("radio_client.py",),
    "stamp": ("client_lxmf.py", "--stamp"),
    "bpm-json": ("bpm.py", "--json"),
    "vis": ("vis_gl.py",),  # the visualizer window on the graphics card
    "rnsd": ("RNS.Utilities.rnsd",),  # Reticulum's own programs, inside the exe too
    "rnstatus": ("RNS.Utilities.rnstatus",),
}
APP = None  # compiled: the name this process was started with (set by radio_lxst_app)


def std_to_nul():
    """Windows, started from Explorer: no stdin/stdout/stderr, or invalid ones. Popen hands them to ffmpeg and
    fails, so each missing one becomes NUL (children inherit a valid handle)."""
    if os.name != "nt":
        return
    import ctypes
    import msvcrt
    k = ctypes.windll.kernel32
    k.GetStdHandle.restype = ctypes.c_void_p
    for std, mode in ((-10, os.O_RDONLY), (-11, os.O_WRONLY), (-12, os.O_WRONLY)):
        h = k.GetStdHandle(std)
        if h in (None, 0, 2 ** 64 - 1) or k.GetFileType(ctypes.c_void_p(h)) == 0:
            fd = os.open(os.devnull, mode)
            k.SetStdHandle(std, ctypes.c_void_p(msvcrt.get_osfhandle(fd)))


def std_replace():
    """Output to a file or pipe with a narrow codepage (cp1252): letters it lacks become ?, no crash."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def cmd(name, *args):
    """Command line that starts the program called name with args."""
    if COMPILED:
        return [sys.executable, name, *args]
    script, *first = APPS[name]
    if not script.endswith(".py"):
        return [sys.executable, "-m", script, *first, *args]
    return [sys.executable, os.path.join(HERE, script), *first, *args]


def again():
    """Command line that starts this same program again, with the same arguments (restart)."""
    if COMPILED:
        return [sys.executable] + ([APP] if APP else []) + sys.argv[1:]
    return [sys.executable] + sys.argv
