"""Check the Windows message path for Alt and resizing in a live one-client LAN race."""
import asyncio
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import sys
import time
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.win_race import user, _hooks
from drmp.win_video import gdi, _callbacks
from drmp.client import Client
from check_service import Service
from drmp import preferences,client_auth
import tkinter as tk

user.SendMessageW.argtypes = (w.HWND,w.UINT,c.c_size_t,c.c_ssize_t)
user.SendMessageW.restype = c.c_ssize_t
user.PostMessageW.argtypes = (w.HWND,w.UINT,c.c_size_t,c.c_ssize_t)
user.SetWindowPos.argtypes = (w.HWND,w.HWND,c.c_int,c.c_int,c.c_int,c.c_int,w.UINT)
user.GetDC.argtypes = (w.HWND,)
user.GetDC.restype = w.HDC
user.ReleaseDC.argtypes = (w.HWND, w.HDC)
gdi.GetPixel.argtypes = (w.HDC, c.c_int, c.c_int)
gdi.GetPixel.restype = w.DWORD


def check_pixels(surface):
    # Three solid areas identify swapped channels, flipped rows and blank paints.
    palette = bytes.fromhex("0000ff00 00ff0000 ff000000") + bytes(1012)
    pixels = (bytes(160) + bytes([1])*160)*100 + bytes([2])*32000
    previous = surface.frame
    surface.present(palette + pixels)
    dc = user.GetDC(surface.hwnd)
    width, height = surface.size
    try:
        assert gdi.GetPixel(dc, width//4, height//4) == 0x0000ff
        assert gdi.GetPixel(dc, 3*width//4, height//4) == 0x00ff00
        assert gdi.GetPixel(dc, width//4, 3*height//4) == 0xff0000
    finally:
        user.ReleaseDC(surface.hwnd, dc)
        surface.present(previous)


async def main():
    hub = Service(countdown=.05)
    port = await hub.listen(port=0)
    root = tk.Tk()
    root.withdraw()
    app = Client(root, ROOT/"Client")
    app.address.set(f"127.0.0.1:{port}")
    preferences.write(client_auth.pref_key("127.0.0.1",port),hub.fingerprint)
    app.password.set("Test password")
    app.connect()
    async def wait(condition, timeout=12):
        async with asyncio.timeout(timeout):
            while not condition():
                root.update()
                await asyncio.sleep(.004)
    try:
        await wait(lambda: app.player_id)
        app.send(dict(type="create",title="Test"))
        await wait(lambda: app.room)
        lobby=hub.rooms[app.room]
        app.toggle_ready()
        await wait(lambda: app.ready)
        app.send({"type":"start"})
        await wait(lambda: app.view and app.view.surface)
        v = app.view
        assert v.surface.size == (640, 480)
        check_pixels(v.surface)
        win = v.window
        def post(msg, vk, bits):
            assert user.PostMessageW(win.winfo_id(),msg,vk,bits)
        def alt(down):
            post(0x104 if down else 0x105,18,0x20380001 if down else 0xc0380001)
        def combo():
            alt(True)
            post(0x104,13,0x201c0001)
            post(0x104,13,0x601c0002)  # repeat
            post(0x105,13,0xe01c0001)
            alt(False)
        # Run in the active part of the race, after the "go" signal.
        await wait(lambda: lobby.race.last and any(car[0]>400 for car in lobby.race.last))
        ticks = []
        original = v.show
        def observe(tick, raw):
            original(tick, raw)
            ticks.append((time.perf_counter(),tick))
        v.show = observe
        await wait(lambda: ticks)
        for _ in range(3):
            alt(True)
            await wait(lambda: lobby.race.keys[0]==64,1)
            tick = ticks[-1][1]
            await wait(lambda: ticks[-1][1]>=tick+12,1)
            alt(False)
            await wait(lambda: lobby.race.keys[0]==0,1)
        assert max(b[0]-a[0] for a,b in zip(ticks,ticks[1:])) < .75
        print("Alt press/hold/release: server received 64/0; largest displayed frame gap %.3fs" %
              max(b[0]-a[0] for a,b in zip(ticks,ticks[1:])),flush=True)

        outer = user.GetParent(win.winfo_id())
        rect = w.RECT()
        user.GetWindowRect(outer,c.byref(rect))
        rect.right += 245
        assert user.SendMessageW(outer,0x214,2,c.addressof(rect))==1
        assert user.SetWindowPos(outer,None,rect.left,rect.top,rect.right-rect.left,rect.bottom-rect.top,0x14)
        await wait(lambda: v.surface.size[0]>800)
        geometry = win.geometry()
        assert win.winfo_width()*3 == win.winfo_height()*4
        for _ in range(2):
            combo()
            await wait(lambda: win.attributes("-fullscreen") and v.surface.size[0]>800)
            await wait(lambda: v.surface.size[0]==min(win.winfo_width()//4,win.winfo_height()//3)*4)
            assert v.surface.size[0]*3 == v.surface.size[1]*4
            check_pixels(v.surface)
            combo()
            await wait(lambda: not win.attributes("-fullscreen") and win.geometry()==geometry)
        print(f"WM_SIZING kept 4:3; Alt+Enter twice restored {geometry} in two cycles",flush=True)
    finally:
        app.close()
        await hub.close()
    assert not _hooks and not _callbacks


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as profile:
        os.environ["LOCALAPPDATA"] = profile
        asyncio.run(main())
