"""Coordinate a race by broadcasting ordered inputs for fixed 70 Hz Dree ticks."""
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
TICK_RATE = 70
MAX_TICKS = 2 * 3600 * TICK_RATE
PROTOCOL = 8


class Race:
    def __init__(self, match, players, send):
        self.match = match
        self.players = list(players)
        self.active = set(range(len(self.players)))
        self.catching_up = {}
        self.pending_keys = {}
        self.abandoned = False
        self.replay_deadlines = {}
        self.history = bytearray()
        self.forfeited = set()
        self.finish_window = None
        self.cutoff_state = None
        self.send = send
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

    @staticmethod
    def packed(keys):
        return keys[0] | keys[1]<<7 | keys[2]<<14 | keys[3]<<21

    @staticmethod
    def compact_packet(tick, keys, previous):
        packet = {"type":"t", "t":tick}
        if keys != previous:
            packet["k"] = keys
        return json.dumps(packet,separators=(",",":")).encode() + b"\n"

    def compact_tick(self, flush=False):
        # TCP preserves race boundaries and ordering. Any skipped ticks keep
        # the previous keys. A change always applies to the final tick only.
        keys = self.packed(self.keys)
        if self.tick == self.sent_tick or not (keys != self.sent_keys or flush or self.tick - self.sent_tick >= 3):
            return None
        packet = self.compact_packet(self.tick, keys, self.sent_keys)
        self.sent_tick, self.sent_keys = self.tick, keys
        return packet

    def classified_cars(self, cars, forfeited=None):
        if forfeited is None:
            forfeited = self.forfeited
        if not forfeited:
            return cars
        result = [list(car) for car in cars]
        order = sorted(range(len(cars)), key=lambda i: (
            self.match["slots"][i]["name"] in forfeited, cars[i][3]))
        for place, i in enumerate(order, 1):
            result[i][3] = place
            if self.match["slots"][i]["name"] in forfeited:
                result[i][4] = 0
        return result

    def detach(self, player):
        index = self.players.index(player)
        self.active.discard(index)
        self.catching_up.pop(index, None)
        self.pending_keys.pop(index, None)
        self.replay_deadlines.pop(index, None)
        self.keys[index] = 0
        self.loaded.discard(index)
        self.finished.pop(index, None)
        for tick, group in list(self.checks.items()):
            group.pop(index, None)
            if not group:
                del self.checks[tick]
            elif self.active and self.active <= group.keys():
                self.accept_group("checkpoint", group)
        if self.active and self.active <= self.finished.keys():
            self.accept_group("done", self.finished)

    def rejoin(self, player):
        index = self.players.index(player)
        self.confirmed[index] = 0
        self.catching_up[index] = 0
        self.replay_deadlines[index] = time.monotonic() + 40

    def history_keys(self, tick):
        return self.packed(self.history[4*(tick-1):4*tick]) if tick else 0

    def send_history(self, index):
        start = self.catching_up[index]
        end = min(self.tick, self.confirmed[index] + 2*TICK_RATE)
        player = self.players[index]
        if player.compact_ticks and end > start:
            # A fresh engine starts at zero. Each subsequent batch resumes at
            # the last delivered history key, independent of live input changes.
            previous, sent = self.history_keys(start), start
            batch = bytearray()
            for tick in range(start+1, end+1):
                keys = self.history_keys(tick)
                if keys != previous or tick-sent >= 3 or tick == end or tick % TICK_RATE == 0:
                    batch.extend(self.compact_packet(tick, keys, previous))
                    previous, sent = keys, tick
            self.send(player.writer, bytes(batch))
        elif not player.compact_ticks:
            for tick in range(start + 1, end + 1):
                keys = list(self.history[4*(tick-1):4*tick])
                self.send(player.writer, dict(type="tick", id=self.match["id"], tick=tick, keys=keys))
        self.catching_up[index] = end
        if end == self.tick and self.confirmed[index] >= self.agreed_tick and not self.finished:
            if player.compact_ticks and self.sent_tick < end:
                # Close any unchanged live run for existing receivers only.
                # The returning player already has this tick, even if the
                # live stream now pauses at its outstanding-checkpoint limit.
                last = self.history_keys(end)
                pending = self.compact_packet(end, last, self.sent_keys)
                for i in self.active:
                    if self.players[i].compact_ticks:
                        self.send(self.players[i].writer, pending)
                self.sent_tick, self.sent_keys = end, last
            self.active.add(index)
            self.keys[index] = self.pending_keys.pop(index, 0)
            del self.catching_up[index]
            self.replay_deadlines.pop(index, None)

    def report(self, player, msg):
        if msg.get("id") != self.match["id"]:
            raise ValueError("Wrong race")
        index = self.players.index(player)
        kind = msg["type"]
        if index not in self.active and index not in self.catching_up:
            raise ValueError("Игрок выбыл из гонки.")
        if kind == "loaded":
            if index in self.loaded:
                return
            self.loaded.add(index)
            if index in self.catching_up:
                self.send_history(index)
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
            if index in self.catching_up:
                if tick > self.catching_up[index]:
                    raise ValueError("Unexpected replay checkpoint")
                self.replay_deadlines[index] = time.monotonic() + 12
                self.confirmed[index] = tick
                self.send_history(index)
                if index not in self.active or tick <= self.agreed_tick:
                    return
            self.confirmed[index] = tick
            group = self.checks.setdefault(tick, {})
        else:
            if index not in self.active:
                return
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
        elif self.active <= group.keys():
            self.accept_group(kind, group)

    def accept_group(self, kind, group):
        tick, _, cars, laps, damage, cash_units, progress = next(iter(group.values()))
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
        if kind == "done":
            self.damage, self.cash_units, self.progress = damage, cash_units, progress
        else:
            del self.checks[tick]
            if self.forfeited:
                eligible = [car for car, slot in zip(cars, self.match["slots"])
                            if slot["name"] not in self.forfeited]
                # A parked, forfeited car cannot fulfil Dree's four-car finish
                # condition. Keep the normal five-second finish window for
                # the remaining field, requiring at least one actual finisher.
                if sum(car[4] for car in eligible) >= max(1, len(eligible)-1):
                    if self.finish_window is None:
                        self.finish_window = tick
                    if tick - self.finish_window >= 5*TICK_RATE:
                        self.cutoff_state = next(iter(group.values()))
                else:
                    self.finish_window = None

    async def run(self):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 40
        while self.active - self.loaded:
            if loop.time() > deadline:
                for i in self.active - self.loaded:
                    self.players[i].writer.close()
                deadline = loop.time() + 5
            await asyncio.sleep(.025)
        next_tick = loop.time()
        progress = next_tick
        while True:
            if self.error:
                raise RuntimeError(self.error)
            if self.abandoned or self.cutoff_state or self.active and self.active <= self.finished.keys():
                return self.last
            now = loop.time()
            for i, deadline in list(self.replay_deadlines.items()):
                if time.monotonic() >= deadline:
                    self.players[i].writer.close()
                    del self.replay_deadlines[i]
            if not self.active:
                next_tick = progress = now
                await asyncio.sleep(.025)
                continue
            compact = [self.players[i] for i in self.active if getattr(self.players[i], "compact_ticks", False)]
            legacy = [self.players[i] for i in self.active if not getattr(self.players[i], "compact_ticks", False)]
            # Bound the lead over the slowest engine to fit its local input ring.
            if self.finished or self.tick - min(self.confirmed[i] for i in self.active) >= 3*TICK_RATE:
                if compact and self.sent_tick < self.tick:
                    # No additional simulation tick here. Flush a pending run
                    # with exactly the keys that were sampled on its last tick.
                    pending = json.dumps({"type":"t","t":self.tick},separators=(",",":")).encode()+b"\n"
                    self.sent_tick = self.tick
                    for player in compact:
                        self.send(player.writer, pending)
                if now - progress > 12:
                    for i in self.active:
                        if i not in self.finished and (self.finished or self.tick-self.confirmed[i] >= 3*TICK_RATE):
                            self.players[i].writer.close()
                    progress = now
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
