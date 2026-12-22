"""Plugins tab, the same in the station and the player."""
import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

import tkinter.font as tkfont
import ui_common
from ui_common import tooltip

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(HERE, "plugin_examples")
KIND_TEXT = {"dsp": "Audio", "vis": "Visualizer", "general": "Events", "art": "Cover art"}


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


SEEN_FILE = ".examples"  # examples already given to this folder: one deleted by the user does not come back


def first_folder(folder):
    """The plugins folder gets the examples it never had (all off): all of them when new, the new ones later."""
    if not os.path.isdir(EXAMPLES):
        return
    seen_path = os.path.join(folder, SEEN_FILE)
    try:
        os.makedirs(folder, exist_ok=True)
        try:
            with open(seen_path, encoding="utf-8") as f:
                seen = set(f.read().split())
        except OSError:
            seen = {f for f in os.listdir(folder) if f.endswith(".py")}  # folder from before this list
        names = sorted(f for f in os.listdir(EXAMPLES) if f.endswith(".py"))
        for f in names:
            if f not in seen and not os.path.exists(os.path.join(folder, f)):
                shutil.copy2(os.path.join(EXAMPLES, f), os.path.join(folder, f))
        with open(seen_path, "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(seen | set(names))) + "\n")
    except OSError:
        pass



ABOUT_LINES = 2


def fit_lines(text, font, width, lines):
    """Wrap text to width (pixels), at most lines rows; the last row ends with ... when cut."""
    out = []
    for para in text.split("\n"):
        row = ""
        for word in para.split(" "):
            cand = f"{row} {word}" if row else word
            if row and font.measure(cand) > width:
                out.append(row)
                row = word
            else:
                row = cand
        out.append(row)
    if len(out) <= lines:
        return "\n".join(out)
    last = out[lines - 1]
    while last and font.measure(last + "...") > width:
        last = last[:-1]
    return "\n".join(out[:lines - 1] + [last.rstrip() + "..."])


class PluginsTab:
    """host() -> plugins.Host, s = the settings dict, save() writes them, log(text)."""

    def __init__(self, parent, host, s, save, log, where):
        self.host, self.s, self.save, self.log, self.where = host, s, save, log, where
        self.frame = ttk.Frame(parent, padding=6)
        self.sel = None
        self._ver = None
        f = self.frame

        top = ttk.Frame(f)
        top.pack(fill="x")
        remote = getattr(host(), "remote", False)  # the remote window: the folder is on the station
        for text, cmd, tip in ((("Open folder", self._open, "Put your plugin .py files here"),) if not remote else ()) + (
                               ("Reload", self._reload, "Read the folder again: new and changed plugins"),):
            b = ttk.Button(top, text=text, command=cmd)
            b.pack(side="left", padx=(0, 6))
            tooltip(b, tip)
        self.l_folder = ttk.Label(top, text="", foreground=ui_common.DIM)
        self.l_folder.pack(side="left", padx=6)

        mid = self.mid = ttk.Frame(f)  # packed last: a low window shortens the list, not what is under it
        cols = ("kind", "on", "ms", "status")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", height=8, selectmode="browse")
        self.tree.heading("#0", text="Plugin", anchor="w")
        for c, t, w in (("kind", "Type", 90), ("on", "On", 50), ("ms", "ms", 60), ("status", "Status", 320)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=ui_common.px(w), stretch=c == "status", anchor="w")
        self.tree.column("#0", width=ui_common.px(200), stretch=False)
        self.tree.tag_configure("err", foreground=ui_common.RED)
        self.tree.tag_configure("on", foreground=ui_common.LCD)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._select())
        self.tree.bind("<Double-1>", lambda e: self._toggle())
        self.tree.bind("<space>", lambda e: self._toggle())
        self.tree.bind("<Return>", lambda e: self._settings())

        btns = self.btns = ttk.Frame(f)  # the player adds its own choices at the right
        self.b_on = ttk.Button(btns, text="On / Off", command=self._toggle)
        self.b_on.pack(side="left", padx=(0, 6))
        self.b_set = ttk.Button(btns, text="Settings...", command=self._settings)
        self.b_set.pack(side="left", padx=(0, 6))
        tooltip(self.b_set, "Change the settings of the plugin picked (Enter)")
        self.b_up = ttk.Button(btns, text="Up", command=lambda: self._move(-1))
        self.b_up.pack(side="left", padx=(0, 6))
        self.b_dn = ttk.Button(btns, text="Down", command=lambda: self._move(1))
        self.b_dn.pack(side="left", padx=(0, 6))
        tooltip(self.b_up, "Audio plugins run in this order")
        hint = ("Audio plugins run after the Master DSP, before volume and limiter: every listener hears them."
                if where == "station" else "Audio plugins change only what you hear.")
        ttk.Label(btns, text=hint, foreground=ui_common.DIM).pack(side="left", padx=6)

        self.box = ttk.LabelFrame(f, text="About", padding=6)
        # fixed two lines: picking a plugin never changes the window's size
        fnt = tkfont.nametofont(ui_common.UI_FONT)
        hold = ttk.Frame(self.box, height=fnt.metrics("linespace") * ABOUT_LINES + 2)
        hold.pack(fill="x")
        hold.pack_propagate(False)
        self.l_about = ttk.Label(hold, text="Pick a plugin.", foreground=ui_common.DIM, justify="left", anchor="nw")
        self.l_about.pack(fill="both", expand=True)
        self._about = ("Pick a plugin.", ui_common.DIM)
        hold.bind("<Configure>", lambda e: self._show_about())
        trust = ttk.Label(f, text="Plugins are Python programs: add only plugins you trust.", foreground=ui_common.DIM)
        trust.pack(side="bottom", anchor="w", pady=(4, 0))
        self.box.pack(side="bottom", fill="x", pady=(8, 0))
        btns.pack(side="bottom", fill="x", pady=(6, 0))
        mid.pack(fill="both", expand=True, pady=(6, 0))
        self.wins = {}  # file -> its settings window
        self.frame.after(500, self._tick)

    # ---------- list ----------
    def _tick(self):
        try:
            self._refresh()
        except tk.TclError:
            return
        self.frame.after(1000, self._tick)

    def _refresh(self):
        h = self.host()
        if h is None:
            return
        self.l_folder.configure(text=h.folder)
        rows = h.state()
        files = [r["file"] for r in rows]
        if files != list(self.tree.get_children()):
            self.tree.delete(*self.tree.get_children())
            for r in rows:
                self.tree.insert("", "end", iid=r["file"], text=r["name"])
            if self.sel in files:
                self.tree.selection_set(self.sel)
        for r in rows:
            vals = ("Visualizer GPU" if r.get("gpu") else KIND_TEXT.get(r["kind"], "-"), "on" if r["on"] else "", f"{r['ms']:.1f}" if r["on"] and r["kind"] == "dsp" else "",
                    r["error"] or (r["file"] if not r["on"] else "running"))
            tag = ("err",) if r["error"] else ("on",) if r["on"] else ()
            if self.tree.item(r["file"], "values") != tuple(str(v) for v in vals):
                self.tree.item(r["file"], values=vals)
            if tuple(self.tree.item(r["file"], "tags")) != tag:
                self.tree.item(r["file"], tags=tag)
        for w in self.wins.values():
            if w.winfo_exists() and hasattr(w, "art_sync"):
                w.art_sync()
        if self._ver != h.version:
            self._ver = h.version
            self._select(keep=True)

    def _row(self):
        h = self.host()
        return next((r for r in h.state() if r["file"] == self.sel), None) if h and self.sel else None

    def _select(self, keep=False):
        s = self.tree.selection()
        self.sel = s[0] if s else None
        r = self._row()
        if not r:
            self._show_about("Pick a plugin.", ui_common.DIM)
            self.b_set.state(["disabled"])
            return
        about = r["about"] or r["file"]
        if r["error"]:
            about += f"\n{r['error']}"
        self._show_about(about, ui_common.RED if r["error"] else ui_common.TEXT)
        self.b_set.state(["!disabled"] if r["spec"] else ["disabled"])

    def _show_about(self, text=None, colour=None):
        if text is not None:
            self._about = (text, colour)
        text, colour = self._about
        w = self.l_about.master.winfo_width()
        if w > 20:
            text = fit_lines(text, tkfont.nametofont(ui_common.UI_FONT), w - 4, ABOUT_LINES)
        self.l_about.configure(text=text, foreground=colour)

    def _settings(self):
        """The settings of the plugin picked, in a window of its own (one per plugin)."""
        r = self._row()
        if not r or not r["spec"]:
            return
        w = self.wins.get(r["file"])
        if w is not None and w.winfo_exists() and getattr(w, "spec", None) != r["spec"]:
            w.destroy()  # the plugin changed (Reload): its params are built again
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return
        w = self.wins[r["file"]] = tk.Toplevel(self.frame, bg=ui_common.BG)
        w.spec = r["spec"]
        w.title(f"{r['name']} settings")
        w.transient(self.frame.winfo_toplevel())
        w.resizable(False, False)
        body = ttk.Frame(w, padding=10)
        body.pack(fill="both", expand=True)
        if r["about"]:
            ttk.Label(body, text=r["about"], foreground=ui_common.DIM, wraplength=ui_common.px(420),
                      justify="left").pack(fill="x", pady=(0, 8))
        grid = ttk.Frame(body)
        grid.pack(fill="x")
        self._build_params(r, grid)
        if r["kind"] == "art" and hasattr(self.host(), "art_preview"):
            self._art_box(w, body, r)
        ttk.Button(body, text="Close", command=w.destroy).pack(anchor="e", pady=(10, 0))
        w.bind("<Escape>", lambda e: w.destroy())

    def _build_params(self, r, box):
        file = r["file"]
        top = box.winfo_toplevel()  # a button may change a setting: its control is found here
        top.file, top.vars, top.shown = file, {}, {}
        for i, (k, sp) in enumerate(r["spec"].items()):
            ttk.Label(box, text=k.replace("_", " ").capitalize()).grid(row=i, column=0, sticky="w", padx=(0, 10), pady=2)
            v = r["params"].get(k, sp["default"])
            if sp["type"] == "bool":
                var = tk.BooleanVar(value=bool(v))
                ttk.Checkbutton(box, variable=var,
                                command=lambda k=k, var=var: self._set(k, file=file, value=var.get())).grid(row=i, column=1, sticky="w")
            elif sp["type"] == "text":
                var = tk.StringVar(value=str(v))
                en = ttk.Entry(box, textvariable=var, width=10)
                en.grid(row=i, column=1, sticky="we")  # as wide as the sliders
                for seq in ("<Return>", "<FocusOut>"):
                    en.bind(seq, lambda e, k=k, var=var: self._set(k, file=file, value=var.get()))
                ttk.Button(box, text="Reset", width=6,
                           command=lambda k=k, var=var, sp=sp: (var.set(sp["default"]),
                                                                self._set(k, file=file, value=sp["default"]))).grid(row=i, column=3)
            elif sp["type"] == "choice":
                var = tk.StringVar(value=v)
                cb = ttk.Combobox(box, textvariable=var, values=sp["choices"], state="readonly", width=10)
                cb.grid(row=i, column=1, sticky="we")  # as wide as the sliders
                cb.bind("<<ComboboxSelected>>", lambda e, k=k, var=var: self._set(k, file=file, value=var.get()))
            else:
                var = tk.DoubleVar(value=float(v))
                lbl = ttk.Label(box, width=12)
                step = _step(sp["min"], sp["max"])

                def shown(*_, var=var, lbl=lbl, sp=sp, step=step):
                    lbl.configure(text=f"{_fmt(var.get(), step)} {sp['unit']}".strip())

                sc = ttk.Scale(box, from_=sp["min"], to=sp["max"], variable=var, length=ui_common.px(260),
                               command=lambda val, var=var, step=step, shown=shown: (var.set(round(float(val) / step) * step), shown()))
                sc.grid(row=i, column=1, sticky="w")
                sc.bind("<ButtonRelease-1>", lambda e, k=k, var=var: self._set(k, file=file, value=var.get()))
                sc.bind("<KeyRelease>", lambda e, k=k, var=var: self._set(k, file=file, value=var.get()))
                lbl.grid(row=i, column=2, sticky="w", padx=6)
                shown()
                top.shown[k] = shown
                ttk.Button(box, text="Reset", width=6,
                           command=lambda k=k, var=var, sp=sp, shown=shown: (var.set(sp["default"]), shown(),
                                                                              self._set(k, file=file, value=sp["default"]))).grid(row=i, column=3)
            top.vars[k] = var

    def _art_box(self, w, body, r):
        """Art plugin: the window works on a draft, drawn in the preview only; Apply puts it on air in one go.
        Randomize = another seed; Keep saves the good ones, Kept and Backups put them to use or back."""
        import json
        import random
        import covers
        file = r["file"]
        h0 = self.host()
        box = ttk.LabelFrame(body, text="Preview", padding=6)
        box.pack(fill="x", pady=(10, 0))
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Effect").pack(side="left")
        names = [n for _, n in covers.EFFECTS]
        v_fx = tk.StringVar(value=covers.EFFECT_NAMES["original"])
        cb = ttk.Combobox(top, textvariable=v_fx, values=names, state="readonly", width=12)
        cb.pack(side="left", padx=6)
        tooltip(cb, "How the pictures look with each display effect (the station's own is set in Settings)")
        row = ttk.Frame(box)
        row.pack(fill="x")
        pics = []
        for t in ("Logo", "Cover"):
            col = ttk.Frame(row)
            col.pack(side="left", padx=(0, 12))
            lb = tk.Label(col, bg=ui_common.BG, bd=0)
            lb.pack()
            ttk.Label(col, text=t, foreground=ui_common.DIM).pack()
            pics.append(lb)
        side_col = ttk.Frame(row)
        side_col.pack(side="left", fill="y")
        msg = ttk.Label(side_col, text="", foreground=ui_common.RED, wraplength=ui_common.px(170), justify="left")
        msg.pack(side="top", anchor="w")

        side = ui_common.px(128)
        blank = tk.PhotoImage(master=w, width=side, height=side)

        def show():
            h = self.host()
            if not h or not w.winfo_exists():
                return
            lg, cv, err = h.art_preview(file, side, covers.effect_key(v_fx.get()) or "original", w.draft)
            msg.configure(text=err, foreground=ui_common.RED)
            for lb, a in zip(pics, (lg, cv)):
                img = tk.PhotoImage(master=w, data=covers.to_ppm(a), format="PPM") if a is not None else blank
                lb.configure(image=img)
                lb.img = img
        w.base, w.draft, w.undo = dict(r["params"]), dict(r["params"]), []

        def controls():
            for k, var in w.vars.items():
                if k in w.draft:
                    var.set(w.draft[k])
                    if k in w.shown:
                        w.shown[k]()

        def refresh(draw=True):
            dirty = w.draft != w.base
            l_dirty.configure(text="Preview only - not on air" if dirty else "")
            for b, yes in ((b_back, w.undo), (b_apply, dirty), (b_discard, dirty)):
                b.state(["!disabled"] if yes else ["disabled"])
            if draw:
                show()

        def change(values, undo=True):
            new = {**w.draft, **values}
            if new != w.draft:
                if undo:
                    w.undo = (w.undo + [w.draft])[-50:]
                w.draft = new
                controls()
                refresh()

        def back():
            if w.undo:
                change(w.undo.pop(), undo=False)
                refresh(draw=False)

        def apply():
            h = self.host()
            p = h.set_params(self.s, file, w.draft) if h else None
            if p:
                w.base = w.draft = dict(p.values)
                self.save()
                refresh(draw=False)
                msg.configure(text="Applied" if p.on else "Applied (the plugin is off)", foreground=ui_common.LCD)

        def sync():
            """Settings changed elsewhere (web control, a command): followed, a draft in progress stays."""
            row = next((x for x in self.host().state() if x["file"] == file), None)
            if row and dict(row["params"]) != w.base:
                old, w.base = w.base, dict(row["params"])
                w.draft = {**w.base, **{k: v for k, v in w.draft.items() if v != old.get(k)}}
                controls()
                refresh()
        w.art_change, w.art_sync = change, sync
        cb.bind("<<ComboboxSelected>>", lambda e: show())
        btns = ttk.Frame(side_col)
        btns.pack(side="bottom", anchor="w")
        l_dirty = ttk.Label(box, text="", foreground=ui_common.AMBER)
        l_dirty.pack(anchor="w", pady=(6, 0))
        acts = ttk.Frame(box)
        acts.pack(fill="x", pady=(4, 0))

        def act(text, cmd, tip, style=None):
            b = ttk.Button(acts, text=text, command=cmd, **({"style": style} if style else {}))
            b.pack(side="left", padx=(0, 6))
            tooltip(b, tip)
            return b
        if "seed" in r["spec"]:
            sp = r["spec"]["seed"]
            act("Randomize", lambda: change({"seed": float(random.randint(int(sp["min"]), int(sp["max"])))}),
                "Another look, only in the preview")
        b_back = act("Back", back, "The look before this one")
        b_apply = act("Apply", apply, "Put this look on air", "Air.TButton")
        b_discard = act("Discard", lambda: change(w.base), "Back to the look on air")
        if getattr(h0, "ctl", None) and getattr(h0, "studio", None):
            def say(text, err=False):
                msg.configure(text=text, foreground=ui_common.RED if err else ui_common.LCD)

            def run(line):
                try:
                    out = self.host().ctl(line)
                    out = "\n".join(out) if isinstance(out, list) else str(out)
                    self.log(out)
                    sync()  # Set and Use may change Draw / Use on
                    say(out)
                    return True
                except Exception as e:
                    say(str(e), True)
                    return False
            for what in ("logo", "cover"):
                b = ttk.Button(btns, text=f"Keep {what}", command=lambda what=what: run(f"art keep {what} {file} {json.dumps(w.draft)}"))
                b.pack(anchor="w", pady=1)
                tooltip(b, f"Save this {what} (the one in the preview, big) in storage/covers/kept")
            for what, tip in (("logo", "The logo of the preview becomes the station logo now (also saved in Kept)"),
                              ("cover", "The cover of the preview becomes the cover of the folder on air now, for its tracks without their own (also saved in Kept)")):
                b = ttk.Button(btns, text=f"Set {what}", command=lambda what=what: run(f"art set {what} {file} {json.dumps(w.draft)}"))
                b.pack(anchor="w", pady=1)
                tooltip(b, tip)
            ttk.Button(btns, text="Kept...", command=lambda: self._art_list(w, "kept", run)).pack(anchor="w", pady=1)
            ttk.Button(btns, text="Backups...", command=lambda: self._art_list(w, "backup", run)).pack(anchor="w", pady=1)
        refresh()

    def _art_list(self, parent, kind, run):
        """Kept pictures (use as logo, default cover, cover of the folder on air; delete) or backups (restore)."""
        import covers
        st = self.host().studio
        win = tk.Toplevel(parent, bg=ui_common.BG)
        win.title("Kept pictures" if kind == "kept" else "Backups")
        win.transient(parent)
        body = ttk.Frame(win, padding=8)
        body.pack(fill="both", expand=True)
        cv = tk.Canvas(body, bg=ui_common.BG, highlightthickness=0, width=ui_common.px(560), height=ui_common.px(420))
        sb = ttk.Scrollbar(body, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        inner = ttk.Frame(cv)
        cv.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        px = ui_common.px(96)
        tips = {"Set cover": "Cover of the folder on air, for its tracks without their own",
                "Set default cover": "For the tracks without a cover, when no art plugin draws them"}

        def fill():
            for c in inner.winfo_children():
                c.destroy()
            names = st.kept() if kind == "kept" else st.backups()
            if not names:
                ttk.Label(inner, text="Nothing kept yet: Keep logo / Keep cover." if kind == "kept" else
                          "No backups: a picture replaced by Kept... is saved here first.",
                          foreground=ui_common.DIM).grid(row=0, column=0, sticky="w")
            for i, n in enumerate(names):
                fr = covers.load(st.path(kind, n), px, "fit")
                img = tk.PhotoImage(master=win, data=covers.to_ppm((fr[0][0] * 255).astype("uint8")), format="PPM") \
                    if fr else tk.PhotoImage(master=win, width=px, height=px)
                lb = tk.Label(inner, image=img, bg=ui_common.BG, bd=0)
                lb.img = img
                lb.grid(row=i, column=0, padx=(0, 10), pady=4)
                info = ttk.Frame(inner)
                info.grid(row=i, column=1, sticky="w")
                label = n
                if kind == "backup":
                    try:
                        what, folder = st.backup_target(n)
                        label = {"logo": "Logo", "default": "Default cover"}.get(what, f"Cover of {folder}") + f"  ({n})"
                    except ValueError:
                        pass
                ttk.Label(info, text=label).pack(anchor="w")
                bb = ttk.Frame(info)
                bb.pack(anchor="w", pady=(4, 0))
                acts = (("Set logo", f"art use {n} logo"), ("Set cover", f"art use {n} folder"),
                        ("Set default cover", f"art use {n} default"), ("Delete", f"art delete {n}")) \
                    if kind == "kept" else (("Restore", f"art restore {n}"),)
                for t, line in acts:
                    b = ttk.Button(bb, text=t, command=lambda line=line: run(line) and fill())
                    b.pack(side="left", padx=(0, 4))
                    if t in tips:
                        tooltip(b, tips[t])
        fill()
        ttk.Button(win, text="Close", command=win.destroy).pack(anchor="e", padx=8, pady=(0, 8))
        win.bind("<Escape>", lambda e: win.destroy())

    # ---------- actions ----------
    def _set(self, key, file=None, value=None):
        w = self.wins.get(file or self.sel)
        if w is not None and w.winfo_exists() and hasattr(w, "art_change"):
            w.art_change({key: value})  # only the draft: Apply puts it on air
            return
        h = self.host()
        if h and (file or self.sel) and h.set_param(self.s, file or self.sel, key, value):
            self.save()

    def _toggle(self):
        h, r = self.host(), self._row()
        if not h or not r:
            return
        if r["kind"] not in ("dsp", "vis", "general", "art"):
            return self.log(f"Plugin {r['file']}: {r['error'] or 'not loaded'}")
        p = h.set_on(self.s, self.sel, not r["on"])
        if p:
            self.log(f"Plugin {p.name} {'on' if p.on else 'off'}" + (f": {p.error}" if p.error else ""))
            self.save()
        self._refresh()

    def _move(self, step):
        h = self.host()
        if h and self.sel and h.move(self.s, self.sel, step):
            self.save()
            self._refresh()
            self.tree.selection_set(self.sel)

    def _open(self):
        h = self.host()
        if h:
            first_folder(h.folder)
            open_folder(h.folder)

    def _reload(self):
        h = self.host()
        if getattr(h, "remote", False):
            return h.reload()
        if h:
            first_folder(h.folder)
            h.save_to(self.s)
            n = len(h.load())
            self.log(f"Plugins: {n} in {h.folder}")
            specs = {r["file"]: r["spec"] for r in h.state()}
            for f, w in list(self.wins.items()):
                if w.winfo_exists() and getattr(w, "spec", None) != specs.get(f):
                    w.destroy()  # open on the old plugin: closed, Settings builds it again
            self._ver = None
            self._refresh()


def _step(lo, hi):
    span = hi - lo
    return 1.0 if span >= 50 else 0.1 if span >= 5 else 0.01


def _fmt(v, step):
    return f"{v:.0f}" if step >= 1 else f"{v:.1f}" if step >= 0.1 else f"{v:.2f}"
