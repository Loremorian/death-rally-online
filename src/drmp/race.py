"""Coordinate a race by broadcasting ordered inputs for fixed 70 Hz Dree ticks."""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
TICK_RATE = 70
MAX_TICKS = 2 * 3600 * TICK_RATE
PROTOCOL = 8


class Race:
    def __init__(self, match, players, send):
        self.match = match
        self.players = list(players)
        self.send = send
        self.history = bytearray()
        self.keys = bytearray(4)
        self.loaded = set()
        self.tick = 0
        self.confirmed = [0] * len(self.players)
        self.checks = {}
        self.finished = {}
        self.last = None
        self.damage = None
        self.cash_units = None
        self.progress = None
        self.agreed_tick = 0
        self.crossings = [[0,0] for _ in range(4)]
        self.laps = [[0,0] for _ in range(4)]
        self.error = None
        self.sent_tick = 0
        self.sent_keys = 0

    def compact_tick(self, flush=False):
        # TCP preserves race boundaries and ordering. Any skipped ticks keep
        # the previous keys. A change always applies to the final tick only.
        keys = sum(key << (7*i) for i, key in enumerate(self.keys))
        changed = keys != self.sent_keys
        if self.tick == self.sent_tick or not (changed or flush or self.tick - self.sent_tick >= 3):
            return None
        packet = {"type":"t", "t":self.tick}
        if changed:
            packet["k"] = keys
        self.sent_tick, self.sent_keys = self.tick, keys
        return json.dumps(packet,separators=(",",":")).encode() + b"\n"

    def report(self, player, msg):
        if msg.get("id") != self.match["id"]:
            raise ValueError("Wrong race")
        index = self.players.index(player)
        kind = msg["type"]
        if kind == "loaded":
            self.loaded.add(index)
            return
        if index not in self.loaded or index in self.finished:
            raise ValueError("Unexpected race report")
        tick, digest, cars = msg.get("tick"), msg.get("hash"), msg.get("cars")
        if (type(tick) is not int or not 1 <= tick <= self.tick or
                type(digest) is not int or not 0 <= digest <= 0xffffffff or
                not isinstance(cars, list) or len(cars) != 4 or
                any(not isinstance(car, list) or len(car) != 5 or
                    any(type(n) is not int or abs(n)>65535 for n in car) for car in cars)):
            raise ValueError("Invalid race state")
        laps = msg.get("laps")
        limit = self.match["settings"]["laps"]
        if (not isinstance(laps, list) or len(laps) != 4 or
                any(not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int for n in pair)
                    or not 0 <= pair[0] <= limit or not 0 <= pair[1] <= tick
                    or bool(pair[0]) != bool(pair[1]) for pair in laps)
                or sorted(car[3] for car in cars) != [1, 2, 3, 4]
                or any(not 1 <= car[2] <= limit or car[4] not in (0, 1) for car in cars)):
            raise ValueError("Invalid lap or position report")
        if kind == "checkpoint":
            if tick != self.confirmed[index] + TICK_RATE:
                raise ValueError("Unexpected checkpoint")
            self.confirmed[index] = tick
            group = self.checks.setdefault(tick, {})
        else:
            if index in self.finished or not self.confirmed[index] <= tick < self.confirmed[index]+TICK_RATE or tick < 300:
                raise ValueError("Unexpected finish")
            group = self.finished
        cash_units = None
        damage = None
        progress = None
        if kind=="done" and self.match.get("mode")=="career":
            progress = msg.get("progress")
            if not isinstance(progress,list) or len(progress)!=4 or any(
                    type(pos) is not int or not (car[2]-1)*65536 <= pos <= car[2]*65536
                    for pos,car in zip(progress,cars)):
                raise ValueError("Некорректный отчёт о дистанции.")
            cash_units = msg.get("cash_units")
            if not isinstance(cash_units,list) or len(cash_units)!=4 or any(
                    type(n) is not int or not 0<=n<=10*(16+tick//60) for n in cash_units):
                raise ValueError("Некорректный отчёт о собранных деньгах.")
            damage = msg.get("damage")
            if not isinstance(damage,list) or len(damage)!=4 or any(type(d) is not int or not 0<=d<=100 for d in damage):
                raise ValueError("Некорректные повреждения машин.")
        group[index] = (tick, digest, cars, laps, damage, cash_units, progress)
        if any(state != group[index] for state in group.values()):
            self.error = f"Рассинхронизация на такте {tick}. Заезд остановлен."
        elif len(group) == len(self.players):
            for i, (count, crossing) in enumerate(laps):
                old_count, previous = self.crossings[i]
                if [count,crossing] == self.crossings[i]:
                    continue
                if count != old_count+1 or not max(self.agreed_tick,190) < crossing <= tick:
                    self.error = f"Неверная последовательность кругов на такте {tick}."
                    return
                duration = crossing - (previous or 190)
                best = self.laps[i][1]
                self.laps[i] = [count,min(best,duration) if best else duration]
            self.agreed_tick = tick
            self.crossings = laps
            self.last = cars
            if kind=="done":
                self.damage = damage
                self.cash_units = cash_units
                self.progress = progress
            if kind == "checkpoint":
                del self.checks[tick]

    async def run(self):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 40
        while len(self.loaded) < len(self.players):
            if loop.time() > deadline:
                raise RuntimeError("Истекло время загрузки трассы на клиенте.")
            await asyncio.sleep(.025)
        next_tick = loop.time()
        progress = next_tick
        compact = [p for p in self.players if getattr(p, "compact_ticks", False)]
        legacy = [p for p in self.players if not getattr(p, "compact_ticks", False)]
        while True:
            if self.error:
                raise RuntimeError(self.error)
            if len(self.finished) == len(self.players):
                return self.last
            now = loop.time()
            # Bound the lead over the slowest engine to fit its local input ring.
            if self.finished or self.tick - min(self.confirmed) >= 3*TICK_RATE:
                if compact and self.sent_tick < self.tick:
                    # No additional simulation tick here. Flush a pending run
                    # with exactly the keys that were sampled on its last tick.
                    pending = json.dumps({"type":"t","t":self.tick},separators=(",",":")).encode()+b"\n"
                    self.sent_tick = self.tick
                    for player in compact:
                        self.send(player.writer, pending)
                if now - progress > 12:
                    raise RuntimeError("Клиент перестал подтверждать такты гонки.")
                next_tick = now
                await asyncio.sleep(.01)
                continue
            progress = now
            if self.tick >= MAX_TICKS:
                raise RuntimeError("Истекло максимальное время заезда.")
            self.tick += 1
            self.history.extend(self.keys)
            if compact:
                packet = self.compact_tick(flush=self.tick == 1 or self.tick % TICK_RATE == 0)
                if packet:
                    for player in compact:
                        self.send(player.writer, packet)
            if legacy:
                packet = json.dumps(dict(type="tick", id=self.match["id"], tick=self.tick,
                                         keys=list(self.keys))).encode() + b"\n"
                for player in legacy:
                    self.send(player.writer, packet)
            next_tick = max(next_tick + 1/TICK_RATE, now - .05)
            await asyncio.sleep(max(0, next_tick - loop.time()))
