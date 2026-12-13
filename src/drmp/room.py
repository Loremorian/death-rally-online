"""One independently scheduled four-car room."""
import asyncio
from dataclasses import dataclass
import json
import logging
import secrets
import sqlite3

from .race import Race
from .settings import CARS, TRACKS, PAINTS, RIVALS, RIVAL_MODELS, draw_grid, draw_random_grid, grid_colors, validate
from .career import TRACK_POOLS, PRIZES, PICKUP_VALUE

log = logging.getLogger("drmp.room")


@dataclass
class Player:
    id: str
    name: str
    writer: asyncio.StreamWriter
    color: int
    assets: str
    ready: bool = False
    last_presence: dict[str, int] | None = None
    compact_ticks: bool = False
    avatar: int = 0
    paint: int | None = None


class Room:
    def __init__(self, hub, room_id, title, *, mode="arcade", countdown=0, track=1, laps=4, car=0, bot_mode="original", assets=None):
        if not 1 <= track <= len(TRACKS) or not 1 <= laps <= 20 or not 0 <= car < len(CARS):
            raise ValueError("Invalid race settings")
        self.hub, self.id, self.title = hub, room_id, title
        self.mode, self.tier = mode, 0
        self.meet=None
        if mode=="career" and track not in TRACK_POOLS[0]:
            track=TRACK_POOLS[0][0]
        self.clear_rematch()
        self.players: dict[str, Player] = {}
        self.asset_hash = assets
        self.state = "waiting"
        self.countdown = countdown
        self.settings = {**validate(dict(track=track, laps=laps, car=car, engine=0, tire=0, armour=0,
                                         bot_mode=bot_mode, bot_same=0)), "weapons": True}
        self.start_task = None
        self.settings_ack = None
        self.race = None
        self.race_task = None
        self.settling = False

    @property
    def host_id(self):
        return next(iter(self.players), None)

    @property
    def finish_locked(self):
        return bool(self.race and (self.settling or self.race.finished or self.race.cutoff_state
                                   or self.race.abandoned))

    @staticmethod
    def send(writer, message):
        if not writer.is_closing():
            if writer.transport.get_write_buffer_size() > 65536:
                writer.close()
            else:
                writer.write(message if isinstance(message, bytes) else
                             json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")

    def broadcast(self, message):
        if message.get("type") in ("lobby","countdown"):
            self.hub.directory_changed()
            if self.meet: self.meet.notify()
        for player in self.players.values():
            self.send(player.writer, message)

    @property
    def room_type(self):
        if self.mode == "career":
            return "Career"
        name = "Arcade"
        if self.settings.get("random_grid"):
            name += "-random"
        if self.settings.get("unlimited_mines") or self.settings.get("unlimited_turbo"):
            name += "-fun"
        return name

    def roster(self):
        drivers = [dict(id=p.id,name=p.name,ready=p.ready,color=p.color,avatar=p.avatar,paint=p.paint)
                   for p in self.players.values()]
        if self.mode=="career":
            for driver in drivers:
                driver["loadout"] = self.hub.db.career.active(driver["name"])
        return {"type": "lobby", "room": self.id, "room_type": self.room_type, "title": self.title, "bot_names": [f"Бот {i+1}" for i in range(4-len(self.players))], "state": self.state, "host": self.host_id,
                "players": drivers, "mode":self.mode, "tier":self.tier,"signed":[RIVALS[i] for i in self.signups] if self.meet else [],
                "tracks":TRACK_POOLS[self.tier] if self.mode=="career" else list(range(1, len(TRACKS) + 1)),
                "players_first":bool(self.meet and self.meet.players_first),
                "meet_host": next(iter(self.meet.players),None) if self.meet else None,
                "prizes": PRIZES[self.tier], "rematch":self.mode == "arcade" and self.previous is not None,
                "bots": 4 - len(self.players), "settings": self.settings,
                "settings_ack": self.settings_ack,
                "capabilities": ["lobby", "network_race", "solo_quick_race"]}

    def clear_rematch(self):
        self.previous = None
        self.votes = set()

    def cancel_start(self):
        if self.start_task:
            self.start_task.cancel()
            self.start_task = None
        if self.state == "countdown":
            self.state = "waiting"

    def all_ready(self):
        return bool(self.players) and all(p.ready for p in self.players.values())

    def begin(self, delay=None):
        if self.state == "waiting" and self.all_ready():
            self.state = "countdown"
            delay = self.countdown if delay is None else delay
            if delay:
                self.broadcast({"type": "countdown", "seconds": delay})
            self.start_task = asyncio.create_task(self.prepare_match(delay))

    async def prepare_match(self, delay):
        try:
            await asyncio.sleep(delay)
            if not self.all_ready():
                self.state = "waiting"
                return
            slots = [{"slot": i, "kind": "human", "id": p.id, "name": p.name, "avatar": p.avatar, "paint":p.paint}
                     for i, p in enumerate(self.players.values())]
            random_grid = self.mode == "arcade" and self.settings.get("random_grid")
            if self.meet:
                cfg = dict(self.settings)
                for s in slots:
                    s["loadout"] = self.hub.db.career.active(s["name"])
                rivals = self.meet.grid(self)
            elif random_grid:
                cfg, rivals, equipment = draw_random_grid(self.settings, slots, secrets.SystemRandom())
            else:
                cfg, rivals = draw_grid(self.settings,{p.name for p in self.players.values()},secrets.SystemRandom())
            if not random_grid and self.previous and self.votes == set(self.players):
                rivals = [s["rival"] for s in self.previous["slots"] if s["kind"]=="bot"]
                cfg["bot_cars"] = list(self.previous["settings"]["bot_cars"])
            if self.mode=="career":
                cfg["bot_cars"] = [RIVAL_MODELS[i] for i in rivals]+[-1]*(3-len(rivals))
            self.clear_rematch()
            slots += [dict(slot=i, kind="bot", rival=rival, name=RIVALS[rival])
                      for i, rival in enumerate(rivals, len(slots))]
            if random_grid:
                for slot, gear in zip(slots, equipment):
                    slot.update(gear)
            match_id = secrets.token_hex(8)
            if self.meet:
                self.apply_supplies(slots, match_id)
            for slot, color in zip(slots, grid_colors([p.color for p in self.players.values()])):
                slot["color"] = color
            self.state = "racing"
            if self.meet:
                cfg["pickup_value"]=PICKUP_VALUE[self.tier]
            match = {"type": "match", "id": match_id, "seed": secrets.randbits(31),
                            "assets": self.asset_hash, "settings": cfg, "slots": slots,
                            "network_gameplay": True,"mode":self.mode,"tier":self.tier}
            log.info("race_start room=%s match=%s seed=%s slots=%s settings=%s", self.id, match["id"], match["seed"], slots, self.settings)
            self.race = Race(match, self.players.values(), self.send)
            if self.meet:
                self.hub.career_busy.update((p.name, match_id) for p in self.players.values())
            self.broadcast(match)
            self.race_task = asyncio.create_task(self.run_race(self.race))
            # The last driver may leave before the career replay finishes.
            # Keep the task alive even when its room disappears from the directory.
            self.hub.race_tasks.add(self.race_task)
            self.race_task.add_done_callback(self.hub.race_tasks.discard)
            self.broadcast(self.roster())
        finally:
            if self.start_task is asyncio.current_task():
                self.start_task = None

    def apply_supplies(self, slots, match_id):
        career=self.hub.db.career
        with career.db:
            for slot in slots:
                if slot["kind"] == "human":
                    model=slot["loadout"]["car"]
                    slot["supplies"]=career.equipped(slot["name"],model)
                    career.db.execute("""INSERT INTO race_supplies
                        SELECT ?,name,car,item FROM supplies WHERE name=? AND car=?""",
                        (match_id,slot["name"],model))
                    career.db.execute("DELETE FROM supplies WHERE name=? AND car=?",(slot["name"],model))
            # Online ranking uses wins. Break ties by car class and classic grid rank.
            def priority(slot):
                bot=slot["kind"]=="bot"
                wins=self.hub.db.profile(slot["name"])["wins"]
                model=RIVAL_MODELS[slot["rival"]] if bot else slot["loadout"]["car"]
                return wins,model,-slot.get("rival",20)
            for buyer in slots:
                if "sabotage" in buyer.get("supplies",()):
                    target=max((s for s in slots if s is not buyer),key=priority)
                    target["sabotage_damage"]=max(target.get("sabotage_damage",0),25+secrets.randbelow(25))

    def release_career(self, race):
        if self.meet:
            for p in race.players:
                if self.hub.career_busy.get(p.name) == race.match["id"]:
                    del self.hub.career_busy[p.name]
            self.hub.db.career.return_supplies(race.match["id"])

    def stop_race(self):
        if self.race_task:
            self.release_career(self.race)
            self.race_task.cancel()
            self.race_task = None
            self.race = None
            self.settling = False

    async def run_race(self, race):
        try:
            cars = await race.run()
            self.settling = True
            cars, receipts = await self.hub.record(self, race, cars)
            if race.abandoned:
                return
            unchanged_grid = len(self.players) == len(race.players)
            self.previous = race.match if self.mode == "arcade" and unchanged_grid else None
            if self.meet:
                self.meet.next_board(self)
            for p in self.players.values():
                self.send(p.writer,{"type":"finish","id":race.match["id"],"cars":cars,
                                    "receipt":receipts.get(p.name)})
        except sqlite3.Error:
            log.exception("results_database_error room=%s match=%s",self.id,race.match["id"])
            self.broadcast({"type":"race_error","message":"Не удалось сохранить результат в базе сервера."})
        except (OSError, RuntimeError) as exc:
            log.warning("race_error room=%s match=%s reason=%s", self.id, race.match["id"], exc)
            self.broadcast({"type": "race_error", "message": str(exc)})
        finally:
            if self.race is race:
                self.release_career(race)
                if self.meet and race.abandoned:
                    self.meet.next_board(self)
                self.race = self.race_task = None
                self.settling = False
                self.state = "waiting"
                for p in list(self.players.values()):
                    p.ready = False
                    if p.name in self.hub.reservations:
                        self.hub.leave(p)
                self.broadcast(self.roster())

    def action(self, player, message):
        kind = message.get("type")
        if self.meet and self.meet.players_first and kind == "ready" and self.state == "boarding":
            if type(message.get("value")) is not bool:
                raise ValueError("ready.value must be boolean")
            player.ready = message["value"]
            if self.all_ready():
                self.meet.launch(self)
            self.broadcast(self.roster())
            return
        if self.meet and kind in ("settings", "ready", "start"):
            raise ValueError("В карьере условия заезда задаёт лига. Запись сразу запускает гонку.")
        if kind == "ping":
            self.send(player.writer, {"type": "pong"})
        elif kind == "input" and self.race:
            keys = message.get("keys")
            if message.get("id") != self.race.match["id"] or type(keys) is not int or not 0 <= keys < 128:
                raise ValueError("Invalid race input")
            index = self.race.players.index(player)
            if index in self.race.active and not self.settling:
                self.race.keys[index] = keys
            elif index in self.race.catching_up and not self.settling:
                self.race.pending_keys[index] = keys
        elif kind in {"loaded", "checkpoint", "done"} and self.race:
            if not self.settling:
                self.race.report(player, message)
        elif kind == "paint" and self.state == "waiting":
            value = message.get("paint")
            if type(value) is not int or not 0<=value<=255:
                raise ValueError("Этот цвет сейчас недоступен.")
            player.paint = value
            self.broadcast(self.roster())
        elif kind == "rematch" and self.mode == "arcade" and self.previous and self.state=="waiting":
            self.votes.add(player.id)
            player.ready = True
            if self.votes == set(self.players):
                self.begin()
            self.broadcast(self.roster())
        elif kind == "color":
            color = message.get("color")
            if (self.state != "waiting" or type(color) is not int or not 0 <= color < len(PAINTS)
                    or any(p.color == color and p is not player for p in self.players.values())):
                self.send(player.writer, self.roster())
                raise ValueError("Этот цвет сейчас недоступен.")
            player.color = color
            player.paint = None
            self.broadcast(self.roster())
        elif kind == "settings":
            if player.id != self.host_id:
                raise ValueError("Only the host can change race settings")
            if self.state != "waiting":
                raise ValueError("Настройки доступны до старта.")
            changes = validate(message.get("settings"))
            if self.mode != "arcade" and changes.get("random_grid"):
                raise ValueError("Random доступен только в аркаде.")
            seq = message.get("seq")
            self.settings_ack = [player.id,seq] if type(seq) is int and 1 <= seq <= 2147483647 else None
            updated = {**changes, "weapons": self.settings["weapons"]}
            if self.settings != updated:
                self.clear_rematch()
                self.settings = updated
                for participant in self.players.values():
                    participant.ready = False
            self.broadcast(self.roster())
        elif kind == "ready" and self.state in {"waiting", "countdown"}:
            value = message.get("value")
            if not isinstance(value, bool):
                raise ValueError("ready.value must be boolean")
            player.ready = value
            if not value:
                self.votes.discard(player.id)
                self.cancel_start()
            if len(self.players) == 4 and self.all_ready():
                self.begin()
            self.broadcast(self.roster())
        elif kind == "start":
            if player.id != self.host_id:
                raise ValueError("Only the host can start with bots")
            if self.state != "waiting" or not self.all_ready():
                raise ValueError("All connected players must be ready")
            self.begin()
            self.broadcast(self.roster())
        elif kind == "reset":
            if player.id != self.host_id:
                raise ValueError("Only the host can reset")
            if self.finish_locked or (self.meet and self.race and self.race.tick > 190):
                raise ValueError("Гонку уже нельзя сбросить.")
            self.stop_race()
            self.clear_rematch()
            self.cancel_start()
            self.state = "waiting"
            for participant in list(self.players.values()):
                participant.ready = False
                if participant.name in self.hub.reservations:
                    self.hub.leave(participant)
            self.broadcast(self.roster())
        else:
            raise ValueError("Command not available in current state")

