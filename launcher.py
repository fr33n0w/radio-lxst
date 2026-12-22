"""radio-lxst launcher: the setup (ffmpeg, Reticulum) the first time, then a button for each program.
Each program runs in its own process: station, player, relay... can be open together."""
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading

import launch

HERE = launch.HERE
SETTINGS = os.path.join(HERE, "launcher_settings.json")
NO_CONSOLE = 0x08000000 if sys.platform == "win32" else 0
PROGRAMS = (  # name, icon, title, what it does
    ("station", "station", "Station", "Broadcast music, a stream or a mic"),
    ("player", "client", "Player", "Listen to the stations"),
    ("remote", "remote", "Remote", "Control your station from another PC"),
    ("relay", "relay", "Relay", "Rebroadcast another station"),
    ("lrctool", "lrctool", "Lyrics tool", "Download and sync lyrics"),
)
BACKBONE = ("RMAP World", "rmap.world", 4242)  # the backbone node offered by default


# ---------- checks (no Tk here: they run in a thread) ----------
def refresh_path():
    """Windows: PATH as the registry has it now (winget adds to it, a running program does not see it)."""
    if sys.platform != "win32":
        return
    import winreg
    parts = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")]
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                parts += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(os.pathsep)
        except OSError:
            pass
    old = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in old + parts if p))


def ffmpeg_state():
    """(found, text) about ffmpeg and ffprobe."""
    refresh_path()
    exe, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not exe or not probe:
        return False, "ffmpeg not found" if not exe else "ffprobe not found (it comes with ffmpeg)"
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=15,
                             creationflags=NO_CONSOLE).stdout.splitlines()
        ver = re.search(r"ffmpeg version (\S+)", out[0]).group(1) if out else "?"
    except Exception:
        ver = "?"
    return True, f"ffmpeg {ver.split('-')[0][:20]}"


def rns_dir():
    """The config folder Reticulum uses (the same order as RNS)."""
    for d in ("/etc/reticulum", os.path.expanduser("~/.config/reticulum")):
        if os.path.isfile(os.path.join(d, "config")):
            return d
    return os.path.expanduser("~/.reticulum")


def _on(v):
    return str(v).strip().lower() in ("yes", "true", "1", "on")


def rns_state():
    """Config path, interfaces [(name, type, on, host)] and whether a shared instance (rnsd) is running."""
    d = rns_dir()
    st = {"dir": d, "path": os.path.join(d, "config"), "exists": False, "ifaces": [], "instance": "default",
          "port": 37428, "error": None}
    if os.path.isfile(st["path"]):
        st["exists"] = True
        try:
            from RNS.vendor.configobj import ConfigObj
            c = ConfigObj(st["path"])
            r = c.get("reticulum") or {}
            st["instance"] = r.get("instance_name", "default")
            st["port"] = int(r.get("shared_instance_port", 37428))
            for name, sec in (c.get("interfaces") or {}).items():
                on = _on(sec.get("enabled", sec.get("interface_enabled", "no")))
                st["ifaces"].append((name, sec.get("type", "?"), on, sec.get("target_host") or sec.get("remote") or ""))
        except Exception as e:
            st["error"] = str(e)[:120]
    st["running"] = shared_running(st)
    return st


def shared_running(st):
    """A Reticulum shared instance answers here (rnsd, or a program that runs Reticulum for the others)."""
    if sys.platform.startswith("linux"):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.settimeout(1)
            s.connect("\0rns/" + st["instance"])
            return True
        except OSError:
            pass
        finally:
            s.close()
    try:
        with socket.create_connection(("127.0.0.1", st["port"]), timeout=1):
            return True
    except OSError:
        return False


TCP_TYPE = "BackboneInterface" if sys.platform.startswith("linux") else "TCPClientInterface"  # Backbone: Linux only


def iface_block(kind, name, host="", port=4242):
    if kind == "auto":
        return [f"  [[{name}]]", "    type = AutoInterface", "    enabled = yes", ""]
    return [f"  [[{name}]]", f"    type = {TCP_TYPE}", "    enabled = yes", f"    target_host = {host}",
            f"    target_port = {int(port)}", ""]


NEW_CONFIG = ["[reticulum]", "  enable_transport = No", "  share_instance = Yes", "  panic_on_interface_error = No",
              "", "[logging]", "  loglevel = 4", "", "[interfaces]", ""]


def add_iface(st, block):
    """Put an interface in the config, under [interfaces]; a missing config is made. A copy of the old one is kept."""
    path = st["path"]
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lines = list(NEW_CONFIG)
    else:
        shutil.copy2(path, path + ".bak")
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(r"^\s*\[interfaces\]\s*(#.*)?$", l)), None)
    if start is None:
        lines += ["", "[interfaces]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[[^\[].*\]\s*(#.*)?$", lines[i])),
               len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = [""] + block
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines).rstrip("\n") + "\n")


def open_file(path):
    if sys.platform == "win32":
        subprocess.Popen(["notepad", path])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-t", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_program(name):
    argv = launch.cmd(name)
    if not launch.COMPILED and sys.platform == "win32" and argv[0].lower().endswith("python.exe"):
        w = argv[0][:-10] + "pythonw.exe"  # no console window under a GUI program
        if os.path.isfile(w):
            argv[0] = w
    return subprocess.Popen(argv, cwd=HERE, stdin=subprocess.DEVNULL)


def terminal_name():
    if not launch.COMPILED:
        return "python radio_lxst_app.py"
    return "radio-lxst.exe" if os.name == "nt" else "./radio-lxst"  # the name the user types, not the full path


# ---------- the window ----------
def main(args=()):
    import tkinter as tk
    from tkinter import ttk
    import ui_common as U

    try:
        me = json.load(open(SETTINGS, encoding="utf-8"))
    except (OSError, ValueError):
        me = {}

    def keep():
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(me, f, indent=1)
        except OSError:
            pass

    look = {}
    for f in ("client_settings.json", "settings.json"):  # the look of the player, else of the station
        try:
            look = json.load(open(os.path.join(HERE, f), encoding="utf-8"))
            break
        except (OSError, ValueError):
            pass
    U.app_id("launcher")
    root = tk.Tk()
    root.title(f"RADIO-LXST LAUNCHER v{launch.VERSION}")
    U.UI_SIZE = U.ui_size_from(look.get("ui_size"))
    U.apply_theme(look.get("theme", U.THEME))
    root.configure(bg=U.BG)
    U.apply_style(root)
    U.set_icon(root, "launcher")
    root.resizable(True, True)

    ui_q = queue.Queue()  # work done in threads, run here in the Tk thread

    def drain():
        root.after(100, drain)
        while True:
            try:
                fn = ui_q.get_nowait()
            except queue.Empty:
                return
            try:
                fn()
            except tk.TclError:
                pass

    def in_thread(work, then):
        threading.Thread(target=lambda: (lambda r: ui_q.put(lambda: then(r)))(work()), daemon=True).start()

    head = tk.Frame(root, bg=U.BG)
    head.pack(fill="x", padx=14, pady=(12, 4))
    tk.Label(head, text="RADIO-LXST", bg=U.BG, fg=U.LCD, font=U.TITLE_FONT).pack(side="left")
    tk.Label(head, text=f"  v{launch.VERSION}  radio over Reticulum", bg=U.BG, fg=U.DIM,
             font=U.UI_FONT).pack(side="left")
    page_btn = ttk.Button(head)
    page_btn.pack(side="right")
    body = tk.Frame(root, bg=U.BG)
    body.pack(fill="both", expand=True, padx=14, pady=(4, 12))

    def label(parent, text, fg=None, **kw):
        return tk.Label(parent, text=text, bg=U.BG, fg=fg or U.TEXT, font=U.UI_FONT, justify="left", anchor="w", **kw)

    def wrap(lbl):
        lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(200, e.width - 4)))
        return lbl

    # setup page
    setup = tk.Frame(body, bg=U.BG)

    def section(title):
        f = tk.LabelFrame(setup, text=f" {title} ", bg=U.BG, fg=U.LCD, font=U.UI_FONT, bd=1, relief="groove",
                          labelanchor="nw")
        f.pack(fill="x", pady=6)
        row = tk.Frame(f, bg=U.BG)
        row.pack(fill="x", padx=8, pady=(6, 2))
        dot = tk.Label(row, text="●", bg=U.BG, fg=U.DIM, font=U.UI_FONT)
        dot.pack(side="left")
        txt = wrap(label(row, "checking..."))
        txt.pack(side="left", fill="x", expand=True, padx=(6, 0))
        btns = tk.Frame(f, bg=U.BG)
        btns.pack(fill="x", padx=8, pady=(2, 8))
        return dot, txt, btns

    ff_dot, ff_txt, ff_btns = section("1. ffmpeg (for the station)")
    rn_dot, rn_txt, rn_btns = section("2. Reticulum")
    ff_state = {"busy": False}

    def show_ffmpeg(r):
        ok, text = r
        ff_dot.configure(fg=U.LCD if ok else U.AMBER)
        ff_txt.configure(text=f"{text} found" if ok else f"{text}. Without it the station can't play music files.")
        for w in ff_btns.winfo_children():
            w.destroy()
        if ok:
            return
        if sys.platform == "win32":
            b = ttk.Button(ff_btns, text="Install ffmpeg", command=install_ffmpeg)
            b.pack(side="left")
            if ff_state["busy"]:
                b.state(["disabled"])
        else:
            cmd = "brew install ffmpeg" if sys.platform == "darwin" else "sudo apt install --no-install-recommends ffmpeg"
            label(ff_btns, f"In a terminal:  {cmd}", U.CYAN).pack(side="left")
            ttk.Button(ff_btns, text="Copy", command=lambda: U.copy_text(root, cmd)).pack(side="left", padx=8)
        ttk.Button(ff_btns, text="Check again", command=check_ffmpeg).pack(side="left", padx=8)

    def check_ffmpeg():
        ff_txt.configure(text="checking...")
        in_thread(ffmpeg_state, show_ffmpeg)

    def install_ffmpeg():
        if not shutil.which("winget"):
            ff_txt.configure(text='winget not found. Get "App Installer" from the Microsoft Store, or put ffmpeg.exe '
                                  "and ffprobe.exe in this folder.")
            return
        ff_state["busy"] = True
        ff_txt.configure(text="Installing ffmpeg. Click Yes if Windows asks.")
        for w in ff_btns.winfo_children():
            w.state(["disabled"]) if isinstance(w, ttk.Button) else None

        def work():
            try:
                p = subprocess.run(["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements",
                                    "--accept-package-agreements", "--disable-interactivity"], capture_output=True,
                                   text=True, errors="replace", timeout=1800, creationflags=NO_CONSOLE)
                tail = [l.strip() for l in (p.stdout + p.stderr).splitlines() if l.strip() and "\r" not in l][-1:]
            except Exception as e:
                tail = [str(e)]
            r = ffmpeg_state()
            return r if r[0] else (False, "Install failed" + (f" (winget: {tail[0][:120]})" if tail else "")
                                         + ". Restart the PC and check again")

        def done(r):
            ff_state["busy"] = False
            show_ffmpeg(r)
        in_thread(work, done)

    rn_state = {}

    def show_rns(st):
        rn_state.clear()
        rn_state.update(st)
        on = [i for i in st["ifaces"] if i[2]]
        lines = []
        if st["running"]:
            lines.append("rnsd running")
        else:
            lines.append("rnsd not running. The first program you open will start Reticulum.")
        if not st["exists"]:
            lines.append("No config yet. Add an interface.")
        elif st["error"]:
            lines.append(f"Config has an error: {st['error']} Open it to fix.")
        else:
            lines.append(f"Config: {st['path']}")
            lines.append("Active interfaces: " + (", ".join(f"{n} ({t[:-9] if t.endswith('Interface') else t}"
                                                       f"{' ' + h if h else ''})" for n, t, _, h in on) or "none"))
        ok = bool(on) or (st["running"] and not st["exists"])
        rn_dot.configure(fg=U.LCD if ok else U.AMBER)
        if not on and st["exists"]:
            lines.append("No active interface. Add one to reach the network.")
        rn_txt.configure(text="\n".join(lines))

    def check_rns():
        rn_txt.configure(text="checking...")
        in_thread(rns_state, show_rns)

    def added(what):
        note = " Restart rnsd and the programs." if rn_state.get("running") else " Restart the programs."
        check_rns()
        root.after(400, lambda: rn_txt.configure(text=rn_txt.cget("text") + f"\n{what} added.{note}"))

    def add_backbone():
        win = tk.Toplevel(root, bg=U.BG)
        win.title("Backbone")
        win.transient(root)
        win.resizable(False, False)
        wrap(label(win, f"Connect to a Reticulum node on the internet ({TCP_TYPE}). rmap.world is public.",
                   U.DIM)).grid(row=0, column=0, columnspan=2, sticky="we", padx=12, pady=(12, 6))
        vals = []
        for r, (k, v) in enumerate((("Name", BACKBONE[0]), ("Address", BACKBONE[1]), ("Port", str(BACKBONE[2]))), 1):
            label(win, k).grid(row=r, column=0, sticky="w", padx=12, pady=3)
            e = ttk.Entry(win, width=32)
            e.insert(0, v)
            e.grid(row=r, column=1, sticky="we", padx=(0, 12), pady=3)
            vals.append(e)
        err = label(win, "", U.RED)
        err.grid(row=4, column=0, columnspan=2, sticky="w", padx=12)

        def ok():
            name = re.sub(r"[\[\]=#\r\n]", " ", vals[0].get()).strip()[:40] or "Backbone"
            host = vals[1].get().strip()
            try:
                port = int(vals[2].get().strip())
            except ValueError:
                port = 0
            if not 0 < port < 65536:
                return err.configure(text="Port must be 1-65535")
            if not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host):
                return err.configure(text="Address not valid")
            if any(h == host for _, _, _, h in rn_state.get("ifaces", [])):
                return err.configure(text=f"{host} is already in the config")
            if any(n == name for n, *_ in rn_state.get("ifaces", [])):
                return err.configure(text=f"Name {name} is already used")
            try:
                add_iface(rn_state, iface_block("tcp", name, host, port))
            except OSError as e:
                return err.configure(text=f"not saved: {e}")
            win.destroy()
            added(f"{name} ({host} {port})")
        bar = tk.Frame(win, bg=U.BG)
        bar.grid(row=5, column=0, columnspan=2, sticky="e", padx=12, pady=12)
        ttk.Button(bar, text="Add", command=ok).pack(side="left")
        ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="left", padx=(8, 0))

    def add_local():
        if any(t == "AutoInterface" for _, t, _, _ in rn_state.get("ifaces", [])):
            rn_txt.configure(text=rn_txt.cget("text") + "\nLocal network is already in the config.")
            return
        try:
            add_iface(rn_state, iface_block("auto", "Local network"))
        except OSError as e:
            rn_txt.configure(text=rn_txt.cget("text") + f"\nnot saved: {e}")
            return
        added("Local network")

    def open_config():
        if not os.path.isfile(rn_state.get("path", "")):
            try:
                add_iface(rn_state, [])
            except OSError as e:
                rn_txt.configure(text=rn_txt.cget("text") + f"\nnot made: {e}")
                return
        open_file(rn_state["path"])

    for text, fn in (("Add backbone", add_backbone), ("Add local network", add_local),
                     ("Open config", open_config), ("Check again", check_rns)):
        ttk.Button(rn_btns, text=text, command=fn).pack(side="left", padx=(0, 8))

    nav = tk.Frame(setup, bg=U.BG)
    nav.pack(fill="x", pady=(8, 0))
    ttk.Button(nav, text="Programs  >", command=lambda: show("apps")).pack(side="right")

    # programs page
    apps = tk.Frame(body, bg=U.BG)
    procs = {}
    states = {}
    icons = []
    for name, icon, title, what in PROGRAMS:
        row = tk.Frame(apps, bg=U.BG)
        row.pack(fill="x", pady=4)
        try:
            img = tk.PhotoImage(file=os.path.join(HERE, "icons", f"{icon}-48.png"))
            icons.append(img)
            tk.Label(row, image=img, bg=U.BG).pack(side="left", padx=(0, 10))
        except tk.TclError:
            pass
        ttk.Button(row, text=title, width=14, command=lambda n=name: run(n)).pack(side="left")
        txt = tk.Frame(row, bg=U.BG)
        txt.pack(side="left", fill="x", expand=True, padx=(12, 0))
        wrap(label(txt, what)).pack(fill="x")
        states[name] = label(txt, "", U.LCD)
        states[name].pack(fill="x")
    note = wrap(label(apps, "", U.AMBER))
    note.pack(fill="x", pady=(8, 0))
    wrap(label(apps, f"Command line options: {terminal_name()} --help", U.DIM)).pack(
        fill="x", pady=(8, 0))

    def run(name):
        try:
            procs.setdefault(name, []).append(start_program(name))
        except OSError as e:
            states[name].configure(text=f"could not start: {e}", fg=U.RED)
            return
        states[name].configure(text="starting...", fg=U.LCD)

    def watch():
        for name, ps in procs.items():
            ps[:] = [p for p in ps if p.poll() is None]
            n = len(ps)
            if states[name].cget("fg") != U.RED or n:
                states[name].configure(text=("running" if n == 1 else f"{n} running") if n else "", fg=U.LCD)
        root.after(1000, watch)

    def show(which):
        setup.pack_forget()
        apps.pack_forget()
        if which == "setup":
            setup.pack(fill="both", expand=True)
            page_btn.configure(text="Programs", command=lambda: show("apps"))
            check_ffmpeg()
            check_rns()
        else:
            me["setup_done"] = True
            keep()
            apps.pack(fill="both", expand=True)
            page_btn.configure(text="Setup", command=lambda: show("setup"))
            in_thread(ffmpeg_state, lambda r: note.configure(
                text="" if r[0] else "ffmpeg not found. Install it in Setup."))

    U.restore_geometry(root, me.get("geometry"), me.get("zoomed"), "760x560")
    U.track_geometry(root, lambda g, z: (g and me.__setitem__("geometry", g), me.__setitem__("zoomed", z), keep()))
    show("apps" if me.get("setup_done") and "--setup" not in args else "setup")
    drain()
    watch()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
