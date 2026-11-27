"""Check the per-user profile across lobby, LAN viewer and native solo windows."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.client import Client
from drmp.preferences import read
from drmp.viewer import RaceWindow


def main():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
        os.environ["LOCALAPPDATA"] = directory
        match = {"id": "test", "slots": [{"name": "Test"}], "settings": {"track": 1}}
        runtime = ROOT / "Client"
        root = tk.Tk()
        app = Client(root, runtime)
        root.geometry("960x686+51+43")
        app.name.set("Гонщик")
        app.view = RaceWindow(root, match, 0, lambda _: None, lambda: None)
        app.view.window.geometry("800x600+91+81")
        root.update()
        lobby_geometry, race_geometry = root.geometry(), app.view.window.geometry()
        app.view.toggle_fullscreen()
        app.close()
        assert read("race").split()[-1] == "1"

        root = tk.Tk()
        app = Client(root, runtime)
        try:
            root.update()
            assert app.name.get() == "Гонщик"
            assert root.geometry() == lobby_geometry, (root.geometry(), lobby_geometry)
            app.view = RaceWindow(root, match, 0, lambda _: None, lambda: None)
            root.update()
            assert app.view.window.attributes("-fullscreen")
            app.view.toggle_fullscreen()
            root.update()
            assert app.view.window.geometry() == race_geometry, (app.view.window.geometry(), race_geometry)
            app.view.toggle_fullscreen()
        finally:
            app.close()

        # Use a clean writable directory as the native game's working directory.
        from shutil import copytree, ignore_patterns
        solo = Path(directory) / "solo"
        copytree(runtime, solo, ignore=ignore_patterns("logs", "game.log", "dr.cfg"))
        process = subprocess.Popen([str(solo / "DreeRally.exe"), "-window", "--quick-race"],
                                   cwd=solo, creationflags=subprocess.CREATE_NO_WINDOW)
        user = c.WinDLL("user32")
        enum = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        handles = []
        @enum
        def find(hwnd, _):
            pid = w.DWORD()
            user.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(pid))
            if pid.value == process.pid and user.IsWindowVisible(w.HWND(hwnd)):
                title = c.create_unicode_buffer(160)
                user.GetWindowTextW(w.HWND(hwnd), title, len(title))
                if "Suburbia" in title.value:
                    handles.append(w.HWND(hwnd))
            return True
        try:
            until = time.monotonic() + 12
            while not handles and process.poll() is None and time.monotonic() < until:
                user.EnumWindows(find, 0)
                time.sleep(.04)
            assert handles, "Solo race window did not appear"
            hwnd = handles[0]
            assert not user.GetWindowLongW(hwnd, -16) & 0x00c00000, "Solo race did not restore fullscreen"
            assert user.GetForegroundWindow()==hwnd.value
            assert user.SendMessageW(hwnd,0x20,hwnd,1)==1
            class Cursor(c.Structure):
                _fields_=[("size",w.DWORD),("flags",w.DWORD),("handle",w.HANDLE),("pos",w.POINT)]
            cursor=Cursor(size=c.sizeof(Cursor))
            assert user.GetCursorInfo(c.byref(cursor)) and not cursor.flags&1
            thread=user.GetWindowThreadProcessId(hwnd,None)
            layout=user.GetKeyboardLayout(thread)
            try:
                for vk in (0xa0,0xa4):
                    assert user.GetForegroundWindow()==hwnd.value
                    user.keybd_event(vk,user.MapVirtualKeyW(vk,0),0,0)
                    time.sleep(.1)
                assert not user.GetAsyncKeyState(0xa0)&0x8000
            finally:
                for vk in (0xa4,0xa0): user.keybd_event(vk,user.MapVirtualKeyW(vk,0),2,0)
            time.sleep(.1)
            assert user.GetKeyboardLayout(thread)==layout
            user.PostMessageW(hwnd, 0x10, 0, 0)
            process.wait(timeout=6)
            assert process.returncode == 0 and read("race").split()[-1] == "1"
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        print("Nickname and lobby geometry restored; LAN and SDL restored fullscreen and kept the windowed bounds.")


if __name__ == "__main__":
    main()
