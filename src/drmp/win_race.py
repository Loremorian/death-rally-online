"""Keep Windows' menu handling out of race controls and constrain interactive resizing."""
import ctypes as c
from ctypes import wintypes as w

from .viewer import ASPECT_W, ASPECT_H

comctl = c.WinDLL("comctl32")
user = c.WinDLL("user32")
Proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, c.c_size_t, c.c_ssize_t, c.c_size_t, c.c_size_t)
comctl.SetWindowSubclass.argtypes = (w.HWND, Proc, c.c_size_t, c.c_size_t)
comctl.DefSubclassProc.argtypes = (w.HWND, w.UINT, c.c_size_t, c.c_ssize_t)
comctl.DefSubclassProc.restype = c.c_ssize_t
comctl.RemoveWindowSubclass.argtypes = (w.HWND, Proc, c.c_size_t)
user.GetParent.argtypes = (w.HWND,)
user.GetParent.restype = w.HWND
user.GetClientRect.argtypes = user.GetWindowRect.argtypes = (w.HWND, c.POINTER(w.RECT))

# Windows retains the native callback pointer until WM_NCDESTROY.
_hooks = {}


def constrain(hwnd, edge, rect):
    outer, client = w.RECT(), w.RECT()
    if not user.GetWindowRect(hwnd, c.byref(outer)) or not user.GetClientRect(hwnd, c.byref(client)):
        return
    border_x = outer.right - outer.left - client.right
    border_y = outer.bottom - outer.top - client.bottom
    width = rect.right - rect.left - border_x
    height = rect.bottom - rect.top - border_y
    by_height = edge in (3, 6) or (edge not in (1, 2) and
                abs(height-client.bottom)*ASPECT_W > abs(width-client.right)*ASPECT_H)
    units = max(320//ASPECT_W, round(height/ASPECT_H if by_height else width/ASPECT_W))
    width, height = units*ASPECT_W + border_x, units*ASPECT_H + border_y
    if edge in (1, 4, 7):
        rect.left = rect.right - width
    else:
        rect.right = rect.left + width
    if edge in (3, 4, 5):
        rect.top = rect.bottom - height
    else:
        rect.bottom = rect.top + height


def install(view):
    inner = view.window.winfo_id()
    for hwnd in (inner, user.GetParent(inner)):
        if not hwnd or hwnd in _hooks:
            continue

        @Proc
        def callback(handle, msg, key, data, ident, ref):
            if msg == 0x82:  # WM_NCDESTROY
                proc = _hooks.pop(handle)
                comctl.RemoveWindowSubclass(handle, proc, ident)
            elif msg == 0x214 and not view.settings.fullscreen:  # WM_SIZING
                constrain(handle, key, w.RECT.from_address(data))
                return 1
            elif msg == 0x112 and key & 0xfff0 == 0xf100 and data == 0:
                return 0  # SC_KEYMENU for bare Alt
            elif msg in (0x100, 0x101, 0x104, 0x105):
                down = msg in (0x100, 0x104)
                if key in (0x12, 0xa4, 0xa5):  # VK_MENU, VK_LMENU, VK_RMENU
                    if not down or not data & (1 << 30):
                        view.native_events.append(("alt_r" if data & (1 << 24) else "alt_l", down))
                    return 0
                if key == 13 and data & (1 << 29):  # Enter with Alt held
                    if down and not data & (1 << 30):
                        view.native_events.append(("fullscreen", True))
                    return 0
            elif msg == 0x106 and key == 13:  # WM_SYSCHAR following Alt+Enter
                return 0
            return comctl.DefSubclassProc(handle, msg, key, data)

        if not comctl.SetWindowSubclass(hwnd, callback, 1, 0):
            raise OSError("Could not attach the race window controls")
        _hooks[hwnd] = callback
