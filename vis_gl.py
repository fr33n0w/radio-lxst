"""Visualizer window on the graphics card (OpenGL, pyglet), in a process of its own.

The player starts it (GLVis) and sends it the audio frames and the plugins settings; the window runs the
visualizer plugin itself: a numpy one draws at a size that follows the window and the card scales it smoothly,
a SHADER one is drawn whole by the card. If OpenGL does not start, the player uses the Tk window instead."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import pickle
import queue
import struct
import subprocess
import sys
import threading
import time

FPS_SEND = 30            # audio frames a second sent to the window
CAP_START, CAP_MIN, CAP_MAX = 640, 320, 1920  # width a numpy visualizer draws at, adjusted to its speed
SLOW_MS, FAST_MS = 24.0, 12.0


def _send(f, msg):
    data = pickle.dumps(msg, protocol=4)
    f.write(struct.pack("<I", len(data)) + data)
    f.flush()


def _recv(f):
    head = f.read(4)
    if len(head) < 4:
        return None
    n = struct.unpack("<I", head)[0]
    data = f.read(n)
    return pickle.loads(data) if len(data) == n else None


# ---------------------------------------------------------------- player side

class GLVis:
    """Same use as vis_window.VisWindow: alive, set_title(), close(), ms."""

    def __init__(self, root, host, frame, title, on_close, on_fail, on_error=None, offscreen=False):
        """offscreen: no window, the GPU visualizer drawn at set_size() and its pictures kept in .pix."""
        import launch
        self.root, self.host, self.frame = root, host, frame
        self.on_close, self.on_fail, self.on_error = on_close, on_fail, on_error or (lambda p, e: None)
        self.ms = 0.0
        self.width = 0
        self.alive = True
        self._title = title
        self._ver = None
        self._last = None
        self._msgs = queue.Queue()
        self.shots = []
        self.pix = None  # offscreen: (width, height, RGB bytes) of the last picture
        self._now = None
        self._cover = None
        self._now_at = 0.0
        self._size = None
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        self.proc = subprocess.Popen(launch.cmd("vis", *(["--offscreen"] if offscreen else [])), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, creationflags=flags)
        threading.Thread(target=self._read, daemon=True, name="vis-gl").start()
        self._send(("title", title))
        self._loop()

    def _send(self, msg):
        try:
            _send(self.proc.stdin, msg)
            return True
        except (OSError, ValueError):
            return False

    def _read(self):
        while True:
            try:
                m = _recv(self.proc.stdout)
            except Exception:
                m = None
            self._msgs.put(m if m is not None else ("gone",))
            if m is None:
                return

    def set_size(self, w, h):
        if (w, h) != self._size:
            self._size = (w, h)
            self._send(("size", w, h))

    def set_title(self, title):
        if title != self._title:
            self._title = title
            self._send(("title", title))

    def _cfg(self):
        v = self.host.vis
        if v is None:
            return None
        return {"order": [v.file], "on": {v.file: True}, "params": {v.file: dict(v.values)}}

    def _loop(self):
        if not self.alive:
            return
        if self._ver != self.host.version:
            self._ver = self.host.version
            self._send(("cfg", self.host.folder, self._cfg()))
        if time.monotonic() - self._now_at > 1.0 and self.host.now:
            self._now_at = time.monotonic()
            cover = self._cover
            try:
                n = self.host.now() or {}
                cover = n.get("cover")
                n = (str(n.get("track") or "") if n.get("on_air", True) else "", str(n.get("station") or ""))
            except Exception:
                n = self._now
            if n != self._now:
                self._now = n
                self._send(("now",) + tuple(n))
            if cover is not self._cover:  # a new picture: sent once
                self._cover = cover
                self._send(("cover", cover))
        f = self.frame()
        if f is not self._last:
            self._last = f
            if not self._send(("audio", f)):
                return self._gone()
        while not self._msgs.empty():
            m = self._msgs.get()
            if m[0] == "pix":
                self.pix = m[1:]
            elif m[0] == "ms":
                self.ms, self.width = m[1], m[2]
                if self.host.vis is not None:
                    self.host.vis.ms = m[1]
            elif m[0] == "error":
                p = self.host.find(m[1])
                if p is not None:
                    self.on_error(p, m[2])
            elif m[0] == "shot":
                self.shots.append(m[1])
            elif m[0] == "nogl":
                self.alive = False
                self.on_fail(m[1])
                return
            elif m[0] in ("closed", "gone"):
                return self._gone()
        self.root.after(int(1000 / FPS_SEND), self._loop)

    def _gone(self):
        if self.alive:
            self.alive = False
            self.on_close()

    def close(self):
        if not self.alive and self.proc.poll() is not None:
            return
        self.alive = False
        self._send(("quit",))
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()


# ---------------------------------------------------------------- window side

VERT = """#version 330 core
in vec2 position;
out vec2 uv;
void main() { uv = position * 0.5 + 0.5; gl_Position = vec4(position, 0.0, 1.0); }
"""
BLIT = """#version 330 core
in vec2 uv;
out vec4 colour;
uniform sampler2D pic;
void main() { colour = vec4(texture(pic, vec2(uv.x, 1.0 - uv.y)).rgb, 1.0); }
"""
HEAD = """#version 330 core
uniform vec3 iResolution;
uniform float iTime;
uniform float uLevel;
uniform float uBass;
uniform float uBeat;
uniform sampler2D uAudio;
float band(int i) { return texelFetch(uAudio, ivec2(clamp(i, 0, 31), 1), 0).r; }
float wave(float x) { return texture(uAudio, vec2(clamp(x, 0.0, 1.0), 0.25)).r; }
"""
TAIL = """
out vec4 rlx_colour;
void main() { vec4 c = vec4(0.0); mainImage(c, gl_FragCoord.xy); rlx_colour = vec4(c.rgb, 1.0); }
"""


def _shader_source(p):
    lines = []
    for k, sp in p.spec.items():
        if not isinstance(sp, str):
            lines.append(f"uniform float p_{k};")
    return HEAD + "\n".join(lines) + "\n#line 1\n" + p.mod.SHADER + TAIL


def _param_value(sp, v):
    if isinstance(sp, str):
        return 0.0  # text settings: not for shaders
    if isinstance(sp, bool):
        return 1.0 if v else 0.0
    if isinstance(sp, list):
        return float(sp.index(v)) if v in sp else 0.0
    return float(v)


def _player_icon(win, pyglet):
    """The player's icon on the window and the taskbar (else the exe icon shows)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
    try:
        win.set_icon(*[pyglet.image.load(os.path.join(d, f"client-{n}.png")) for n in (16, 32, 48, 64, 256)])
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ui_common
            ui_common.win_seticon_hwnd(win._hwnd, os.path.join(d, "client.ico"))
        except Exception:
            pass


def window_main(offscreen=False):
    out = sys.stdout.buffer
    inp = sys.stdin.buffer
    lock = threading.Lock()

    def say(msg):
        with lock:
            try:
                _send(out, msg)
            except (OSError, ValueError):
                pass

    try:
        import ctypes

        import numpy as np
        if os.environ.get("RADIO_LXST_NO_GL"):  # tests, or a PC where OpenGL misbehaves
            raise RuntimeError("turned off by RADIO_LXST_NO_GL")
        import pyglet
        pyglet.options["shadow_window"] = False
        from pyglet import gl
        from pyglet.graphics.shader import Shader, ShaderException, ShaderProgram
        cfg = gl.Config(double_buffer=True, major_version=3, minor_version=3)
        if offscreen:  # draws into a picture for the player's display, no window shown
            win = pyglet.window.Window(64, 64, visible=False, vsync=False, config=cfg)
        else:
            win = pyglet.window.Window(960, 540, caption="radio-lxst visualizer", resizable=True, vsync=True, config=cfg)
    except Exception as e:
        say(("nogl", f"{type(e).__name__}: {e}"[:200]))
        return 3
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import plugins
    if not offscreen:
        _player_icon(win, pyglet)

    state = {"frame": None, "full": False, "click": 0.0, "cap": CAP_START, "adjust": time.monotonic() + 1.5,
             "ms": 0.0, "report": 0.0, "prog": None, "prog_mod": None, "vl": None, "tex": None, "tex_size": None,
             "img": None, "quit": False, "size": None, "fbo": None, "fbo_tex": None, "fbo_size": None}
    host = plugins.Host("", "player", 48000, log=lambda m: None)
    plugins.VIS_BUDGET_MS = 1e9
    host.now = None
    orig_off = host._off

    def off(p, why):
        orig_off(p, why)
        say(("error", p.file, why))
    host._off = off
    msgs = queue.Queue()

    def reader():
        while True:
            try:
                m = _recv(inp)
            except Exception:
                m = None
            if m is None:
                msgs.put(("quit",))
                return
            if m[0] == "audio":
                state["frame"] = m[1]
            else:
                msgs.put(m)
    threading.Thread(target=reader, daemon=True).start()

    def gen_tex(fmt_in, w, h, fmt, typ):
        tid = gl.GLuint()
        gl.glGenTextures(1, ctypes.byref(tid))
        gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
        for k, v in ((gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR), (gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR),
                     (gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE), (gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)):
            gl.glTexParameteri(gl.GL_TEXTURE_2D, k, v)
        gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, fmt_in, w, h, 0, fmt, typ, None)
        return tid

    def quad(prog):
        return prog.vertex_list(4, gl.GL_TRIANGLE_STRIP, position=("f", (-1, -1, 1, -1, -1, 1, 1, 1)))

    blit = ShaderProgram(Shader(VERT, "vertex"), Shader(BLIT, "fragment"))
    blit_vl = quad(blit)
    audio_tex = gen_tex(gl.GL_R32F, 512, 2, gl.GL_RED, gl.GL_FLOAT)
    audio_buf = np.zeros((2, 512), np.float32)

    def apply(m):
        if m[0] == "quit":
            state["quit"] = True
            pyglet.app.exit()
        elif m[0] == "title":
            win.set_caption(m[1])
        elif m[0] == "full":
            if state["full"] != m[1]:
                toggle()
        elif m[0] == "now":
            host.audio.track, host.audio.station = m[1], m[2]
        elif m[0] == "cover":
            host.audio.cover = m[1]
        elif m[0] == "size":
            state["size"] = (max(16, int(m[1])), max(9, int(m[2])))
        elif m[0] == "shot":  # tests: the next picture into a PNG
            state["shot"] = m[1]
        elif m[0] == "cfg":
            if m[2] is None:
                return
            s = {"plugins": m[2]}
            if host.folder != m[1]:
                host.open(m[1], s)
            else:
                host.configure(s)

    def gpu_prog(p):
        if state["prog_mod"] is p.mod:
            return state["prog"]
        state["prog_mod"] = p.mod
        state["prog"] = state["vl"] = None
        try:
            prog = ShaderProgram(Shader(VERT, "vertex"), Shader(_shader_source(p), "fragment"))
        except (Exception, ShaderException) as e:  # pyglet's ShaderException is not an Exception
            msg = [x.strip() for x in str(e).splitlines() if x.strip().startswith("ERROR")]
            off(p, ("shader: " + (" ".join(msg) or str(e).strip()))[:200])
            return None
        state["prog"], state["vl"] = prog, quad(prog)
        return prog

    def set_u(prog, name, v):
        if name in prog.uniforms:
            prog[name] = v

    def draw_shader(p, fw, fh):
        prog = gpu_prog(p)
        if prog is None:
            return False
        a = host.audio.update(state["frame"])
        audio_buf[0] = a.wave
        audio_buf[1, :32] = a.bands
        gl.glActiveTexture(gl.GL_TEXTURE1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, audio_tex)
        gl.glTexSubImage2D(gl.GL_TEXTURE_2D, 0, 0, 0, 512, 2, gl.GL_RED, gl.GL_FLOAT,
                           audio_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_float)))
        prog.use()
        set_u(prog, "iResolution", (float(fw), float(fh), 1.0))
        set_u(prog, "iTime", float(a.t))
        set_u(prog, "uLevel", float(a.level))
        set_u(prog, "uBass", float(a.bass))
        set_u(prog, "uBeat", 1.0 if a.beat else 0.0)
        set_u(prog, "uAudio", 1)
        for k, sp in p.spec.items():
            set_u(prog, "p_" + k, _param_value(sp, p.values.get(k)))
        state["vl"].draw(gl.GL_TRIANGLE_STRIP)
        prog.stop()
        gl.glActiveTexture(gl.GL_TEXTURE0)
        return True

    def offscreen_tick(dt):
        """Display picture: the GPU visualizer into a framebuffer of the display's size, read back, sent."""
        while not msgs.empty():
            apply(msgs.get())
        p = host.vis
        if state["quit"] or state["size"] is None or p is None or p.mod is None or not p.gpu:
            return
        w, h = state["size"]
        win.switch_to()
        if state["fbo_size"] != (w, h):
            if state["fbo"] is not None:
                gl.glDeleteFramebuffers(1, ctypes.byref(state["fbo"]))
                gl.glDeleteTextures(1, ctypes.byref(state["fbo_tex"]))
            gl.glActiveTexture(gl.GL_TEXTURE0)
            state["fbo_tex"] = gen_tex(gl.GL_RGB8, w, h, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
            fbo = gl.GLuint()
            gl.glGenFramebuffers(1, ctypes.byref(fbo))
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, fbo)
            gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, state["fbo_tex"], 0)
            state["fbo"], state["fbo_size"] = fbo, (w, h)
            state["readback"] = np.zeros((h, w, 3), np.uint8)
        t0 = time.perf_counter()
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, state["fbo"])
        gl.glViewport(0, 0, w, h)
        gl.glClearColor(0, 0, 0, 1)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        if draw_shader(p, w, h):
            buf = state["readback"]
            gl.glPixelStorei(gl.GL_PACK_ALIGNMENT, 1)
            gl.glReadPixels(0, 0, w, h, gl.GL_RGB, gl.GL_UNSIGNED_BYTE, buf.ctypes.data_as(ctypes.POINTER(ctypes.c_ubyte)))
            say(("pix", w, h, buf[::-1].tobytes()))
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, 0)
        ms = (time.perf_counter() - t0) * 1000
        state["ms"] = ms if state["ms"] == 0 else state["ms"] * 0.9 + ms * 0.1
        now = time.monotonic()
        if now >= state["report"]:
            say(("ms", round(state["ms"], 2), w))
            state["report"] = now + 1

    @win.event
    def on_draw():
        if offscreen:
            return
        while not msgs.empty():
            apply(msgs.get())
        if state["quit"]:
            return
        gl.glViewport(0, 0, *win.get_framebuffer_size())
        gl.glClearColor(0, 0, 0, 1)
        win.clear()
        p = host.vis
        if p is None or p.mod is None:
            return
        t0 = time.perf_counter()
        fw, fh = win.get_framebuffer_size()
        if isinstance(getattr(p.mod, "SHADER", None), str):
            if not draw_shader(p, fw, fh):
                return
            width = fw
        else:
            rw = int(min(fw, state["cap"]))
            rh = max(9, round(rw * fh / max(1, fw)))
            rw = max(16, rw)
            if state["img"] is None or state["img"].shape[:2] != (rh, rw):
                state["img"] = np.zeros((rh, rw, 3), np.uint8)
            img = state["img"]
            if not host.draw(img, state["frame"]):
                return
            if state["tex_size"] != (rw, rh):
                if state["tex"] is not None:
                    gl.glDeleteTextures(1, ctypes.byref(state["tex"]))
                gl.glActiveTexture(gl.GL_TEXTURE0)
                state["tex"] = gen_tex(gl.GL_RGB8, rw, rh, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
                state["tex_size"] = (rw, rh)
            gl.glActiveTexture(gl.GL_TEXTURE0)
            gl.glBindTexture(gl.GL_TEXTURE_2D, state["tex"])
            gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
            gl.glTexSubImage2D(gl.GL_TEXTURE_2D, 0, 0, 0, rw, rh, gl.GL_RGB, gl.GL_UNSIGNED_BYTE,
                               np.ascontiguousarray(img).ctypes.data_as(ctypes.POINTER(ctypes.c_ubyte)))
            blit.use()
            blit["pic"] = 0
            blit_vl.draw(gl.GL_TRIANGLE_STRIP)
            blit.stop()
            width = rw
        ms = (time.perf_counter() - t0) * 1000
        state["long"] = state.get("long", 0) + 1 if ms > 150 else 0
        if ms <= 150 or state["long"] > 5:  # a long picture alone = the plugin set up for a new size, not its speed
            state["ms"] = ms if state["ms"] == 0 else state["ms"] * 0.9 + ms * 0.1
        now = time.monotonic()
        if now >= state["adjust"] and not isinstance(getattr(p.mod, "SHADER", None), str):
            cap = state["cap"]  # slow picture: draw smaller; quick: bigger, up to the window
            if state["ms"] > SLOW_MS and cap > CAP_MIN:
                state["cap"] = max(CAP_MIN, int(cap * (0.6 if state["ms"] > 2 * SLOW_MS else 0.8)) // 32 * 32)
                state["ms"] = 0.0
            elif state["ms"] < FAST_MS and cap < min(fw, CAP_MAX):
                state["cap"] = min(CAP_MAX, int(cap * 1.25) // 32 * 32)
            state["adjust"] = now + 1.5
            plugins.VIS_BUDGET_MS = 40 if state["cap"] <= CAP_MIN else 1e9  # too slow only when already at the smallest
        if state.get("shot"):
            path, state["shot"] = state["shot"], None
            pyglet.image.get_buffer_manager().get_color_buffer().save(path)
            say(("shot", path))
        if now >= state["report"] and state["ms"] > 0:  # 0 = measure just restarted for a new size
            say(("ms", round(state["ms"], 2), width))
            state["report"] = now + 1

    def toggle():
        state["full"] = not state["full"]
        win.set_fullscreen(state["full"])

    @win.event
    def on_key_press(sym, mods):
        k = pyglet.window.key
        if sym in (k.F11, k.ENTER, k.RETURN):
            toggle()
        elif sym == k.ESCAPE:
            if state["full"]:
                toggle()
            return pyglet.event.EVENT_HANDLED

    @win.event
    def on_mouse_press(x, y, button, mods):
        now = time.monotonic()
        if now - state["click"] < 0.35:
            toggle()
            state["click"] = 0.0
        else:
            state["click"] = now

    @win.event
    def on_close():
        say(("closed",))
        pyglet.app.exit()

    if offscreen:
        pyglet.clock.schedule_interval(offscreen_tick, 1 / 25)
    else:
        pyglet.clock.schedule_interval(lambda dt: None, 1 / 60)  # keeps on_draw going
    pyglet.app.run()
    return 0


def main():
    code = window_main(offscreen="--offscreen" in sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the stdin reader thread must not hold the exit


if __name__ == "__main__":
    sys.exit(main())
