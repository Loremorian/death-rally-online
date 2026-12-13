"""TLS account service, room directory and independent four-car races."""
import argparse
import asyncio
from collections import Counter, OrderedDict
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import time

from .accounts import Accounts
from .career import Career
from .lan import lan_addresses
from .race import ROOT, PROTOCOL
from .replay import Verifier
from .room import Player, Room
from .meet import Meet
from .server_tls import server_context
from .settings import CARS, TRACKS, BOT_MODES, PAINTS, nickname

log = logging.getLogger("drmp.server")


class Limits:
    def __init__(self):
        self.entries = OrderedDict()

    def take(self, key, maximum, seconds):
        now = time.monotonic()
        while self.entries and next(iter(self.entries.values()))[0] <= now:
            self.entries.popitem(last=False)
        expiry, used = self.entries.get(key, (now + seconds, 0))
        if used >= maximum or key not in self.entries and len(self.entries) >= 8192:
            raise ValueError("Слишком много попыток. Попробуйте позже.")
        self.entries[key] = (expiry, used+1)


class Server:
    def __init__(self, db, tls, *, assets=None, countdown=0, client_version=None, verifier=None, **defaults):
        self.db, self.tls, self.assets = db, tls, assets
        self.client_version = client_version
        self.defaults = dict(defaults, countdown=countdown, assets=assets)
        self.rooms, self.members, self.online = {}, {}, {}
        self.meets, self.visitors = {}, {}
        self.tasks, self.connections = set(), set()
        self.connection_counts = Counter()
        self.connection_limits = Limits()
        self.auth_limits, self.reg_limits = Limits(), Limits()
        self.update_pending = False
        self.last_directory = None
        self.verifier = verifier
        self.reconnect_seconds = 30
        self.reservations = {}
        self.career_busy = {}
        self.race_tasks = set()
        self.closing = False
        self.cached_stats = {}
        self.stats_expiry = 0
        self.stats_task = None
        self.stats_waiters = set()

    async def listen(self, host="127.0.0.1", port=27960):
        self.server = await asyncio.start_server(self.handle, host, port, ssl=self.tls,
                                                 ssl_handshake_timeout=6, limit=4096, backlog=64)
        return self.server.sockets[0].getsockname()[1]

    async def close(self):
        self.closing = True
        self.server.close()
        rooms = set(self.rooms.values()) | {heat for meet in self.meets.values() for heat in meet.heats}
        tasks = set(self.race_tasks)
        tasks.update(room.start_task for room in rooms if room.start_task)
        for writer in list(self.connections):
            writer.close()
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)
        await self.server.wait_closed()
        for room in rooms:
            room.cancel_start()
            room.stop_race()
        for task in tasks:
            task.cancel()
        for meet in self.meets.values():
            meet.close()
        for _, timer in self.reservations.values():
            timer.cancel()
        self.reservations.clear()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.stats_task:
            await self.stats_task
        self.db.db.close()

    def directory(self):
        rows=[dict(id=r.id,title=r.title,state=r.state,players=len(r.players),track=r.settings["track"],
                   mode=r.mode,room_type=r.room_type) for r in self.rooms.values() if r.state=="waiting"]
        rows.extend(dict(id=m.id,title=m.title,state="waiting",players=len(m.players),track=m.heats[0].settings["track"],
                         mode="career",room_type="Career") for m in self.meets.values() if len(m.players)<12 and
                    any(m.accepts(h) for h in m.heats))
        return dict(type="rooms",rooms=rows)

    def presence(self):
        racing = sum(p.id in self.members and self.members[p.id].state=="racing" for p in self.online.values())
        registered = self.db.db.execute("SELECT count(*) FROM players").fetchone()[0]
        return {"online": len(self.online), "racing": racing, "registered": registered}

    def publish_presence(self):
        counts = self.presence()
        for player in self.online.values():
            if player.last_presence is not None and player.last_presence != counts:
                Room.send(player.writer, {"type": "presence", **counts})
                player.last_presence = counts

    def directory_changed(self):
        if not self.closing and not self.update_pending:
            self.update_pending = True
            asyncio.get_running_loop().call_soon(self.publish)

    def publish(self):
        self.update_pending = False
        self.publish_presence()
        packet = self.directory()
        if packet == self.last_directory:
            return
        self.last_directory = packet
        room_update = {"type": "directory_update", "rooms": packet["rooms"]}
        for player in self.online.values():
            if player.id not in self.members and player.id not in self.visitors:
                Room.send(player.writer, packet)
            elif player.last_presence is not None:
                Room.send(player.writer, room_update)

    def leave(self, p, stay=False):
        room = self.members.get(p.id)
        if room and room.finish_locked and not self.closing:
            # A grace timer may fire while the trusted replay is queued.
            # Keep the seat until run_race has committed or rejected the result.
            return
        reservation = self.reservations.pop(p.name, None)
        if reservation:
            reservation[1].cancel()
        room = self.members.pop(p.id, None)
        if room:
            departing=room.meet and room.state=="countdown" and not room.previous
            boarding=room.state=="boarding" or bool(departing)
            abandoned=room.state in ("racing","countdown","boarding")
            room.clear_rematch()
            log.info("leave room=%s player=%s state=%s match=%s",room.id,p.name,room.state,
                     room.race.match["id"] if room.race else "-")
            room.players.pop(p.id)
            if room.race and (room.players or (room.meet and room.race.tick > 190 and not self.closing)):
                room.race.detach(p)
                room.race.forfeited.add(p.name)
                if not room.players:
                    room.race.abandoned = True
            else:
                room.stop_race()
                room.cancel_start()
                room.state = "boarding" if boarding and room.players else "waiting"
                for remaining in room.players.values():
                    if not (boarding and room.meet.players_first):
                        remaining.ready = boarding
            if room.players and (departing or (boarding and room.meet.players_first and room.all_ready())):
                room.meet.launch(room)
            if not room.players and room.meet is None:
                self.rooms.pop(room.id,None)
            elif not room.players:
                if abandoned and not room.race: room.meet.next_board(room)
            room.broadcast(room.roster())
        p.ready = False
        meet=self.visitors.get(p.id)
        if meet:
            if not stay:
                self.visitors.pop(p.id)
                meet.players.pop(p.id)
                for heat in meet.heats:
                    if heat.state=="boarding":
                        heat.broadcast(heat.roster())
            if not meet.players:
                meet.close()
                self.meets.pop(meet.id,None)

            meet.notify()

    def disconnect(self, player):
        room = self.members.get(player.id)
        if self.closing or not room or not room.race:
            self.leave(player)
            return
        if not room.settling and not room.race.cutoff_state and room.race.players.index(player) not in room.race.finished:
            room.race.detach(player)
        timer = asyncio.get_running_loop().call_later(self.reconnect_seconds, self.leave, player)
        self.reservations[player.name] = (player, timer)
        self.directory_changed()

    def read_stats(self):
        uri = Path(self.db.path).resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            con.execute("BEGIN")
            return Career.read_stats(con, 0)
        finally:
            con.close()

    async def refresh_stats(self):
        try:
            if self.db.path == ":memory:":
                result = self.db.career.stats(0)
            else:
                result = await asyncio.to_thread(self.read_stats)
            self.cached_stats = result
            self.stats_expiry = time.monotonic() + 5
        except sqlite3.Error:
            log.exception("stats_read_failed")
            result = dict(type="error", message="Не удалось прочитать статистику.")
        finally:
            self.stats_task = None
        for name, player_id in self.stats_waiters:
            player = self.online.get(name)
            if player and player.id == player_id:
                Room.send(player.writer, {**result, "online": len(self.online)})
        self.stats_waiters.clear()

    def action(self, p, msg):
        kind = msg.get("type")
        room = self.members.get(p.id)
        if not isinstance(kind,str):
            raise ValueError("Некорректная команда.")
        if kind in ("shop", "heat", "start_round") and p.name in self.career_busy:
            raise ValueError("Дождитесь проверки предыдущего карьерного заезда.")
        if kind == "leaders":
            Room.send(p.writer,self.db.leaders(msg.get("track"),msg.get("car")))
        elif kind == "profile":
            target = nickname(msg.get("name"))
            profile = self.db.profile(target)
            if profile["found"] and target!=p.name:
                profile["duel"] = self.db.career.duel(p.name,target)
            Room.send(p.writer,profile)
        elif kind == "news":
            Room.send(p.writer,self.db.career.news())
        elif kind == "server_stats":
            if time.monotonic() < self.stats_expiry:
                Room.send(p.writer, {**self.cached_stats, "online": len(self.online)})
            else:
                self.stats_waiters.add((p.name, p.id))
                if self.stats_task is None:
                    self.stats_task = asyncio.create_task(self.refresh_stats())
        elif kind == "garage_ack":
            with self.db.db:
                self.db.career.acknowledge_notice(p.name,msg.get("race"))
            Room.send(p.writer,self.db.career.view(p.name))
        elif kind in ("garage","shop"):
            if kind=="shop":
                if room and (room.state!="waiting" or p.ready):
                    raise ValueError("Снимите готовность, чтобы изменить машину.")
                with self.db.db:
                    self.db.career.purchase(p.name,msg)
                if room and room.mode=="career":
                    room.broadcast(room.roster())
            garage=self.db.career.view(p.name)
            if kind=="shop":
                garage["purchased"]=msg["item"]
            Room.send(p.writer,garage)
        elif kind == "avatar":
            if room and room.state != "waiting":
                raise ValueError("Настройки доступны до старта.")
            self.db.save_avatar(p.name, msg.get("avatar"))
            p.avatar = msg["avatar"]
            Room.send(p.writer, {"type":"avatar", "avatar":p.avatar})
            if room:
                room.broadcast(room.roster())
        elif kind=="players_first" and p.id in self.visitors:
            self.visitors[p.id].set_players_first(p,msg.get("value"))
        elif kind=="clear_bots" and p.id in self.visitors:
            self.visitors[p.id].clear_bots(p,msg.get("tier"))
        elif kind=="start_round" and p.id in self.visitors:
            meet=self.visitors[p.id]
            if p.id!=next(iter(meet.players),None):
                raise ValueError("Только админ комнаты может начать заезды.")
            if meet.players_first:
                raise ValueError("Каждый участник подтверждает готовность в своей лиге.")
            if not room:
                meet.signup(p,msg.get("tier"),msg.get("track"),msg.get("paint"))
            elif room.state!="boarding":
                raise ValueError("Запись закрыта.")
            meet.start_round(p)
        elif kind=="heat" and not room and p.id in self.visitors:
            self.visitors[p.id].signup(p,msg.get("tier"),msg.get("track"),msg.get("paint"))
        elif kind=="board" and p.id in self.visitors and (not room or room.state in ("waiting","boarding")):
            self.leave(p,stay=True)
        elif kind == "leave":
            if room and room.finish_locked:
                if "race" in msg:
                    return
                raise ValueError("Сервер проверяет результат…")
            if "race" in msg:
                # An action from a closing race window applies only to that live race.
                if (not room or not room.race or room.race.match["id"] != msg["race"]
                        or room.race.players.index(p) in room.race.finished):
                    return
            self.leave(p)
            Room.send(p.writer,self.directory())
        elif kind == "ping":
            seq = msg.get("seq")
            reply = {"type":"pong"}
            if type(seq) is int and 0 <= seq <= 2147483647:
                reply["seq"] = seq
            Room.send(p.writer, reply)
        elif not room and p.id not in self.visitors and kind in ("create","join"):
            if kind == "create":
                title = msg.get("title") or p.name
                if (not isinstance(title,str) or not 1 <= len(title.strip()) <= 32
                        or not title.isprintable() or len(self.rooms)+len(self.meets)>=32):
                    raise ValueError("Не удалось создать комнату. Название — до 32 знаков.")
                rid = secrets.token_hex(4)
                mode = msg.get("mode","arcade")
                if mode not in ("arcade","career"):
                    raise ValueError("Неизвестный режим комнаты.")
                if mode=="career":
                    meet=Meet(self,rid,title.strip(),self.db.career.active(p.name)["car"])
                    self.meets[rid]=meet
                    meet.enter(p)
                    return
                room = Room(self, rid, title.strip(), mode=mode, **self.defaults)
                self.rooms[rid] = room
            else:
                rid = msg.get("room")
                if isinstance(rid,str) and rid in self.meets:
                    self.meets[rid].enter(p)
                    return
                room = self.rooms.get(rid) if isinstance(rid,str) else None
                if not room or len(room.players)>=4 or room.state != "waiting":
                    raise ValueError("Комната недоступна.")
            used = {other.color for other in room.players.values()}
            if p.color in used:
                p.color = next(i for i in range(len(PAINTS)) if i not in used)
            if room.asset_hash and room.asset_hash != p.assets:
                raise ValueError("Версия игровых файлов отличается от комнаты.")
            room.asset_hash = p.assets
            room.clear_rematch()
            room.players[p.id] = p
            self.members[p.id] = room
            log.info("%s room=%s player=%s count=%d",kind,room.id,p.name,len(room.players))
            room.broadcast(room.roster())
        elif room:
            room.action(p,msg)
            if kind in ("settings","color","ready","reset","start","loaded","done"):
                log.info("action=%s room=%s player=%s tick=%s ready=%s color=%d settings=%s",
                         kind,room.id,p.name,room.race.tick if room.race else 0,p.ready,p.color,
                         room.settings if kind=="settings" else "-")
            if kind=="input":
                log.debug("input room=%s match=%s player=%s tick=%d keys=%d",room.id,room.race.match["id"],
                          p.name,room.race.tick,msg["keys"])
            elif kind=="checkpoint":
                log.debug("checkpoint room=%s match=%s player=%s tick=%d hash=%d cars=%s laps=%s",
                          room.id,room.race.match["id"],p.name,msg["tick"],msg["hash"],msg["cars"],msg["laps"])
        else:
            raise ValueError("Сначала выберите комнату.")

    async def record(self, room, race, cars):
        cfg = race.match["settings"]
        if cfg.get("unlimited_mines") or cfg.get("unlimited_turbo"):
            return race.classified_cars(cars), {}
        if self.verifier is None:
            raise RuntimeError("Серверный движок проверки не настроен. Результат не записан.")
        forfeited = frozenset(race.forfeited)
        try:
            verified = await self.verifier.check(race)
        except (ValueError, OSError, TimeoutError) as exc:
            log.warning("verification_failed match=%s reason=%r", race.match["id"], exc)
            raise RuntimeError("Сервер не подтвердил результат заезда. Начисления отменены.") from exc
        if race.abandoned:
            self.db.abandon(race.match, verified["damage"])
            return None, {}
        _, _, cars, _, damage, cash, progress = verified["finish"]
        cars = race.classified_cars(cars, forfeited)
        receipts = self.db.finish(race.match,cars,verified["best_laps"],damage,cash,progress,
                                  forfeited=forfeited)
        log.info("finish room=%s match=%s tick=%s human_reports=%d cars=%s laps=%s",
                 room.id,race.match["id"],race.tick,len(race.players),cars,race.laps)
        return cars, receipts

    async def read(self, reader, timeout):
        data = await asyncio.wait_for(reader.readline(), timeout)
        if not data:
            raise EOFError
        if len(data)>4096 or not data.endswith(b"\n"):
            raise ValueError("Слишком длинное сообщение.")
        try:
            msg = json.loads(data)
        except (ValueError, RecursionError):
            raise ValueError("Некорректный JSON.") from None
        if not isinstance(msg,dict):
            raise ValueError("Ожидался объект.")
        return msg

    async def handle(self, reader, writer):
        ip = writer.get_extra_info("peername")[0]
        task = asyncio.current_task()
        player = None
        self.tasks.add(task)
        self.connections.add(writer)
        self.connection_counts[ip] += 1
        try:
            if len(self.connections)>256:
                raise ValueError("Сервер заполнен.")
            if self.connection_counts[ip] > 32:
                raise ValueError("Слишком много соединений с одного адреса.")
            self.connection_limits.take(ip, 120, 60)
            hello = await self.read(reader,20)
            if hello.get("type")!="hello" or hello.get("version")!=PROTOCOL:
                raise ValueError("Обновите клиент игры.")
            try:
                required = self.client_version.read_text(encoding="ascii").strip() if isinstance(self.client_version,Path) else self.client_version
            except (OSError, UnicodeError):
                raise ValueError("На сервере не настроена версия клиента.")
            if not isinstance(required,str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:[0-9]|1[0-7])\.(?:[0-9]|1[0-7])-r(?:[1-9]|1[0-7])",required):
                raise ValueError("На сервере неверно настроена версия клиента.")
            if hello.get("client_version") != required:
                url = "https://github.com/Loremorian/death-rally-online/releases/latest"
                log.info("client_version_rejected ip=%s required=%s", ip, required)
                Room.send(writer, dict(type="error", code="client_version", required_version=required,
                    update_url=url, message=f"Обновите клиент игры до {required}: {url}"))
                return
            assets=hello.get("assets")
            if not isinstance(assets,str) or not re.fullmatch("[0-9a-f]{64}",assets) or self.assets and assets!=self.assets:
                raise ValueError("Версия игровых файлов не совпадает.")
            name = nickname(hello.get("name"))
            self.auth_limits.take(("ip",ip),40,60)
            self.auth_limits.take(("name",name),12,60)
            self.db.check_player_name(name)
            if not self.db.db.execute("SELECT 1 FROM players WHERE name=?",(name,)).fetchone():
                self.reg_limits.take(ip,20,3600)
            created = await self.db.login(name,hello.pop("password",None))
            if name in self.online:
                raise ValueError("Этот игрок уже в сети.")
            color = hello.get("color",0)
            reservation = self.reservations.get(name)
            if reservation and assets != reservation[0].assets:
                raise ValueError("Для возврата нужны те же игровые файлы.")
            if reservation:
                player, timer = self.reservations.pop(name)
                timer.cancel()
                player.writer = writer
            else:
                player = Player(secrets.token_hex(8),name,writer,color if type(color) is int and 0<=color<len(PAINTS) else 0,assets)
            self.online[name] = player
            with self.db.db:
                self.db.career.peak(len(self.online))
            player.compact_ticks = hello.get("compact_ticks") is True
            log.info("%s player=%s ip=%s", "register" if created else "login",name,ip)
            welcome = dict(type="welcome", id=player.id, version=PROTOCOL, created=created)
            player.avatar = self.db.avatar(name)
            welcome["avatar"] = player.avatar
            if hello.get("presence") is True:
                player.last_presence = self.presence()
                welcome["presence"] = player.last_presence
            Room.send(writer,welcome)
            if reservation:
                room = self.members[player.id]
                Room.send(writer, room.roster())
                if room.finish_locked:
                    Room.send(writer, {**room.race.match, "type":"result_pending"})
                else:
                    room.race.rejoin(player)
                    Room.send(writer, room.race.match)
            else:
                Room.send(writer,self.directory())
            self.publish_presence()
            budget = Limits()
            while True:
                msg=await self.read(reader,45)
                room=self.members.get(player.id)
                racing = bool(room and room.race)
                budget.take("race" if racing else "lobby",120 if racing else 24,1)
                try:
                    self.action(player,msg)
                except ValueError as exc:
                    log.info("rejected player=%s room=%s reason=%s",name,room.id if room else "-",exc)
                    Room.send(writer,dict(type="error",message=str(exc)))
                await asyncio.wait_for(writer.drain(),5)
        except (ValueError, TimeoutError) as exc:
            log.info("connection_rejected ip=%s reason=%s",ip,exc)
            Room.send(writer,dict(type="error",message=str(exc) or "Время ожидания истекло."))
        except (EOFError,OSError):
            pass
        finally:
            if player:
                self.online.pop(player.name,None)
                self.disconnect(player)
                self.publish_presence()
                log.info("disconnect player=%s ip=%s",player.name,ip)
            writer.close()
            self.connections.discard(writer)
            self.tasks.discard(task)
            self.connection_counts[ip] -= 1
            if not self.connection_counts[ip]:
                del self.connection_counts[ip]


async def run(args):
    directory = args.data_dir
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    handler = RotatingFileHandler(directory/"server.log", maxBytes=5*1024*1024, backupCount=5, encoding="utf8")
    formatter=logging.Formatter("%(asctime)sZ %(levelname)s %(name)s %(message)s")
    formatter.converter=time.gmtime
    handler.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO,handlers=[handler])
    logging.getLogger("drmp").setLevel(logging.DEBUG if args.debug else logging.INFO)
    tls, fingerprint=server_context(directory,args.cert,args.key)
    runtime = args.race_runtime or next((p for p in (ROOT/"Client",ROOT/"runtime-dree",ROOT.parent/"Client") if (p/"DreeRally.exe").is_file()), None)
    verifier = Verifier(runtime, args.windows_verifier) if runtime else None
    if verifier is None:
        raise ValueError("Укажите --race-runtime с доверенной папкой Client для проверки заездов.")
    assets = json.loads((runtime/"assets.json").read_text(encoding="utf-8"))["sha256"]
    manifest = ROOT/"assets.json"
    if manifest.is_file() and json.loads(manifest.read_text(encoding="utf-8"))["sha256"] != assets:
        raise ValueError("Манифест сервера отличается от сборки проверочного движка.")
    hub=Server(Accounts(directory/"players.sqlite3"),tls,assets=assets,verifier=verifier,client_version=args.client_version,track=args.track,laps=args.laps,
               car=args.car,bot_mode=args.bot_mode)
    port=await hub.listen(args.bind,args.port)
    print(f"DRMP TLS: {args.bind}:{port}",flush=True)
    for ip in lan_addresses() if args.bind=="0.0.0.0" else [args.bind]:
        print(f"Адрес для подключения: {ip}:{port}",flush=True)
    print(f"SHA-256: {fingerprint}\nДанные и журнал: {directory}",flush=True)
    server_version = ROOT/"server-version.txt"
    if not server_version.exists() and not getattr(sys, "frozen", False):
        server_version = ROOT/"SERVER_VERSION"
    if server_version.is_file():
        print(f"Сервер: {server_version.read_text(encoding='ascii').strip()}",flush=True)
    log.info("startup bind=%s port=%d protocol=%d assets=%s",args.bind,port,PROTOCOL,assets)
    try:
        await hub.server.serve_forever()
    finally:
        await hub.close()
        log.info("shutdown")


def main():
    if "--verify-race" in sys.argv[1:]:
        from .replay import worker
        worker()
        return
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=27960)
    parser.add_argument("--race-runtime",type=Path,help="Доверенная папка Client с DreeRally.exe и игровыми файлами")
    parser.add_argument("--windows-verifier",type=Path,help="Linux: Dree-Server.exe этой версии для Wine")
    parser.add_argument("--track",type=int,choices=range(1, len(TRACKS) + 1),default=1)
    parser.add_argument("--laps",type=int,choices=range(1,21),default=4)
    parser.add_argument("--car",type=int,choices=range(len(CARS)),default=0)
    parser.add_argument("--bot-mode",choices=BOT_MODES,default="original")
    parser.add_argument("--data-dir",type=Path,default=Path(os.environ.get("LOCALAPPDATA") or Path.home()/".local/share")/"DreeRally"/"server")
    parser.add_argument("--cert",type=Path)
    parser.add_argument("--key",type=Path)
    parser.add_argument("--debug",action="store_true")
    default_version = ROOT/"client-version.txt"
    if not getattr(sys, "frozen", False) and not default_version.exists():
        default_version = ROOT/"VERSION"
    parser.add_argument("--client-version",type=Path,default=default_version)
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
