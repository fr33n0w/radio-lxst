#!/usr/bin/env python3
# radio-lxst player: comments of the station on now (on the station and on its tracks), read and written.

import threading
import time
import tkinter as tk
from tkinter import ttk

import ui_common

REFRESH_S = 15   # window open: what changed is asked this often (and when the meta says there is more)
TEXT_MAX = 300


def _c(name):
    return getattr(ui_common, name)  # theme colours, current after a theme change


class CommentsUI:
    def __init__(self, app):
        self.app = app
        self.s = app.s
        self.client = app.client
        self.win = None
        self._shown = None    # (station, newest) on the window
        self._asked = 0.0     # last refresh started (monotonic)
        self._busy = False
        self._sent = None     # reply of the last comment sent, shown by tick (Tk only in its thread)
        self.msg = ""

    # --- unread: the newest change seen in the window, per station
    def unread(self, snap):
        cid, cn = snap.get("call_id") or "", snap.get("cn")
        if not cid or not isinstance(cn, (int, float)) or not cn:
            return False
        return cn > float((self.s.get("comments_seen") or {}).get(cid, 0))

    def _mark_seen(self, cid, ts):
        seen = self.s.setdefault("comments_seen", {})
        if ts and ts > float(seen.get(cid, 0)):
            seen[cid] = ts
            while len(seen) > 300:
                seen.pop(next(iter(seen)))

    # --- window
    def open_window(self):
        if self.win:
            self.win.deiconify()
            self.win.lift()
            return
        BG, EDGE, LCD_BG, DIM = _c("BG"), _c("EDGE"), _c("LCD_BG"), _c("DIM")
        w = self.win = tk.Toplevel(self.app.root, bg=BG)
        w.title("Comments - radio-lxst player")
        try:
            ui_common.set_icon(w, "client")
        except Exception:
            pass
        w.minsize(ui_common.px(380), ui_common.px(360))
        g = self.s.get("comments_geom")
        w.geometry(g if isinstance(g, str) and g else f"{ui_common.px(520)}x{ui_common.px(580)}")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Configure>", lambda e: e.widget is w and self.s.__setitem__("comments_geom", w.geometry()), add="+")

        head = tk.Frame(w, bg=BG)
        head.pack(fill="x", padx=10, pady=(8, 0))
        self.w_title = tk.Label(head, text="Comments", bg=BG, fg=_c("LCD"), font=ui_common.TITLE_FONT, anchor="w")
        self.w_title.pack(fill="x")
        self.w_info = tk.Label(head, text="", bg=BG, fg=DIM, font=ui_common.UI_FONT, anchor="w", justify="left")
        self.w_info.pack(fill="x")

        # write: packed before the list, so a short window squeezes the list
        bottom = ttk.Frame(w)
        bottom.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.v_track = tk.BooleanVar(value=bool(self.s.get("comment_on_track", True)))
        self.w_track = ttk.Checkbutton(bottom, text="On the track playing now", variable=self.v_track,
                                       command=lambda: self.s.__setitem__("comment_on_track", self.v_track.get()))
        self.w_track.pack(anchor="w")
        er = tk.Frame(bottom, bg=EDGE, padx=1, pady=1)
        er.pack(fill="x", pady=(4, 4))
        self.w_edit = tk.Text(er, height=3, wrap="word", bg=_c("PANEL"), fg=_c("TEXT"), insertbackground=_c("TEXT"),
                              relief="flat", bd=0, padx=6, pady=4, font=ui_common.UI_FONT, highlightthickness=0)
        self.w_edit.pack(fill="x")
        self.w_edit.bind("<Return>", self._enter)
        self.w_edit.bind("<KeyRelease>", lambda e: self._count())
        row = ttk.Frame(bottom)
        row.pack(fill="x")
        self.w_count = ttk.Label(row, text="", style="Dim.TLabel")
        self.w_count.pack(side="left")
        self.b_send = ttk.Button(row, text="Send", command=self.send)
        self.b_send.pack(side="right")
        ttk.Button(row, text="Close", command=self.close).pack(side="right", padx=(0, 6))
        ttk.Button(row, text="Refresh", command=lambda: self.refresh(True)).pack(side="right", padx=(0, 6))

        box = tk.Frame(w, bg=EDGE, padx=2, pady=2)
        box.pack(fill="both", expand=True, padx=8, pady=6)
        t = self.w_text = tk.Text(box, bg=LCD_BG, fg=_c("LCD"), font=ui_common.LCD_FONT, wrap="word", relief="flat",
                                  bd=0, padx=10, pady=8, cursor="arrow", highlightthickness=0, spacing1=1, spacing3=1)
        sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        lcd, dimlcd = _c("LCD"), _c("LCD_DIM")
        t.tag_configure("head", foreground=ui_common.readable(ui_common.mix_color(dimlcd, lcd, 0.45), LCD_BG, 4.5),
                        spacing1=8)
        t.tag_configure("who", foreground=_c("AMBER"))
        t.tag_configure("where", foreground=_c("CYAN"))
        t.tag_configure("body", foreground=lcd, lmargin1=12, lmargin2=12)
        t.tag_configure("msg", foreground=DIM, justify="center")
        t.bind("<Button-3>", lambda e: ui_common.context_menu(self.app.root, e, [
            ("Copy all", lambda: ui_common.copy_text(self.app.root, t.get("1.0", "end-1c")))]))
        t.configure(state="disabled")
        self._shown = None
        self._count()
        self.refresh(True)
        self.w_edit.focus_set()

    def close(self):
        if self.win:
            try:
                self.s["comments_geom"] = self.win.geometry()
                self.win.destroy()
            except tk.TclError:
                pass
        self.win = None

    def rebuilt(self):
        """After a theme change the window went with the old widgets: made again."""
        was = self.win is not None
        self.win = None
        if was:
            self.app.root.after_idle(self.open_window)

    def _enter(self, ev):
        if ev.state & 0x1:  # Shift+Enter: a new line
            return None
        self.send()
        return "break"

    def _text(self):
        return self.w_edit.get("1.0", "end-1c").strip()

    def _count(self):
        n = len(self._text())
        self.w_count.configure(text=f"{n}/{TEXT_MAX}" + ("  too long" if n > TEXT_MAX else ""))

    # --- network, in threads
    def refresh(self, now=False):
        if self._busy or (not now and time.monotonic() - self._asked < REFRESH_S):
            return
        self._busy, self._asked = True, time.monotonic()

        def run():
            try:
                self.msg = self.client.comments_refresh()
            finally:
                self._busy = False
        threading.Thread(target=run, daemon=True).start()

    def send(self):
        snap = getattr(self.app, "snap", None) or {}
        text = self._text()
        if not text or len(text) > TEXT_MAX or self._sent == "busy":
            return
        if snap.get("state") != "playing" or snap.get("hc") is None:
            self.msg = "listen to a station that takes comments first"
            return
        track = snap.get("vote_np") if self.v_track.get() else ""
        if self.v_track.get() and not track:
            self.msg = "this track cannot be commented: uncheck it to write on the station"
            return
        self._sent = "busy"
        self.b_send.configure(state="disabled")

        def run():
            r = self.client.comment(text, track if track != "-" else "")
            self._sent = r
        threading.Thread(target=run, daemon=True).start()

    # --- display loop
    def tick(self, snap):
        if not self.win:
            return
        if isinstance(self._sent, dict):
            r, self._sent = self._sent, None
            self.b_send.configure(state="normal")
            if r.get("ok"):
                self.w_edit.delete("1.0", "end")
                self._count()
                self.msg = "sent: it shows up once the origin station has it" if r.get("relay") else ""
                self.refresh(True)
            else:
                self.msg = f"not sent: {r.get('err')}"
        cid, b = snap.get("call_id") or "", self.client.book
        cn = snap.get("cn")
        if snap.get("state") == "playing" and snap.get("hc") is not None:
            new = isinstance(cn, (int, float)) and (b.cid != cid or cn > b.cur)
            self.refresh(new and time.monotonic() - self._asked > 2)
        track = snap.get("track") or ""
        can_track = bool(snap.get("vote_np")) and snap.get("vote_np") != "-"
        self.w_track.configure(text=f"On the track playing now: {track[:60]}" if can_track and track else
                               "On the track playing now", state="normal" if can_track else "disabled")
        name = snap.get("name") or "the station"
        hc = snap.get("hc")
        info = f"{name}" + (f"  -  {hc} heart{'s' if hc != 1 else ''}" if isinstance(hc, int) else "")
        if self.msg:
            info += f"  -  {self.msg}"
        elif snap.get("state") == "playing" and hc is None:
            info += "  -  this station takes no comments"
        self.w_info.configure(text=info)
        shown = (b.cid, b.cur, len(b.rows))
        if shown == self._shown or b.cid != cid:
            return
        self._shown = shown
        self._render(b.list())
        self._mark_seen(cid, b.cur)

    def _render(self, rows):
        t = self.w_text
        at_end = t.yview()[1] > 0.98
        t.configure(state="normal")
        t.delete("1.0", "end")
        if not rows:
            t.insert("end", "\nNo comments yet: write the first one.", "msg")
        for x in rows:
            when = time.strftime("%d/%m %H:%M", time.localtime(x.get("at", 0)))
            t.insert("end", f"{when}  ", "head")
            t.insert("end", x.get("w") or "(no name)", ("head", "who"))
            where = f"  on {x['tn']}" if x.get("tn") else "  on the station"
            t.insert("end", where + "\n", ("head", "where"))
            t.insert("end", str(x.get("tx", "")) + "\n", "body")
        t.configure(state="disabled")
        if at_end:
            t.see("end")
