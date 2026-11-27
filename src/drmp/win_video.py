"""Paint Dree's indexed camera directly into a Windows child window."""
import ctypes as c
from ctypes import wintypes as w
import struct

from .viewer import ASPECT_H, ASPECT_W
from .win_race import Proc, comctl, user


class PaintStruct(c.Structure):
    _fields_ = [("hdc", w.HDC), ("erase", w.BOOL), ("rect", w.RECT),
                ("restore", w.BOOL), ("update", w.BOOL), ("reserved", w.BYTE * 32)]


gdi = c.WinDLL("gdi32")
gdi.SetStretchBltMode.argtypes = (w.HDC, c.c_int)
gdi.StretchDIBits.argtypes = (w.HDC, *([c.c_int] * 8), c.c_void_p, c.c_void_p, w.UINT, w.DWORD)
user.CreateWindowExW.argtypes = (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *([c.c_int] * 4),
                                 w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p)
user.CreateWindowExW.restype = w.HWND
user.BeginPaint.argtypes = (w.HWND, c.POINTER(PaintStruct))
user.BeginPaint.restype = w.HDC
user.EndPaint.argtypes = (w.HWND, c.POINTER(PaintStruct))
user.DestroyWindow.argtypes = user.UpdateWindow.argtypes = (w.HWND,)
user.InvalidateRect.argtypes = (w.HWND, c.POINTER(w.RECT), w.BOOL)
user.SetWindowPos.argtypes = (w.HWND, w.HWND, *([c.c_int] * 4), w.UINT)

# Keep the native procedure alive as long as Windows can call it.
_callbacks = {}


class RaceSurface:
    def __init__(self, parent):
        self.bounds = None
        self.size = (0, 0)
        self.frame = None
        # Negative height gives top-down rows. The 256 BGRX palette entries
        # immediately follow BITMAPINFOHEADER, in the order Dree sends them.
        self.info = c.create_string_buffer(40 + 1024)
        struct.pack_into("<IiiHHIIiiII", self.info, 0, 40, 320, -200, 1, 8,
                         0, 64000, 0, 0, 256, 0)
        self.hwnd = user.CreateWindowExW(0, "STATIC", None, 0x58000000,  # child, visible, disabled
                                         0, 0, 0, 0, parent, None, None, None)
        if not self.hwnd:
            raise OSError("Could not create race display")
        proc = Proc(self.window_proc)
        if not comctl.SetWindowSubclass(self.hwnd, proc, 1, 0):
            user.DestroyWindow(self.hwnd)
            raise OSError("Could not attach race display")
        _callbacks[self.hwnd] = proc

    def resize(self, width, height):
        units = max(1, min(width // ASPECT_W, height // ASPECT_H))
        size = units * ASPECT_W, units * ASPECT_H
        bounds = ((width - size[0]) // 2, (height - size[1]) // 2, *size)
        if self.bounds != bounds and self.hwnd:
            self.size, self.bounds = size, bounds
            user.SetWindowPos(self.hwnd, None, *bounds, 0x14)  # no z-order or focus change
            user.InvalidateRect(self.hwnd, None, False)

    def present(self, raw):
        self.frame = raw
        c.memmove(c.addressof(self.info) + 40, raw, 1024)
        user.InvalidateRect(self.hwnd, None, False)
        user.UpdateWindow(self.hwnd)

    def window_proc(self, hwnd, msg, key, data, ident, ref):
        if msg == 0x0f:  # WM_PAINT also restores the last frame after exposure.
            paint = PaintStruct()
            dc = user.BeginPaint(hwnd, c.byref(paint))
            try:
                if dc and self.frame:
                    bits = c.cast(c.c_char_p(self.frame), c.c_void_p).value + 1024
                    gdi.SetStretchBltMode(dc, 3)  # COLORONCOLOR, nearest neighbour
                    gdi.StretchDIBits(dc, 0, 0, *self.size, 0, 0, 320, 200,
                                      bits, self.info, 0, 0x00cc0020)  # SRCCOPY
            finally:
                user.EndPaint(hwnd, c.byref(paint))
            return 0
        if msg == 0x14:  # WM_ERASEBKGND
            return 1
        if msg == 0x82:  # WM_NCDESTROY
            proc = _callbacks.pop(hwnd)
            comctl.RemoveWindowSubclass(hwnd, proc, ident)
            self.hwnd = None
        return comctl.DefSubclassProc(hwnd, msg, key, data)
