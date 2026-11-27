"""Per-user Win32 window placement, shared with the native solo race."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path

user = c.WinDLL("user32")
kernel = c.WinDLL("kernel32")
user.GetParent.argtypes = [w.HWND]
user.GetParent.restype = w.HWND
kernel.GetPrivateProfileStringW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPWSTR, w.DWORD, w.LPCWSTR]
kernel.WritePrivateProfileStringW.argtypes = [w.LPCWSTR] * 4


class Placement(c.Structure):
    _fields_ = [("length", w.UINT), ("flags", w.UINT), ("show", w.UINT),
                ("minimum", w.POINT), ("maximum", w.POINT), ("normal", w.RECT)]


user.GetWindowPlacement.argtypes = user.SetWindowPlacement.argtypes = [w.HWND, c.POINTER(Placement)]


def profile_path():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DreeRally" / "client.ini"


def read(key):
    value = c.create_unicode_buffer(4096)
    kernel.GetPrivateProfileStringW("client", key, "", value, len(value), str(profile_path()))
    return value.value


def write(key, value):
    path = profile_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # The Windows profile API preserves Unicode only in UTF-16 INI files.
        try:
            with path.open("xb") as stream:
                stream.write(b"\xff\xfe")
        except FileExistsError:
            pass
        kernel.WritePrivateProfileStringW("client", key, value, str(path))
    except OSError:
        pass


class WindowSettings:
    def __init__(self, window, key):
        self.window, self.key = window, key
        self.fullscreen = False
        self.normal = None
        self.last = read(key)
        self.timer = None
        self.window.update_idletasks()
        values = self.last.split()
        if len(values) == 6 and window.state() != "withdrawn":
            try:
                left, top, right, bottom, zoom, full = map(int, values)
                if (all(abs(n) < 200000 for n in (left, top, right, bottom))
                        and 0 < right-left <= 32768 and 0 < bottom-top <= 32768
                        and zoom in (0, 1) and full in (0, 1)):
                    p = self.placement()
                    p.normal = w.RECT(left, top, right, bottom)
                    p.show = 3 if zoom else 1
                    user.SetWindowPlacement(self.hwnd(), c.byref(p))
                    window.update_idletasks()
                    self.normal = (left, top, right, bottom, zoom)
                    if key == "race" and full:
                        self.fullscreen = True
                        window.attributes("-fullscreen", True)
                        window.update_idletasks()
            except ValueError:
                pass
        window.bind("<Configure>", self.changed, add="+")

    def hwnd(self):
        return user.GetParent(self.window.winfo_id())

    def placement(self):
        p = Placement()
        p.length = c.sizeof(p)
        user.GetWindowPlacement(self.hwnd(), c.byref(p))
        return p

    def changed(self, event):
        if event.widget == self.window:
            if self.timer:
                self.window.after_cancel(self.timer)
            self.timer = self.window.after(350, self.save)

    def save(self):
        if self.timer:
            self.window.after_cancel(self.timer)
            self.timer = None
        if not self.fullscreen:
            if self.window.state() == "withdrawn":
                return
            p = self.placement()
            r = p.normal
            if r.right <= r.left or r.bottom <= r.top:
                return
            zoom = p.show == 3 or (p.show == 2 and p.flags & 2 != 0)
            self.normal = (r.left, r.top, r.right, r.bottom, int(zoom))
        if self.normal:
            value = " ".join(map(str, (*self.normal, int(self.fullscreen))))
            if value != self.last:
                write(self.key, value)
                self.last = value

    def toggle(self):
        if not self.fullscreen:
            self.save()
        self.fullscreen = not self.fullscreen
        self.window.attributes("-fullscreen", self.fullscreen)
        self.window.update_idletasks()
        self.save()
