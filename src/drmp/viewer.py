"""Display the indexed 320x200 Dree camera and forward this player's controls."""
from collections import deque
import tkinter as tk
from .settings import TRACKS
from .preferences import WindowSettings

# Dree transmits 320x200 indexed pixels. Their intended display area is 4:3.
ASPECT_W, ASPECT_H = 4, 3

KEYS = {"up": 1, "a": 1, "down": 2, "z": 2, "left": 4, "right": 8,
        "shift_l": 16, "shift_r": 16, "control_l": 32, "control_r": 32,
        "space": 0x42, "alt_l": 64, "alt_r": 64}


class RaceWindow:
    def __init__(self, parent, match, slot, send, leave):
        self.match, self.slot, self.send = match, slot, send
        self.pressed = set()
        self.keys = 0
        self.window = tk.Toplevel(parent)
        self.window.title(f"DreeRally — {match['slots'][slot]['name']} — {TRACKS[match['settings']['track']-1]}")
        self.window.protocol("WM_DELETE_WINDOW", leave)
        self.window.bind("<Escape>", lambda _: leave())
        self.window.bind("<KeyPress>", lambda e: self.key(e.keysym, True))
        self.window.bind("<KeyRelease>", lambda e: self.key(e.keysym, False))
        self.window.bind("<FocusOut>", lambda _: self.release())
        self.native_events = deque()
        self.surface = None
        self.window.configure(bg="black")
        self.label = tk.Label(self.window, bg="black", fg="white", borderwidth=0, highlightthickness=0, padx=0, pady=0, text="Загрузка трассы…")
        self.label.place(x=0, y=0, relwidth=1, relheight=1)
        self.window.geometry("640x480")
        self.window.minsize(320, 240)
        self.window.update_idletasks()
        self.settings = WindowSettings(self.window, "race")
        self.window.bind("<Configure>", self.configure, add="+")
        self.install_controls()
        self.window.bind("<Map>", self.configure)
        self.window.focus_set()
        self.window.after(8, self.poll_controls)

    def poll_controls(self):
        # Tk operations must run in its event loop, outside a Win32 message handler.
        while self.native_events:
            action, down = self.native_events.popleft()
            if action == "fullscreen":
                self.toggle_fullscreen()
            else:
                self.key(action, down)
        self.window.after(8, self.poll_controls)

    def install_controls(self):
        from .win_race import install
        install(self)

    def configure(self, event):
        if event.widget == self.window:
            self.install_controls()
            if self.surface:
                self.surface.resize(self.window.winfo_width(), self.window.winfo_height())

    def toggle_fullscreen(self):
        if not self.window.winfo_exists():
            return
        self.release()
        self.settings.toggle()
        self.install_controls()
        self.window.focus_set()

    def key(self, symbol, down):
        symbol = symbol.lower()
        if symbol in KEYS:
            if down:
                self.pressed.add(symbol)
            else:
                self.pressed.discard(symbol)
            self.update_keys()

    def release(self):
        self.pressed.clear()
        self.update_keys()

    def update_keys(self):
        mask = 0
        for symbol in self.pressed:
            mask |= KEYS[symbol]
        if (mask & 0x42) == 0x42 and "space" not in self.pressed:
            mask &= ~2  # Dree reserves the brake+mine encoding for the horn.
        if mask != self.keys:
            self.keys = mask
            self.send({"type": "input", "id": self.match["id"], "keys": mask})

    def show(self, tick, raw):
        if self.surface is None:
            from .win_video import RaceSurface
            self.surface = RaceSurface(self.window.winfo_id())
            self.label.place_forget()
            self.surface.resize(self.window.winfo_width(), self.window.winfo_height())
        self.surface.present(raw)
