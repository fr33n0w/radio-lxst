# Web MONITOR: what goes on air, as Ogg Opus for the browsers of the web control page.
# The send loop only hands over each frame; the encoders run in their own thread, only while a browser listens.

import queue
import random
import struct
import threading
import time
from collections import deque

import radio_lxst as rl

# quality -> (label, caller profile it sounds like): the Opus profile a player of that quality gets
QUALITIES = {"HQ": ("High (HQ, SHQ)", 0x50), "MQ": ("Medium (MQ)", 0x40), "LBW": ("Low (LBW)", 0x30),
             "VLBW": ("Minimum (VLBW, ULBW)", 0x20)}
DEFAULT_QUALITY = "HQ"
BACKLOG_S = 2.0      # a browser starts with the last seconds: it plays at once
MAX_STREAMS = 4      # browsers listening at the same time
QUEUE_MAX = 400      # packets waiting for a slow browser (24 s), then it misses some
IDLE_S = 10          # the encoder thread stops this long after the last browser left
# browsers start playing after about 32 KB: at a low quality that took up to 30 s.
# Every packet padded to this size (80 kbit/s) starts them in 1-2 s; the sound stays the quality's.
MIN_PACKET = 600
STUCK_S = 10        # a browser that took nothing for this long gives its place to a new one


def make_encoder(quality):
    enc = rl.RadioOpus(profile=rl.PROFILE_MAP[QUALITIES[quality][1]])
    enc.source = rl._Src()  # as the station's: 48 kHz stereo frames
    return enc


def _crc_table():
    t = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else (r << 1)
        t.append(r & 0xFFFFFFFF)
    return t


_CRC = _crc_table()


def _ogg_crc(data):
    c = 0
    for b in data:
        c = ((c << 8) ^ _CRC[((c >> 24) ^ b) & 0xFF]) & 0xFFFFFFFF
    return c


def opus_samples(packet):
    """Length of an Opus packet in 48 kHz samples, from its TOC byte."""
    if not packet:
        return 0
    toc = packet[0]
    cfg = toc >> 3
    if cfg < 12:
        tenths = (100, 200, 400, 600)[cfg % 4]
    elif cfg < 16:
        tenths = (100, 200)[cfg % 2]
    else:
        tenths = (25, 50, 100, 200)[cfg % 4]
    code = toc & 3
    count = 1 if code == 0 else 2 if code < 3 else (packet[1] & 0x3F if len(packet) > 1 else 0)
    return tenths * 48 * count // 10


def pad_packet(packet, extra):
    """The same Opus packet about `extra` bytes longer: padding the decoder skips (RFC 6716 3.2.5)."""
    if not packet or extra < 4:
        return packet
    toc, code = packet[0], packet[0] & 3
    if code == 3:
        if len(packet) < 2 or packet[1] & 0x40:
            return packet
        head, rest = bytes([toc, packet[1] | 0x40]), packet[2:]
    elif code == 0:
        head, rest = bytes([toc | 3, 0x41]), packet[1:]
    elif code == 1:
        head, rest = bytes([toc | 3, 0x42]), packet[1:]
    else:  # two frames of different sizes: the length of the first stays in front, as in code 3 VBR
        head, rest = bytes([toc | 3, 0xC2]), packet[1:]
    pad = extra - 3 - extra // 254
    lengths = bytes([255] * (pad // 254) + [pad % 254])
    return head + lengths + rest + bytes(pad)


class OggWriter:
    """One logical Ogg stream: headers first, then one packet per page."""

    def __init__(self):
        self.serial = random.getrandbits(32)
        self.seq = 0
        self.granule = 0

    def _page(self, packet, flags, granule):
        lacing = [255] * (len(packet) // 255) + [len(packet) % 255]
        head = struct.pack("<4sBBqIIIB", b"OggS", 0, flags, granule, self.serial, self.seq, 0, len(lacing))
        page = bytearray(head + bytes(lacing) + packet)
        struct.pack_into("<I", page, 22, _ogg_crc(bytes(page)))
        self.seq += 1
        return bytes(page)

    def headers(self):
        head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, 0, 48000, 0, 0)
        vendor = b"radio-lxst"
        tags = b"OpusTags" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 0)
        return self._page(head, 0x02, 0) + self._page(tags, 0x00, 0)

    def audio(self, packet):
        self.granule += opus_samples(packet)
        return self._page(packet, 0x00, self.granule)


class _Line:
    """One quality in use: its encoder, the last seconds, the samples encoded since it started."""

    def __init__(self, quality):
        self.enc = make_encoder(quality)
        self.backlog = deque()
        self.backlog_samples = 0
        self.total = 0
        self.bytes = deque()  # (time, size) of the last seconds: kbit/s
        self.since = time.monotonic()


class Stream:
    def __init__(self, page, quality):
        self.page, self.quality = page, quality
        self.q = queue.Queue(maxsize=QUEUE_MAX)
        self.base = 0  # samples of its quality before its first packet: its currentTime 0
        self.open = True
        self.sent = time.monotonic()  # last write to the browser: a stuck one stops counting


class WebMonitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.frames = queue.Queue(maxsize=50)
        self.lines = {}     # quality -> _Line
        self.streams = []
        self.thread = None
        self.on = False     # read by the send loop: frames only while someone listens

    def push(self, frame):
        """From the send loop: a copy of the frame on air, never waits."""
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            pass

    def open(self, page, quality):
        """A browser starts listening; the same page asking again ends its older stream. None when full."""
        quality = quality if quality in QUALITIES else DEFAULT_QUALITY
        page = str(page or "")[:32]
        with self.lock:
            for s in [s for s in self.streams if page and s.page == page]:
                self._close(s)
            now = time.monotonic()
            for st in [st for st in self.streams if now - st.sent > STUCK_S]:
                self._close(st)  # a phone gone off the network: its write hangs, its place is free
            if len(self.streams) >= MAX_STREAMS:
                return None
            s = Stream(page, quality)
            line = self.lines.get(quality)
            if line is None:
                line = self.lines[quality] = _Line(quality)
            for p in line.backlog:
                s.q.put_nowait(p)
            s.base = line.total - line.backlog_samples
            self.streams.append(s)
            self.on = True
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="web-monitor", daemon=True)
                self.thread.start()
        return s

    def _close(self, s):
        s.open = False
        if s in self.streams:
            self.streams.remove(s)
        try:
            s.q.put_nowait(None)
        except queue.Full:
            pass

    def close(self, s):
        with self.lock:
            self._close(s)

    def chunks(self, s):
        """Ogg bytes for one browser until it goes away or the stream is replaced."""
        ogg = OggWriter()
        try:
            yield ogg.headers()
            while s.open:
                try:
                    p = s.q.get(timeout=5)
                except queue.Empty:
                    yield b""  # the server writes nothing; lets a gone browser be noticed
                    continue
                if p is None:
                    break
                if len(p) < MIN_PACKET:
                    p = pad_packet(p, MIN_PACKET - len(p))
                yield ogg.audio(p)
        finally:
            self.close(s)

    def info(self, page):
        """For the page's state: where its stream started and how far the station is now (samples), kbit/s."""
        with self.lock:
            s = next((s for s in self.streams if s.page == page), None)
            if s is None:
                return None
            line = self.lines.get(s.quality)
            if line is None:
                return None
            now = time.monotonic()
            while line.bytes and now - line.bytes[0][0] > 5:
                line.bytes.popleft()
            span = min(5.0, now - line.since)
            kbps = sum(b for _, b in line.bytes) * 8 / span / 1000 if line.bytes and span > 0.5 else 0.0
            return {"t": line.total, "base": s.base, "q": s.quality, "kbps": round(kbps, 1), "n": len(self.streams)}

    def _run(self):
        idle = None
        while True:
            try:
                frame = self.frames.get(timeout=1)
            except queue.Empty:
                frame = None
            with self.lock:
                if not self.streams:
                    idle = idle or time.monotonic()
                    if time.monotonic() - idle > IDLE_S:
                        self.on = False
                        self.lines.clear()
                        self.thread = None
                        return
                    continue
                idle = None
                used = {s.quality for s in self.streams}
                for q in [q for q in self.lines if q not in used]:
                    del self.lines[q]
                lines = {q: self.lines[q] for q in used if q in self.lines}
            if frame is None:
                continue
            for quality, line in lines.items():
                try:
                    p = bytes(line.enc.encode(frame))
                except Exception:
                    continue
                n = opus_samples(p)
                if not n:
                    continue
                with self.lock:
                    line.backlog.append(p)
                    line.backlog_samples += n
                    line.total += n
                    line.bytes.append((time.monotonic(), len(p)))
                    while line.backlog_samples > BACKLOG_S * 48000 and len(line.backlog) > 1:
                        line.backlog_samples -= opus_samples(line.backlog.popleft())
                    for s in self.streams:
                        if s.quality == quality:
                            try:
                                s.q.put_nowait(p)
                            except queue.Full:
                                pass
