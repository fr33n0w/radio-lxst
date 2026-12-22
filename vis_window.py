"""Visualizer window of the player: the vis plugin on draws into a numpy picture, shown scaled up."""
import math
import time
import tkinter as tk

import numpy as np

FPS = 25
BASE_W = 480  # the plugin draws about this wide; Tk zooms it to the window


class VisWindow:
    def __init__(self, root, host, frame, title, on_close):
        """host: plugins.Host, frame() -> last audio frame played or None, on_close() when the window goes."""
        self.host, self.frame, self.on_close = host, frame, on_close
        self.win = tk.Toplevel(root, bg="black")
        self.win.title(title)
        self.win.geometry("720x405")
        self.win.minsize(240, 135)
        self.canvas = tk.Canvas(self.win, bg="black", highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.item = self.canvas.create_image(0, 0, anchor="nw")
        self.img = None
        self.photo = None
        self.full = False
        self.ms = 0.0
        for seq in ("<Double-1>", "<F11>", "<Return>"):
            self.win.bind(seq, lambda e: self.fullscreen(not self.full))
        self.win.bind("<Escape>", lambda e: self.fullscreen(False))
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.alive = True
        self.win.after(100, self._loop)

    def set_title(self, title):
        if self.alive and self.win.title() != title:
            self.win.title(title)

    def fullscreen(self, on):
        self.full = on
        self.win.attributes("-fullscreen", on)

    def close(self):
        if not self.alive:
            return
        self.alive = False
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.on_close()

    def _loop(self):
        if not self.alive:
            return
        t0 = time.perf_counter()
        try:
            self._draw()
        except tk.TclError:
            return self.close()
        self.ms = (time.perf_counter() - t0) * 1000
        # heavy pictures (big window): fewer of them, the player window stays quick
        self.win.after(int(max(1000 / FPS - self.ms, self.ms * 0.7, 5)), self._loop)

    def _draw(self):
        w, h = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        scale = max(1, math.ceil(w / BASE_W))
        iw, ih = max(16, w // scale), max(9, h // scale)
        if self.img is None or self.img.shape[:2] != (ih, iw):
            self.img = np.zeros((ih, iw, 3), np.uint8)
        if not self.host.draw(self.img, self.frame()):
            self.img[:] = (self.img * 0.9).astype(np.uint8)  # nothing on: fades out
        ppm = b"P6 %d %d 255\n" % (iw, ih) + np.ascontiguousarray(self.img, np.uint8).tobytes()
        photo = tk.PhotoImage(master=self.win, data=ppm, format="PPM")
        if scale > 1:
            photo = photo.zoom(scale)
        self.canvas.itemconfigure(self.item, image=photo)
        self.canvas.coords(self.item, (w - iw * scale) // 2, (h - ih * scale) // 2)
        self.photo = photo
