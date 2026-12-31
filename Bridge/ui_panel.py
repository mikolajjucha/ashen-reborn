"""Copy the hidden game's picture to shared memory while UE shows a game panel.

Started by controls.py on the private Gamescope display. UE sends UP01 to UDP
28025 while the character sheet, a book or the objectives are open; otherwise
nothing is captured. /dev/shm/ashen-ui-<session>: 64-byte header <4sIIIIIII>
(UF01, width, height, stride, frame number, buffer, milliseconds, blank), then
two BGRX buffers. The frame number is written last and grows by one per frame.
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
        # A window that closes during a grab must not end the process.
        self.handler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda *_: 0)
        x.XSetErrorHandler(self.handler)
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Cannot open Gamescope display")
        self.root = x.XDefaultRootWindow(self.display)
        self.window = None

    def find(self):
        """The largest visible window: the game is the only client."""
        root, parent, count = C.c_ulong(), C.c_ulong(), C.c_uint()
        children = C.POINTER(C.c_ulong)()
        self.window = None
        if not self.x.XQueryTree(self.display, self.root, C.byref(root), C.byref(parent),
                                 C.byref(children), C.byref(count)):
            return
        best = 320 * 200
        for i in range(count.value):
            a = Attributes()
            if (self.x.XGetWindowAttributes(self.display, children[i], C.byref(a))
                    and a.map_state == 2 and a.width * a.height > best):
                best, self.window = a.width * a.height, (children[i], a.width, a.height)
        if children:
            self.x.XFree(children)

    def grab(self):
        if not self.window:
            return None
        window, width, height = self.window
        image = self.x.XGetImage(self.display, window, 0, 0, width, height, 0xFFFFFFFF, 2)
        if not image:
            self.window = None
            return None
        return C.cast(image, C.POINTER(XImage))

    def free(self, image):
        self.x.XFree(image.contents.data)
        self.x.XFree(image)


class Shared:
    def __init__(self, path):
        self.path, self.map, self.size, self.number = path, None, 0, 0
        self.path.unlink(missing_ok=True)

    def write(self, image):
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
        # Sampled on a coarse grid: an all-black picture means a failed capture.
        blank = not any(self.map[at:at + size:4099 * 4]) and not any(self.map[at + 1:at + size:4099 * 4])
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
    want = search = following = 0.0
    reported = wanted = failed = False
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
                if not screen.window or now >= search:
                    screen.find()
                    search = now + 1
                image = screen.grab()
                if not image:
                    if trace and not failed:
                        failed = True
                        print("UI PANEL no picture, window", bool(screen.window), flush=True)
                    continue
                try:
                    shared.write(image.contents)
                finally:
                    screen.free(image)
                if not reported:
                    reported = True
                    print("UI PANEL", *screen.window[1:], flush=True)
        finally:
            shared.close()


if __name__ == "__main__":
    main()
