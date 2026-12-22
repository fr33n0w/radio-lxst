"""Pictures made by the art plugin, kept as real ones: Keep (a PNG in storage/covers/kept), use as logo, default
cover or folder cover (the old picture goes to storage/covers/backup first), Restore puts a backup back."""
import json
import os
import re
import shutil
import subprocess
import time

import numpy as np

import covers

NAME_RE = re.compile(r"^[\w .()+\-]{1,120}\.png$")


def _slug(t, n=32):
    return re.sub(r"[^\w\-]+", "_", str(t or "")).strip("_")[:n] or "x"


def save_png(img, path):
    """uint8 (h, w, 3) -> PNG file, by ffmpeg."""
    h, w = img.shape[:2]
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                        "-s", f"{w}x{h}", "-i", "-", "-frames:v", "1", path],
                       input=np.ascontiguousarray(img, np.uint8).tobytes(), capture_output=True, timeout=20,
                       creationflags=covers.NO_WINDOW)
    if r.returncode or not os.path.isfile(path):
        raise OSError((r.stderr or b"").decode("utf-8", "replace").strip()[:200] or "ffmpeg could not write it")


def _free(d, stem):
    """stem.png, or stem-2.png ... when taken (two in the same second)."""
    fn, i = stem + ".png", 2
    while os.path.exists(os.path.join(d, fn)):
        fn, i = f"{stem}-{i}.png", i + 1
    return fn


class Studio:
    def __init__(self, radio):
        self.r = radio
        self.kept_dir = os.path.join(radio.storage, "covers", "kept")
        self.backup_dir = os.path.join(radio.storage, "covers", "backup")

    # what the art plugin draws now
    def now(self):
        """(logo name, cover info) of the station now, as covers.Covers passes them."""
        r = self.r
        src = r.shown_source
        track = getattr(src, "now_path", None) if src and r.on_air and getattr(src, "folder", None) else None
        info = None
        if track:
            hidden = bool(r.hide_titles)
            folder = os.path.basename(os.path.dirname(track))
            info = {"station": r.name, "folder": folder,
                    "title": "" if hidden else os.path.splitext(os.path.basename(track))[0],
                    "path": "" if hidden else track, "id": os.path.splitext(os.path.basename(track))[0]}
        return r.name or "radio-lxst", info

    def keep(self, what, key=None, values=None):
        """Draws logo or cover now (big) with the art plugin on, or the one named (on or off: the one in the
        settings window), and keeps it: the file name. values: settings of the preview, not applied yet."""
        import plugins
        h = self.r.plugins
        p = h.find(key) if key else h.art_p
        if p is None or p.kind != "art" or p.mod is None:
            raise ValueError(f"{key}: not an art plugin" if key else "turn an art plugin on first")
        name, info = self.now()
        if what == "cover" and info is None:
            info = {"station": name, "title": "Artist - Title", "folder": "Music", "path": ""}  # as the preview
        if not callable(getattr(p.mod, what, None)):
            raise ValueError(f"{p.name} draws no {what}")
        try:
            a = h._art_call(p, what, name if what == "logo" else info, covers.HD_PX, h.art_both(p, values))
        except BaseException as e:
            raise ValueError(plugins._short(e, p.path)) from None
        if a is None:
            raise ValueError(f"{p.name} draws no {what} now (see its Draw setting)")
        label = name if what == "logo" else (info.get("title") or info.get("folder"))
        vals = h.draft(p, values)
        seed = vals.get("seed")
        fn = f"{what}_{_slug(label)}_{_slug(vals.get('style', ''), 12)}" + \
             (f"_s{int(seed)}" if isinstance(seed, (int, float)) else "") + time.strftime("_%Y%m%d-%H%M%S")
        os.makedirs(self.kept_dir, exist_ok=True)
        fn = _free(self.kept_dir, fn)
        save_png((a * 255 + 0.5).astype(np.uint8), os.path.join(self.kept_dir, fn))
        return fn

    # lists
    def _list(self, d):
        try:
            files = [e for e in os.scandir(d) if e.is_file() and e.name.lower().endswith(".png")]
        except OSError:
            return []
        return [e.name for e in sorted(files, key=lambda e: e.stat().st_mtime, reverse=True)]

    def kept(self):
        return self._list(self.kept_dir)

    def backups(self):
        return self._list(self.backup_dir)

    def path(self, kind, name):
        """A kept or backup file by name; None for anything else (no paths from outside)."""
        if not isinstance(name, str) or not NAME_RE.match(name) or name in (".", ".."):
            return None
        p = os.path.join(self.kept_dir if kind == "kept" else self.backup_dir, name)
        return p if os.path.isfile(p) else None

    def pick(self, kind, key):
        """Number in the list (1 = newest) or file name -> file name."""
        names = self.kept() if kind == "kept" else self.backups()
        if str(key).isdigit() and 1 <= int(key) <= len(names):
            return names[int(key) - 1]
        if key in names:
            return key
        raise ValueError(f"no {kind} picture {key} ({len(names)} in the list)")

    def delete(self, name):
        os.remove(self.path("kept", name))

    # backup and use
    def _index(self, add=None, drop=None):
        """backup.json: file -> [what, folder] (folder names may hold any character, file names not)."""
        p = os.path.join(self.backup_dir, "backup.json")
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        if add or drop:
            d.update(add or {})
            d.pop(drop, None)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        return d

    def _backup(self, src, what, folder=""):
        """The picture about to be replaced: a PNG copy in backup, remembered with what it was."""
        if not src or not os.path.isfile(src):
            return None
        os.makedirs(self.backup_dir, exist_ok=True)
        ext = os.path.splitext(src)[1].lower()
        fn = _free(self.backup_dir, f"{what}_{_slug(folder, 40) + '_' if folder else ''}{time.strftime('%Y%m%d-%H%M%S')}")
        if ext == ".png":
            shutil.copy(src, os.path.join(self.backup_dir, fn))  # dated now: the list goes by date
        else:  # kept as PNG: the list and the web page show only PNG
            frames = covers.load(src, covers.HD_PX, "fit")
            if not frames:
                return None
            save_png((frames[0][0] * 255 + 0.5).astype(np.uint8), os.path.join(self.backup_dir, fn))
        self._index(add={fn: [what, folder]})
        return fn

    def folder_cover(self, folder):
        d = os.path.join(self.r.storage, "covers", "folders")
        for ext in covers.IMAGE_EXT:
            p = os.path.join(d, folder + ext)
            if os.path.isfile(p):
                return p
        return None

    def on_air_folder(self):
        _, info = self.now()
        if info is None:
            raise ValueError("no track of a folder on air")
        return info["folder"]

    def set_folder_cover(self, src, folder):
        """src becomes covers/folders/<folder>.png; the old one is backed up first. The backup name."""
        old = self.folder_cover(folder)
        b = self._backup(old, "folder", folder)
        if old:
            os.remove(old)
        d = os.path.join(self.r.storage, "covers", "folders")
        os.makedirs(d, exist_ok=True)
        shutil.copy(src, os.path.join(d, folder + ".png"))
        return b

    def backup_logo(self, which):
        """Before a new logo / default cover: the one in use now goes to backup. The backup name or None."""
        cur = self.r.logo_path if which == "logo" else self.r.default_cover
        return self._backup(cur, which)

    def backup_target(self, name):
        """('logo' | 'default' | 'folder', folder name or '')."""
        t = self._index().get(name)
        if not t:
            raise ValueError(f"{name}: not a backup made here")
        return t[0], t[1]

    def forget_backup(self, name):
        self._index(drop=name)
