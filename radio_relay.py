"""radio-lxst Radio Relay: puts another radio-lxst station on air again, as "<own>: <Origin> (RELAY)".

  python radio_relay.py                      the window
  python radio_relay.py --headless [CALLID]  no window (CALLID: the origin, kept for the next time)
  python radio_relay.py --ctl [COMMAND]      commands to the running relay (relay, status, listeners, stop, onair...)

Its own folder relay/ (settings.json, storage/ with its identity): a station on the same PC is not touched."""
import argparse
import json
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import queue
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "relay")
SETTINGS = os.path.join(DIR, "settings.json")
STORAGE = os.path.join(DIR, "storage")
LOG = os.path.join(DIR, "relay.log")
LOG_MAX = 5_000_000
NEW = {"name": "", "mode": "relay", "relay_id": "", "relay_origin_name": "", "identity": "storage/identity",
       "slots": 0, "frame_ms": 60, "lxmf_on": False, "page_node": False, "chat_on": False, "announce_on_start": True,
       "auto_start": True, "send_lyrics": False, "master_on": False, "gui_autostart": False}


def load():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    return {**NEW, **s}


def save(**kv):
    os.makedirs(DIR, exist_ok=True)
    s = load()
    s.update(kv)
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, SETTINGS)
    return s


def good_id(text):
    try:
        return len(bytes.fromhex(text.strip())) == 16
    except ValueError:
        return False


def run_engine(extra):
    """The station engine on the relay folder, in this process."""
    sys.path.insert(0, HERE)
    import radio_lxst
    sys.modules.setdefault("radio_lxst", radio_lxst)
    import launch
    launch.APP = "server"  # compiled: a restart starts the engine again, with these arguments
    sys.argv = [os.path.join(HERE, "radio_lxst.py"), "--settings", SETTINGS] + extra
    return radio_lxst.main()


def query(line):
    sys.path.insert(0, HERE)
    import station_ctl
    return station_ctl.query(STORAGE, line)


def main():
    ap = argparse.ArgumentParser(description="radio-lxst Radio Relay")
    ap.add_argument("--headless", nargs="?", const="", metavar="CALLID", help="run with no window")
    ap.add_argument("--status", type=int, default=15, help="headless: seconds between status lines, 0 = none")
    ap.add_argument("--ctl", nargs="*", metavar="COMMAND", help="commands to the running relay")
    ap.add_argument("--rnsconfig", default=None, help="Reticulum config dir")
    a = ap.parse_args()
    if a.ctl is not None:
        return run_engine(["--ctl"] + a.ctl)
    if a.headless is not None:
        if a.headless:
            if not good_id(a.headless):
                ap.error("CALLID: the Call ID of the origin station (32 hex)")
            if a.headless.lower() != load()["relay_id"]:
                save(relay_id=a.headless.lower(), relay_origin_name="")
        s = load() if os.path.isfile(SETTINGS) else save()
        if not s["relay_id"]:
            import launch
            ap.error("no origin station yet: " + ("radio-lxst relay" if launch.COMPILED else "radio_relay.py") + " --headless CALLID")
        extra = ["--status", str(a.status)] + (["--rnsconfig", a.rnsconfig] if a.rnsconfig else [])
        return run_engine(extra)
    gui()


# the window: settings, start/stop, state; the relay itself runs headless beside it
def gui():
    import tkinter as tk
    from tkinter import ttk, messagebox
    sys.path.insert(0, HERE)
    import ui_common as U
    import relay as R
    try:
        with open(os.path.join(HERE, "settings.json"), encoding="utf-8") as f:
            theme = json.load(f).get("theme")
    except (OSError, ValueError):
        theme = None
    U.apply_theme(theme or "Classic")
    U.app_id("relay")
    root = tk.Tk()
    root.title(f"RADIO-LXST RELAY v{R.rl.__version__}")
    U.apply_style(root)
    root.configure(bg=U.BG)
    U.set_icon(root, "relay")
    s = load()
    v_id, v_own = tk.StringVar(value=s["relay_id"]), tk.StringVar(value=R.own_part(s["name"]))
    v_slots = tk.StringVar(value=str(s.get("slots", 0)))
    v_q = tk.StringVar(value="Steady" if int(s.get("frame_ms", 60)) == 120 else "High")
    f = ttk.Frame(root, padding=10)
    f.pack(fill="both", expand=True)
    ttk.Label(f, text="Origin station Call ID").grid(row=0, column=0, sticky="w")
    ttk.Entry(f, textvariable=v_id, width=36).grid(row=0, column=1, sticky="w", pady=2)
    ttk.Label(f, text="Your part of the name").grid(row=1, column=0, sticky="w")
    row = ttk.Frame(f)
    row.grid(row=1, column=1, sticky="w", pady=2)
    ttk.Entry(row, textvariable=v_own, width=18).pack(side="left")
    name_l = ttk.Label(row, text="", style="Dim.TLabel")
    name_l.pack(side="left", padx=8)
    ttk.Label(f, text="Listener slots").grid(row=2, column=0, sticky="w")
    row = ttk.Frame(f)
    row.grid(row=2, column=1, sticky="w", pady=2)
    ttk.Spinbox(row, from_=0, to=99, width=4, textvariable=v_slots).pack(side="left")
    ttk.Label(row, text="0 = no limit", style="Dim.TLabel").pack(side="left", padx=(4, 16))
    ttk.Label(row, text="Quality").pack(side="left")
    ttk.Combobox(row, textvariable=v_q, values=["High", "Steady"], width=8, state="readonly").pack(side="left", padx=4)
    v_auto = tk.BooleanVar(value=bool(s.get("gui_autostart")))
    ttk.Checkbutton(f, text="Start the relay when this window opens", variable=v_auto,
                    command=lambda: save(gui_autostart=v_auto.get())).grid(row=3, column=1, sticky="w", pady=(4, 0))
    btns = ttk.Frame(f)
    btns.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 4))
    b_start = ttk.Button(btns, text="Start relay", width=16)
    b_start.pack(side="left")
    b_stop = ttk.Button(btns, text="Stop relay", width=16)
    b_stop.pack(side="left", padx=6)
    b_restart = ttk.Button(btns, text="Restart relay", width=16)
    b_restart.pack(side="left", padx=(0, 6))
    b_mon = ttk.Button(btns, text="Monitor", width=14)
    b_mon.pack(side="left", padx=(0, 6))
    b_copy = ttk.Button(btns, text="Copy relay Call ID", width=20)
    b_copy.pack(side="left")
    st_relay = ttk.Label(f, text="", font=U.TITLE_FONT)
    st_relay.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
    st_origin = ttk.Label(f, text="")
    st_origin.grid(row=6, column=0, columnspan=2, sticky="w")
    st_track = ttk.Label(f, text="", style="Dim.TLabel")
    st_track.grid(row=7, column=0, columnspan=2, sticky="w")
    st_more = ttk.Label(f, text="", style="Dim.TLabel")
    st_more.grid(row=8, column=0, columnspan=2, sticky="w")
    logbox = tk.Text(f, height=12, width=96, bg=U.LCD_BG, fg=U.TEXT, font=U.LOG_FONT, relief="flat",
                     state="disabled", wrap="none")
    logbox.grid(row=9, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
    f.rowconfigure(9, weight=1)
    f.columnconfigure(1, weight=1)
    done = queue.Queue()  # work of the threads, run by the window's own thread (Tk is not called from threads)
    state = {"j": None, "proc": None, "log_pos": 0, "busy": False, "cid": "", "first": True, "restarting": False}

    def name_preview(*_):
        name_l.configure(text="on air as: " + R.full_name(v_own.get(), load().get("relay_origin_name") or "<origin name>"))
    v_own.trace_add("write", name_preview)
    name_preview()

    def ask(line, then=None):
        def work():
            out = query(line)
            if then:
                done.put(lambda: then(out))
        threading.Thread(target=work, daemon=True).start()

    def settings_now():
        if not good_id(v_id.get()):
            messagebox.showwarning("Radio Relay", "Origin station Call ID: 32 hex characters (Copy Call ID on it).",
                                   parent=root)
            return None
        try:
            slots = max(0, min(99, int(v_slots.get())))
        except ValueError:
            slots = 0
        old = load()
        kv = {"relay_id": v_id.get().strip().lower(), "name": R.own_part(v_own.get()), "slots": slots,
              "frame_ms": 120 if v_q.get() == "Steady" else 60}
        if kv["relay_id"] != old["relay_id"]:
            kv["relay_origin_name"] = ""
        return old, save(**kv)

    def start():
        got = settings_now()
        if got is None:
            return
        old, s = got
        j = state["j"]
        if j is None:  # not running: start the headless relay beside the window
            launch()
            return
        # running: the changes as commands, then on air
        apply_running(old, s, j)

    def launch(again=False):
        """The headless relay beside the window (again: a restart, it waits for the old one to let go)."""
        os.makedirs(DIR, exist_ok=True)
        if os.path.isfile(LOG) and os.path.getsize(LOG) > LOG_MAX:
            os.replace(LOG, LOG + ".old")
        out = open(LOG, "a", encoding="utf-8")
        state["log_pos"] = os.path.getsize(LOG)
        import launch
        state["proc"] = subprocess.Popen(launch.cmd("relay", "--headless", "--status", "0"),
                                         cwd=HERE, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         env=dict(os.environ, RADIO_LXST_RESTART="1") if again else None,
                                         creationflags=0x00000008 if sys.platform == "win32" else 0)
        out.close()

    def apply_running(old, s, j):
        if s["relay_id"] != old["relay_id"] or j.get("origin") != s["relay_id"]:
            ask(f"source relay {s['relay_id']}")
        if s["name"] != R.own_part(j.get("own")):
            ask(f"name {s['name']}" if s["name"] else "name radio-lxst")
        if s["slots"] != j.get("slots"):
            ask(f"slots {s['slots']}")
        if s["frame_ms"] != old["frame_ms"]:
            ask("quality " + ("steady" if s["frame_ms"] == 120 else "high"))
        ask("onair")

    def restart():
        if state["j"] is None or state["restarting"]:
            return
        if settings_now() is None:
            return
        state["restarting"] = True
        st_relay.configure(text="Restarting the relay...", foreground=U.AMBER)

        def work():
            query("shutdown")
            t = time.time()
            while time.time() - t < 30 and query("relay json") is not None:
                time.sleep(0.5)
            time.sleep(1)

            def again():
                state["restarting"], state["j"] = False, None
                launch(again=True)
            done.put(again)
        threading.Thread(target=work, daemon=True).start()

    def stop():
        if state["j"] is not None:
            ask("stop")

    def monitor():
        j = state["j"]
        if j is not None:
            ask("monitor " + ("off" if j.get("mon") else "on"))

    def copy_cid():
        if state["cid"]:
            U.copy_text(root, state["cid"])
            st_more.configure(text="relay Call ID copied")

    b_start.configure(command=start)
    b_stop.configure(command=stop)
    b_restart.configure(command=restart)
    b_copy.configure(command=copy_cid)
    b_mon.configure(command=monitor)

    def show(out):
        state["busy"] = False
        if state["restarting"]:
            return
        j = None
        if out:
            try:
                j = json.loads(out[-1])
            except (ValueError, IndexError):
                j = None
        state["j"] = j
        first, state["first"] = state["first"], False
        if j is None and first and v_auto.get() and good_id(v_id.get()):
            start()  # the box: the relay starts with the window
        b_restart.state(["!disabled"] if j is not None else ["disabled"])
        if j is None:
            starting = state["proc"] is not None and state["proc"].poll() is None
            st_relay.configure(text="Relay starting..." if starting else "Relay not running", foreground=U.DIM)
            st_origin.configure(text="")
            st_track.configure(text="")
            b_stop.state(["disabled"])
            b_mon.state(["disabled"])
            b_mon.configure(text="Monitor")
            return
        b_mon.state(["!disabled"])
        b_mon.configure(text="Monitor ON" if j.get("mon") else "Monitor")
        b_stop.state(["!disabled"] if j["on"] or j["want"] else ["disabled"])
        state["cid"] = j.get("cid") or ""
        if j["on"]:
            st_relay.configure(text=f"ON AIR  {j['name']}", foreground=U.RED)
        elif j["pending"]:
            st_relay.configure(text=f"Preparing stamps (first start only)  {j['name']}", foreground=U.AMBER)
        elif j["want"]:
            st_relay.configure(text="Waiting for the origin station", foreground=U.AMBER)
        else:
            st_relay.configure(text="Off air (Start relay to go on air)", foreground=U.DIM)
        st_origin.configure(text=f"Origin: {j['origin_name'] or j['origin']}  -  {j['origin_state']}")
        st_track.configure(text=f"Now: {j['track'] or '-'}")
        st_more.configure(text=f"Listeners {j['listeners']}" + (f"/{j['slots']}" if j["slots"] else "")
                          + f"   buffer {j['buffer']:.1f} s   relay Call ID {j['cid']}")
        name_preview()

    def poll():
        if not state["busy"]:
            state["busy"] = True
            ask("relay json", show)
        try:
            with open(LOG, encoding="utf-8", errors="replace") as fh:
                fh.seek(state["log_pos"] if state["log_pos"] <= os.path.getsize(LOG) else 0)
                new = fh.read()
                state["log_pos"] = fh.tell()
        except OSError:
            new = ""
        if new:
            logbox.configure(state="normal")
            logbox.insert("end", new)
            logbox.delete("1.0", "end-400l")
            logbox.see("end")
            logbox.configure(state="disabled")
        root.after(1000, poll)

    def close():
        if state["j"] is not None:
            r = messagebox.askyesnocancel("Radio Relay", "Shut the relay down too?\n\n"
                                          "No = it keeps running without the window (open it again to see it).",
                                          parent=root)
            if r is None:
                return
            if r:
                query("shutdown")
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    try:
        state["log_pos"] = max(0, os.path.getsize(LOG) - 4000)
    except OSError:
        pass
    def drain():
        root.after(100, drain)  # first: an error in one result does not stop the next ones
        while True:
            try:
                fn = done.get_nowait()
            except queue.Empty:
                break
            fn()

    drain()
    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
