"""Copy the hidden game's picture to shared memory while UE shows a game panel.

Started by controls.py on the private Gamescope display. UE sends UP01 to UDP
28025 while the character sheet, a book or the objectives are open; otherwise
nothing is captured. /dev/shm/ashen-ui-<session>: 64-byte header <4sIIIIIII>
(UF01, width, height, stride, frame number, buffer, milliseconds, blank), then
<4sii> (WN01, x, y): where that window lies on the screen, for the pointer in
controls.py; then two BGRX buffers. The frame number grows by one per frame.

Wine keeps the mouse inside the game with a second, InputOnly window of the same
size. It has no picture: reading it is the BadMatch (8,73) (8,142) that left the
panel empty after the mouse had been captured. Only InputOutput windows count.
RB_UI_WINDOW=0 brings the old choice back.
"""
import ctypes as C
import mmap
import os
import signal
import socket
import struct
import time
from pathlib import Path

HEADER = struct.Struct("<4s7I")
WANT = struct.Struct("<4sI")
PLACE = struct.Struct("<4sii")
PLACE_AT = 32
INPUT_OUTPUT, VIEWABLE = 1, 2
PORT = 28025
RATE = 30


class XImage(C.Structure):
    _fields_ = [("width", C.c_int), ("height", C.c_int), ("xoffset", C.c_int), ("format", C.c_int),
                ("data", C.c_void_p), ("byte_order", C.c_int), ("unit", C.c_int), ("bit_order", C.c_int),
                ("pad", C.c_int), ("depth", C.c_int), ("stride", C.c_int), ("bits", C.c_int)]


class Attributes(C.Structure):
    _fields_ = [("x", C.c_int), ("y", C.c_int), ("width", C.c_int), ("height", C.c_int),
                ("border", C.c_int), ("depth", C.c_int), ("visual", C.c_void_p), ("root", C.c_ulong),
                ("cls", C.c_int), ("bit_gravity", C.c_int), ("win_gravity", C.c_int),
                ("backing", C.c_int), ("planes", C.c_ulong), ("pixel", C.c_ulong),
                ("save_under", C.c_int), ("colormap", C.c_ulong), ("installed", C.c_int),
                ("map_state", C.c_int), ("rest", C.c_char * 64)]


class Error(C.Structure):
    _fields_ = [("type", C.c_int), ("display", C.c_void_p), ("resource", C.c_ulong), ("serial", C.c_ulong),
                ("code", C.c_ubyte), ("request", C.c_ubyte), ("minor", C.c_ubyte)]


class Screen:
    def __init__(self):
        display = os.environ["DISPLAY"]
        if display.split(".")[0] == os.environ["RB_DESKTOP"].split(".")[0]:
            raise RuntimeError("Expected an isolated Gamescope display")
        x = self.x = C.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = x.XGetImage.restype = C.c_void_p
        x.XDefaultRootWindow.restype = C.c_ulong
        x.XDefaultRootWindow.argtypes = [C.c_void_p]
        x.XGetImage.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_ulong, C.c_int]
        x.XGetWindowAttributes.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(Attributes)]
        x.XQueryTree.argtypes = [C.c_void_p, C.c_ulong] + [C.c_void_p] * 4
        x.XFree.argtypes = [C.c_void_p]
        x.XMapRaised.argtypes = x.XFreePixmap.argtypes = [C.c_void_p, C.c_ulong]
        x.XSync.argtypes = [C.c_void_p, C.c_int]
        x.XCloseDisplay.argtypes = [C.c_void_p]
        try:
            self.composite = C.CDLL("libXcomposite.so.1")
            self.composite.XCompositeNameWindowPixmap.restype = C.c_ulong
            self.composite.XCompositeNameWindowPixmap.argtypes = [C.c_void_p, C.c_ulong]
        except OSError:
            self.composite = None
        # A window that closes during a grab must not end the process.
        self.errors, self.failures = [], 0
        self.handler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(Error))(self.note)
        x.XSetErrorHandler(self.handler)
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Cannot open Gamescope display")
        self.root = x.XDefaultRootWindow(self.display)
        self.window = None
        self.strict = os.environ.get("RB_UI_WINDOW") != "0"
        self.seen = []        # (id, width, height, map state, class, x, y), bottom first
        self.candidates = []  # the same, those worth reading, best first
        self.good = None      # the window that gave the last picture

    def note(self, _, error):
        self.failures += 1
        self.errors = self.errors[-3:] + [(error.contents.code, error.contents.request)]
        return 0

    def recover(self):
        """No picture for a while: show the game's window again or connect anew."""
        hidden = next((w for w in self.seen if w[0] == self.good and w[3] != VIEWABLE), None)
        if hidden:
            self.x.XMapRaised(self.display, hidden[0])
            self.x.XSync(self.display, 0)
            return
        display = self.x.XOpenDisplay(None)
        if display:
            self.x.XCloseDisplay(self.display)
            self.display, self.window = display, None
            self.root = self.x.XDefaultRootWindow(display)

    def state(self):
        rows = " ".join(f"{w[1]}x{w[2]}:{w[3]}{'' if w[4] == INPUT_OUTPUT else 'i'}"
                        for w in self.seen if w[1] * w[2] > 10000)
        return f"window {bool(self.window)} seen [{rows}] errors {self.errors}"

    def find(self):
        """Visible windows with a picture: the last good one, then the largest, then the topmost."""
        root, parent, count = C.c_ulong(), C.c_ulong(), C.c_uint()
        children = C.POINTER(C.c_ulong)()
        self.window, self.seen, self.candidates = None, [], []
        if not self.x.XQueryTree(self.display, self.root, C.byref(root), C.byref(parent),
                                 C.byref(children), C.byref(count)):
            return
        for i in range(count.value):
            a = Attributes()
            if not self.x.XGetWindowAttributes(self.display, children[i], C.byref(a)):
                continue
            self.seen.append((children[i], a.width, a.height, a.map_state, a.cls, a.x + a.border, a.y + a.border))
        if children:
            self.x.XFree(children)
        usable = [(w[1] * w[2], i, w) for i, w in enumerate(self.seen)
                  if w[3] == VIEWABLE and w[1] * w[2] > 320 * 200 and (w[4] == INPUT_OUTPUT or not self.strict)]
        if self.strict:
            usable.sort(key=lambda row: (row[2][0] == self.good, row[0], row[1]), reverse=True)
        else:
            usable = sorted(usable, key=lambda row: -row[0])[:1]
        self.candidates = [row[2] for row in usable]
        self.window = self.candidates[0] if usable else None

    def grab(self):
        """A picture of the first window that gives one; a black one only if all are black."""
        spare = None
        for row in self.candidates:
            image = self.read(*row[:3])
            if not image:
                continue
            if len(self.candidates) > 1 and dark(image.contents):
                if spare:
                    self.free(image)
                else:
                    spare = (row, image)
                continue
            if spare:
                self.free(spare[1])
            self.window, self.good = row, row[0]
            return image
        if not spare:
            return None
        self.window = spare[0]
        return spare[1]

    def read(self, window, width, height):
        image = self.x.XGetImage(self.display, window, 0, 0, width, height, 0xFFFFFFFF, 2)
        if not image and self.composite:
            # The compositor's own copy does not depend on what covers the window
            # or on a part of it lying outside the screen.
            count = self.failures
            pixmap = self.composite.XCompositeNameWindowPixmap(self.display, window)
            self.x.XSync(self.display, 0)
            if self.failures == count:
                image = self.x.XGetImage(self.display, pixmap, 0, 0, width, height, 0xFFFFFFFF, 2)
                self.x.XFreePixmap(self.display, pixmap)
        if not image:
            return None
        return C.cast(image, C.POINTER(XImage))

    def free(self, image):
        self.x.XFree(image.contents.data)
        self.x.XFree(image)


def dark(image):
    """Sampled on a coarse grid: an all-black picture means a failed capture."""
    size = image.stride * image.height
    pixels = memoryview((C.c_char * size).from_address(image.data)).cast("B")
    return not any(pixels[0:size:4099 * 4]) and not any(pixels[1:size:4099 * 4])


class Shared:
    def __init__(self, path):
        self.path, self.map, self.size, self.number = path, None, 0, 0
        self.path.unlink(missing_ok=True)

    def write(self, image, x=0, y=0):
        size = image.stride * image.height
        if image.bits != 32 or not 0 < size <= 64 << 20:
            return
        if size != self.size:
            self.close()
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.ftruncate(fd, 64 + size * 2)
                self.map = mmap.mmap(fd, 64 + size * 2)
            finally:
                os.close(fd)
            self.size = size
        self.number += 1
        index = self.number & 1
        at = 64 + index * size
        pixels = (C.c_char * size).from_address(image.data)
        self.map[at:at + size] = memoryview(pixels).cast("B")
        blank = dark(image)
        self.map[PLACE_AT:PLACE_AT + PLACE.size] = PLACE.pack(b"WN01", x, y)
        self.map[:HEADER.size] = HEADER.pack(b"UF01", image.width, image.height, image.stride, self.number,
                                             index, time.monotonic_ns() // 1000000 & 0xFFFFFFFF, blank)

    def close(self):
        if self.map:
            self.map.close()
        self.map, self.size = None, 0
        self.path.unlink(missing_ok=True)


def main():
    C.CDLL(None).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG: end with the recorder
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    shared = Shared(Path("/dev/shm") / ("ashen-ui-" + Path(os.environ["RB_SESSION"]).name))
    want = following = 0.0
    reported = wanted = False
    failed = None
    lost = 0.0
    lines = 0
    trace = os.environ.get("RB_UI_LOG") != "0"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", PORT))
        # The port admits one game at a time, so any other file is a leftover.
        for old in Path("/dev/shm").glob("ashen-ui-*"):
            old.unlink(missing_ok=True)
        screen = Screen()
        try:
            while True:
                now = time.monotonic()
                sock.settimeout(max(0.001, following - now) if now < want else 1.0)
                try:
                    while True:
                        raw, address = sock.recvfrom(64)
                        sock.settimeout(0)
                        if address[0] == "127.0.0.1" and len(raw) == WANT.size and raw[:4] == b"UP01":
                            want = time.monotonic() + 0.5 if WANT.unpack(raw)[1] else 0.0
                except (TimeoutError, BlockingIOError):
                    pass
                now = time.monotonic()
                if trace and wanted != (now < want):
                    wanted = now < want
                    print("UI PANEL", "wanted" if wanted else "closed", time.strftime("%H:%M:%S"), flush=True)
                if now >= want or now < following:
                    continue
                following = now + 1 / RATE
                # Every time: a map change or a capture of the mouse replaces windows,
                # and asking for a handful of them costs a fraction of a millisecond.
                screen.find()
                image = screen.grab()
                if not image:
                    lost = lost or now
                    state = screen.state()
                    if trace and state != failed and lines < 60:
                        failed = state
                        lines += 1
                        print("UI PANEL no picture,", state, time.strftime("%H:%M:%S"), flush=True)
                    if now - lost > 0.3:
                        lost = now
                        screen.recover()
                    continue
                if failed is not None:
                    failed = None
                    if trace:
                        print("UI PANEL picture back", *screen.window[1:3], time.strftime("%H:%M:%S"), flush=True)
                lost = 0.0
                try:
                    shared.write(image.contents, *screen.window[5:7])
                finally:
                    screen.free(image)
                if not reported:
                    reported = True
                    print("UI PANEL", *screen.window[1:3], flush=True)
        finally:
            shared.close()


if __name__ == "__main__":
    main()
