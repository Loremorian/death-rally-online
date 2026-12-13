"""Windows desktop launcher for solo quick races and the experimental lobby."""
from pathlib import Path
import argparse
import os
import json
import queue
import secrets
import asyncio
import subprocess
import threading
import hashlib
import tkinter as tk
from tkinter import ttk, messagebox

from .viewer import RaceWindow
from .local_race import LocalRace
from .race import PROTOCOL, ROOT
from .lan import lan_addresses
from . import preferences, client_auth
from .lobby_ui import Rooms, Scores
from .settings import nickname, RIVALS, draw_grid
from .settings import BOT_MODES, BOT_MODE_LABELS, CARS, TRACKS, UPGRADES, LIMITS, PAINTS, grid_colors, paint_args, race_args

class Client:
    def __init__(self, root, runtime):
        self.root, self.runtime = root, runtime.resolve()
        self.events = queue.Queue()
        self.sock = None
        self.player_id = None
        self.match = None
        self.ready = False
        self.browser = self.scores = self.room = None
        self.pending_login = None
        self.bot_names=list(RIVALS[1:4])
        self.bot_models=[-1]*3
        self.bot_dialog=None
        self.game = None
        self.view = None
        self.engine = None
        self.music = None
        self.music_wanted = False
        root.title("Death Rally — быстрые гонки (прототип)")
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        frame = ttk.Frame(panel)
        frame.grid(row=0, column=0, sticky="new", padx=(0, 18))
        gallery = ttk.Frame(panel)
        gallery.grid(row=0, column=1, sticky="ne")
        tracks = ttk.LabelFrame(gallery, text="Трасса", padding=5)
        tracks.pack(fill="x")
        self.track = tk.IntVar(value=1)
        self.track_images = []
        self.track_buttons = []
        for index, name in enumerate(TRACKS, start=1):
            photo = tk.PhotoImage(file=str(self.runtime / "previews" / f"TR{index}.ppm"))
            self.track_images.append(photo)
            button = tk.Radiobutton(tracks, text=name, image=photo, compound="top",
                                    indicatoron=False, variable=self.track, value=index,
                                    selectcolor="#efba68", disabledforeground="#323232",
                                    padx=2, pady=2, command=self.changed_settings)
            button.grid(row=(index-1)//3, column=(index-1)%3, padx=2, pady=2, sticky="nsew")
            self.track_buttons.append(button)
        models = ttk.LabelFrame(gallery, text="Машина", padding=5)
        models.pack(fill="x", pady=(6, 0))
        self.car = tk.IntVar(value=0)
        self.color = tk.IntVar(value=0)
        self.car_images = [
            [tk.PhotoImage(file=str(self.runtime / "previews" / f"car{model}-{color}.ppm"))
             for model in range(len(CARS))] for color in range(len(PAINTS))]
        self.car_buttons = []
        for index, name in enumerate(CARS):
            button = tk.Radiobutton(models, text=name, image=self.car_images[0][index], compound="top",
                                    indicatoron=False, variable=self.car, value=index, selectcolor="#efba68",
                                    disabledforeground="#323232", padx=2, pady=1, command=self.changed_settings)
            button.grid(row=index//3, column=index%3, padx=2, pady=1)
            models.columnconfigure(index%3, weight=1)
            self.car_buttons.append(button)
        ttk.Label(frame, text="DEATH RALLY / QUICK RACE", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Подключитесь к серверу, чтобы проехать заезд вместе.").pack(anchor="w", pady=(4, 18))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        self.address = tk.StringVar(value=preferences.read("address") or "109.69.17.59:27960")
        self.saved_name = preferences.read("nickname") or "Player"
        self.name = tk.StringVar(value=self.saved_name)
        ttk.Entry(row, textvariable=self.address, width=28).pack(side="left")
        ttk.Entry(row, textvariable=self.name, width=18).pack(side="left", padx=8)
        self.connect_button = ttk.Button(row, text="Подключиться", command=self.connect)
        self.connect_button.pack(side="left")
        login = ttk.Frame(frame)
        login.pack(fill="x",pady=(4,0))
        self.password = tk.StringVar()
        self.remember = tk.BooleanVar()
        ttk.Label(login,text="Пароль").pack(side="left")
        ttk.Entry(login,textvariable=self.password,show="•",width=19).pack(side="left",padx=4)
        ttk.Checkbutton(login,text="Сохранить пароль",variable=self.remember,
                        command=self.forget_if_unchecked).pack(side="left")
        self.address.trace_add("write",self.load_password)
        self.name.trace_add("write",self.load_password)
        self.load_password()
        addresses = lan_addresses()
        ttk.Label(frame, text="LAN IP этого ПК: " + (", ".join(addresses) or "не найден"),
                  wraplength=430).pack(anchor="w", pady=(4, 0))
        self.roster = tk.Listbox(frame, height=4, font=("Segoe UI", 12))
        self.roster.pack(fill="x", pady=5)
        actions = ttk.Frame(frame)
        actions.pack(fill="x")
        ttk.Button(actions, text="Готов / не готов", command=self.toggle_ready).pack(side="left")
        self.start_button = ttk.Button(actions, text="Старт со свободными местами", command=lambda: self.send({"type": "start"}))
        self.start_button.pack(side="left", padx=8)
        self.reset_button = ttk.Button(actions, text="Сбросить лобби", command=lambda: self.send({"type": "reset"}))
        self.reset_button.pack(side="left")
        rooms_row=ttk.Frame(frame)
        rooms_row.pack(anchor="w",pady=3)
        self.leave_button=ttk.Button(rooms_row,text="К списку комнат",command=lambda:self.send({"type":"leave"}),state="disabled")
        self.leave_button.pack(side="left")
        ttk.Button(rooms_row,text="Рейтинги",command=self.show_scores).pack(side="left",padx=4)
        self.status = tk.StringVar(value="Локальная гонка доступна без сервера. Лобби проверяет состав и ресурсы.")
        ttk.Label(frame, textvariable=self.status, wraplength=430).pack(anchor="w", pady=8)
        ttk.Separator(frame).pack(fill="x", pady=8)
        solo = ttk.Frame(frame)
        solo.pack(fill="x", pady=10)
        self.choices = {}
        for key, label, values, width, row_index, col in (
                ("laps", "Круги", range(1, 21), 5, 0, 0),
                ("bot_mode", "Механика ботов", BOT_MODE_LABELS, 13, 0, 1),
                ("bot_car", "Машина ботов", ("Как у игроков", *CARS), 14, 0, 3),
                ("engine", "Мотор", (0, 1), 5, 2, 0),
                ("tire", "Шины", (0, 1, 2), 5, 2, 1), ("armour", "Броня", (0, 1), 5, 2, 2)):
            ttk.Label(solo, text=label).grid(row=row_index, column=col, sticky="w", padx=(0, 8))
            choice = ttk.Combobox(solo, values=tuple(values), width=width, state="readonly")
            choice.current(3 if key == "laps" else 0)
            choice.grid(row=row_index+1, column=col, columnspan=2 if key == "bot_mode" else 1,
                        sticky="w", padx=(0, 8), pady=(0, 4))
            choice.bind("<<ComboboxSelected>>", self.changed_settings)
            self.choices[key] = choice
        self.bots_button=ttk.Button(solo,text="По ботам…",command=self.choose_bots)
        self.bots_button.grid(row=3,column=3,sticky="w")
        equipment = ttk.Frame(frame)
        equipment.pack(anchor="w", pady=(0, 10))
        self.equipment = {}
        self.equipment_buttons = {}
        for row_index, (key, label) in enumerate((("mines", "Мины"), ("spikes", "Шипастый бампер"))):
            self.equipment[key] = tk.IntVar(value=0)
            ttk.Label(equipment, text=label).grid(row=row_index, column=0, sticky="w", padx=(0, 12))
            for value, caption in enumerate(("Выкл", "Вкл")):
                button = ttk.Radiobutton(equipment, text=caption, variable=self.equipment[key],
                                         value=value, command=self.changed_settings)
                button.grid(row=row_index, column=value+1, sticky="w", padx=(0, 10))
                self.equipment_buttons[key, value] = button
        paint = ttk.LabelFrame(frame, text="Мой цвет", padding=3)
        paint.pack(anchor="w", pady=(0, 8))
        copper = (self.runtime / "previews/copper.pal").read_bytes()
        self.color_buttons = []
        self.swatches = []
        self.taken_colors = set()
        self.preview_color = 0
        for i, (name, index) in enumerate(PAINTS):
            swatch = tk.PhotoImage(width=12, height=12)
            swatch.put("#" + bytes(v * 255 // 63 for v in copper[index*3:index*3+3]).hex(), to=(0, 0, 12, 12))
            self.swatches.append(swatch)
            button = ttk.Radiobutton(paint, text=name, image=swatch, compound="left", variable=self.color,
                                     value=i, command=self.changed_color)
            button.grid(row=i//4, column=i%4, sticky="w", padx=3, pady=2)
            self.color_buttons.append(button)
        self.set_permissions(False, False, True)
        ttk.Button(frame, text="Играть одному + 3 бота", command=self.play_solo,
                   state="normal" if (self.runtime / "DreeRally.exe").exists() else "disabled").pack(anchor="w", pady=(0, 8))
        ttk.Label(panel, text="Стрелки — управление · Ctrl — стрельба · Shift — ускорение · Alt — мина · "
                  "Пробел — гудок · Alt+Enter — полный экран · Esc — выход", wraplength=800
                  ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        root.update_idletasks()
        root.minsize(panel.winfo_reqwidth(), panel.winfo_reqheight())
        self.window_settings = preferences.WindowSettings(root, "lobby")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.set_music(True)
        root.after(100, self.poll)
        root.after(10000, self.heartbeat)

    def set_permissions(self, admin, connected, waiting):
        editable = not connected or admin and waiting
        self.bots_button.configure(state="normal" if editable and self.bot_names else "disabled")
        for choice in self.choices.values():
            choice.configure(state="readonly" if editable else "disabled")
        for button in (*self.track_buttons, *self.car_buttons, *self.equipment_buttons.values()):
            button.configure(state="normal" if editable else "disabled")
        for i, button in enumerate(self.color_buttons):
            button.configure(state="normal" if not connected or waiting and i not in self.taken_colors else "disabled")
        self.start_button.configure(state="normal" if admin and waiting else "disabled")
        self.reset_button.configure(state="normal" if admin else "disabled")

    def update_limits(self):
        for key, cap in zip(UPGRADES, LIMITS[self.car.get()]):
            choice = self.choices[key]
            level = int(choice.get())
            choice.configure(values=tuple(range(cap+1)))
            choice.current(min(cap, level))

    def selected_settings(self):
        cfg = {key: choice.current() for key, choice in self.choices.items()}
        cfg["track"] = self.track.get()
        cfg["car"] = self.car.get()
        cfg["bot_car"] -= 1
        cfg["bot_cars"] = list(self.bot_models)
        cfg.update({key: variable.get() for key, variable in self.equipment.items()})
        cfg["laps"] += 1
        cfg["bot_mode"] = BOT_MODES[cfg["bot_mode"]]
        return cfg

    def changed_settings(self, event=None):
        self.update_limits()
        if self.sock:
            self.send({"type": "settings", "settings": self.selected_settings()})

    def choose_bots(self):
        if self.bot_dialog and self.bot_dialog.winfo_exists():
            self.bot_dialog.lift()
            return
        dialog=self.bot_dialog=tk.Toplevel(self.root)
        dialog.title("Машины соперников")
        for i,name in enumerate(self.bot_names):
            ttk.Label(dialog,text=name).grid(row=i,column=0,sticky="w",padx=8,pady=5)
            choice=ttk.Combobox(dialog,state="readonly",values=("Общая настройка",*CARS),width=17)
            choice.current(self.bot_models[i]+1)
            choice.grid(row=i,column=1,padx=8,pady=5)
            def select(event,index=i):
                self.bot_models[index]=event.widget.current()-1
                self.changed_settings()
            choice.bind("<<ComboboxSelected>>",select)

    def show_color(self):
        color = self.color.get()
        if self.preview_color != color:
            for button, image in zip(self.car_buttons, self.car_images[color]):
                button.configure(image=image)
            self.preview_color = color

    def changed_color(self):
        self.show_color()
        if self.sock:
            self.send({"type": "color", "color": self.color.get()})

    def set_music(self, play):
        if self.music_wanted == play:
            return
        self.music_wanted = play
        if play:
            try:
                self.music = subprocess.Popen([str(self.runtime / "DreeRally.exe"), "--menu-music"],
                                              cwd=self.runtime, stdin=subprocess.PIPE,
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                              creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                self.music = None
        elif self.music:
            self.music.stdin.close()
            try:
                self.music.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.music.kill()
                self.music.wait()
            self.music = None

    def connect(self):
        if self.sock:
            self.disconnect()
            return
        try:
            host, port_text = self.address.get().rsplit(":", 1)
            port = int(port_text)
            if not host or not 1 <= port <= 65535:
                raise ValueError("Укажите адрес:порт")
            manifest = json.loads((self.runtime / "assets.json").read_text())
            if "DreeRally.exe" not in manifest["files"]:
                raise ValueError("Обновите сборку Dree для локальной отрисовки.")
            for filename, expected in manifest["files"].items():
                if hashlib.sha256((self.runtime / filename).read_bytes()).hexdigest() != expected:
                    raise ValueError(f"Файл игры отличается от сборки: {filename}")
            assets = hashlib.sha256(json.dumps(manifest["files"], sort_keys=True).encode()).hexdigest()
            name = nickname(self.name.get().strip())
            password = self.password.get()
            if not 8 <= len(password) <= 128:
                raise ValueError("Введите пароль длиной от 8 до 128 символов. Новый ник создаётся при первом входе.")
            self.save_name()
        except (OSError, ValueError, KeyError) as error:
            messagebox.showerror("Подключение", str(error))
            return
        self.connect_button.configure(state="disabled")
        self.status.set("Подключение…")
        self.pending_login = (client_auth.pref_key(host,port,name), password, self.remember.get(), self.address.get())
        hello = dict(type="hello",version=PROTOCOL,client_version=(ROOT/"VERSION").read_text().strip(),name=name,password=password,assets=assets,color=self.color.get())
        threading.Thread(target=asyncio.run,args=(client_auth.connect(self.events,host,port,hello),),daemon=True).start()

    def password_key(self):
        try:
            host, port = self.address.get().strip().rsplit(":",1)
            return client_auth.pref_key(host,int(port),nickname(self.name.get().strip()))
        except ValueError:
            return None

    def load_password(self,*_):
        key = self.password_key()
        value = client_auth.saved_password(key) if key else ""
        self.password.set(value)
        self.remember.set(bool(value))

    def forget_if_unchecked(self):
        key = self.password_key()
        if key and not self.remember.get():
            client_auth.save_password(key,"")

    def show_scores(self):
        if not self.sock:
            self.status.set("Для рейтингов войдите на сервер.")
        elif self.scores and self.scores.window.winfo_exists():
            self.scores.window.lift()
            self.scores.refresh()
        else:
            self.scores = Scores(self.root,self.send,self.track.get(),self.car.get())

    def send(self, message):
        if not self.sock:
            self.status.set("Сначала подключитесь к серверу лобби.")
            return
        try:
            self.sock.sendall((json.dumps(message) + "\n").encode())
        except OSError as error:
            self.status.set(str(error))
            self.disconnect()

    def toggle_ready(self):
        if self.sock:
            self.send({"type": "ready", "value": not self.ready})

    def disconnect(self):
        if self.sock:
            self.connect_button.configure(state="disabled")
            self.sock.close()
        self.sock = None

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "connected":
                    self.sock = value
                    self.connect_button.configure(text="Отключиться", state="normal")
                elif kind == "disconnected":
                    self.bot_names=list(RIVALS[1:4])
                    if self.bot_dialog and self.bot_dialog.winfo_exists():
                        self.bot_dialog.destroy()
                    self.pending_login = None
                    self.room = None
                    self.leave_button.configure(state="disabled")
                    for popup in (self.browser,self.scores):
                        if popup and popup.window.winfo_exists():
                            popup.window.destroy()
                    self.browser=self.scores=None
                    self.close_view()
                    self.sock = None
                    self.set_permissions(False, False, True)
                    self.player_id = None
                    self.match = None
                    self.ready = False
                    self.connect_button.configure(text="Подключиться", state="normal")
                    self.roster.delete(0, "end")
                elif kind == "error":
                    self.status.set(value)
                else:
                    self.message(value)
        except queue.Empty:
            pass
        except (OSError, ValueError, RuntimeError, KeyError, tk.TclError) as error:
            self.fail_race(error)
        if self.engine:
            try:
                self.engine.poll(self.send, self.view.show)
            except (OSError, ValueError, RuntimeError, tk.TclError) as error:
                self.fail_race(error)
        if self.game and self.game.poll() is not None:
            self.game = None
        self.set_music(self.engine is None and self.game is None)
        self.root.after(6 if self.engine else 12, self.poll)

    def fail_race(self, error):
        self.close_view()
        self.status.set(str(error))
        self.disconnect()

    def message(self, message):
        kind = message.get("type")
        if kind == "welcome":
            self.player_id = message["id"]
            key,password,remember,address=self.pending_login
            self.pending_login=None
            client_auth.save_password(key,password if remember else "")
            preferences.write("address",address)
            self.status.set("Аккаунт создан." if message["created"] else "Вход выполнен.")
        elif kind == "rooms":
            if self.bot_dialog and self.bot_dialog.winfo_exists():
                self.bot_dialog.destroy()
            if self.room:
                self.close_view()
                self.match=None
                self.ready=False
                self.roster.delete(0,"end")
            self.room=None
            self.leave_button.configure(state="disabled")
            self.set_permissions(False,True,False)
            if not self.browser:
                self.browser=Rooms(self.root,self.send,self.show_scores,self.disconnect)
            self.browser.update(message["rooms"])
        elif kind == "leaders":
            if self.scores and self.scores.window.winfo_exists():
                self.scores.update(message)
        elif kind == "lobby":
            if self.browser:
                self.browser.window.destroy()
                self.browser=None
            self.room=message["room"]
            if (self.bot_names!=message["bot_names"] or message["state"]!="waiting" or self.player_id!=message["host"]):
                if self.bot_dialog and self.bot_dialog.winfo_exists():
                    self.bot_dialog.destroy()
            self.bot_names=message["bot_names"]
            self.leave_button.configure(state="normal")
            cfg = message["settings"]
            self.car.set(cfg["car"])
            self.update_limits()
            self.track.set(cfg["track"])
            for key, variable in self.equipment.items():
                variable.set(cfg[key])
            self.choices["laps"].current(cfg["laps"]-1)
            self.choices["bot_mode"].current(BOT_MODES.index(cfg["bot_mode"]))
            self.choices["bot_car"].current(cfg["bot_car"]+1)
            self.bot_models=list(cfg["bot_cars"])
            for key in UPGRADES:
                self.choices[key].current(cfg[key])
            self.taken_colors = {p["color"] for p in message["players"] if p["id"] != self.player_id}
            self.set_permissions(self.player_id == message["host"], True, message["state"] == "waiting")
            self.roster.delete(0, "end")
            for player in message["players"]:
                host = " [админ]" if player["id"] == message["host"] else ""
                ready = "готов" if player["ready"] else "ожидает"
                self.roster.insert("end", f"{player['name']}{host} — {PAINTS[player['color']][0]} — {ready}")
                if player["id"] == self.player_id:
                    self.ready = player["ready"]
                    self.color.set(player["color"])
                    self.show_color()
            for bot in message["bot_names"]:
                self.roster.insert("end", f"{bot} — бот")
            if message["state"] == "waiting" and self.view:
                self.close_view()
                self.status.set("Заезд прерван. Можно собрать новый состав.")
            elif message["state"] == "waiting" and not self.match:
                self.status.set(f"Комната «{message['title']}». Нажмите «Готов».")
        elif kind == "countdown":
            self.status.set(f"Подготовка состава через {message['seconds']:g} с…")
        elif kind == "result_pending":
            self.match = message
            self.status.set("Сервер проверяет результат…")
        elif kind == "match":
            self.match = message
            self.close_view()
            slot = next(s["slot"] for s in message["slots"] if s.get("id") == self.player_id)
            self.set_music(False)
            self.engine = LocalRace(self.runtime, message, slot)
            self.view = RaceWindow(self.root, message, slot, self.send, lambda:self.send({"type":"leave"}))
            self.status.set("Идёт гонка. Закрытие игрового окна завершит ваш заезд.")
        elif kind == "tick" and self.engine and self.match["id"] == message.get("id"):
            self.engine.input_tick(message)
        elif kind == "finish" and self.match and self.match["id"] == message["id"]:
            self.close_view()
            results = sorted(zip(self.match["slots"], message["cars"]), key=lambda row: row[1][3])
            self.status.set("Результаты: " + ", ".join(f"{car[3]}. {slot['name']}" for slot, car in results))
        elif kind in {"error", "race_error"}:
            if self.browser:
                self.browser.info.configure(text=message.get("message","Ошибка сервера"))
            if kind == "race_error":
                self.close_view()
            self.status.set(message.get("message", "Ошибка сервера"))

    def close_view(self):
        if self.engine:
            self.engine.close()
            self.engine = None
        if self.view:
            self.view.settings.save()
            self.view.window.destroy()
            self.view = None

    def play_solo(self):
        if self.game and self.game.poll() is None:
            self.status.set("Гонка уже запущена.")
            return
        try:
            cfg = self.selected_settings()
            exe = self.runtime / "DreeRally.exe"
            if not exe.exists():
                raise ValueError("Сначала соберите движок и выполните scripts/Bootstrap.ps1")
            log = (self.runtime / "game.log").open("w", encoding="utf-8")
            try:
                self.set_music(False)
                try:
                    solo_name=nickname(self.name.get().strip())
                except ValueError:
                    solo_name="PLAYER"
                if solo_name in RIVALS:
                    raise ValueError("Это имя классического соперника. Выберите другой ник.")
                cfg, rivals = draw_grid(cfg, {solo_name}, secrets.SystemRandom())
                self.game = subprocess.Popen([str(exe), "-window", "--quick-race", *race_args(cfg),
                                              *paint_args(grid_colors([self.color.get()])),
                                              "--rivals","0",*map(str,rivals[:3])],env={**os.environ,"DRMP_NAME0":solo_name},
                                             cwd=self.runtime, stdout=log, stderr=subprocess.STDOUT,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            finally:
                log.close()
            self.status.set(f"{TRACKS[cfg['track']-1]} — {CARS[cfg['car']]}, игрок + 3 бота.")
        except (OSError, ValueError, tk.TclError) as error:
            messagebox.showerror("Запуск гонки", str(error))

    def heartbeat(self):
        if self.sock:
            self.send({"type": "ping"})
        self.root.after(10000, self.heartbeat)

    def save_name(self):
        name = self.name.get().strip()
        if 1 <= len(name) <= 16 and all(ch.isprintable() for ch in name) and name != self.saved_name:
            preferences.write("nickname", name)
            self.saved_name = name

    def close(self):
        self.save_name()
        self.window_settings.save()
        self.set_music(False)
        self.close_view()
        self.disconnect()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, default=ROOT / "Client")
    args = parser.parse_args()
    root = tk.Tk()
    Client(root, args.runtime)
    root.mainloop()


if __name__ == "__main__":
    main()
