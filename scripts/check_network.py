"""Loopback races with independent native Dree clients and a data-only server."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import ssl
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.local_race import LocalRace
from check_service import Service

RUNTIME = Path(os.environ.get("DRMP_TEST_RUNTIME", ROOT / "Client")).resolve()


class Driver:
    def __init__(self):
        self.engine = None
        self.images = {}
        self.checks = {}
        self.states = {}
        self.task = None
        self.tick_bytes = 0
        self.compact_packets = self.previous_keys = 0

    def send(self, message):
        self.writer.write(json.dumps(message).encode() + b"\n")
        if message["type"] == "checkpoint":
            self.checks[message["tick"]] = message

    async def join(self, hub, port, slot, name, room):
        self.slot = slot
        self.reader,self.writer,welcome = await hub.client(port,name,json.loads((RUNTIME/"assets.json").read_text())["sha256"],room=room)
        assert welcome["type"]=="welcome",welcome
        self.room=hub.members[welcome["id"]]
        self.task = asyncio.create_task(self.receive())

    async def receive(self):
        while line := await self.reader.readline():
            msg = json.loads(line)
            kind = msg["type"]
            assert "image" not in msg and kind != "frame"
            if kind in {"error", "race_error"}:
                raise RuntimeError(msg)
            if kind == "match":
                self.engine = LocalRace(RUNTIME, msg, self.slot)
            if kind == "tick":
                assert set(msg) == {"type", "id", "tick", "keys"}
                self.tick_bytes += len(line)
                self.engine.input_tick(msg)
            if kind == "t":
                assert 1 <= msg["t"] - self.engine.accepted <= 3
                self.tick_bytes += len(line)
                self.compact_packets += 1
                while self.engine.accepted < msg["t"]:
                    tick = self.engine.accepted + 1
                    if tick == msg["t"]:
                        self.previous_keys = msg.get("k",self.previous_keys)
                    self.engine.input_tick(dict(tick=tick, keys=[(self.previous_keys >> (i*7)) & 127 for i in range(4)]))
            if kind == "finish":
                self.result = msg["cars"]
                return

    def poll(self):
        if self.task.done():
            self.task.result()
        if self.engine:
            self.engine.poll(self.send, self.show)

    def show(self, tick, raw):
        if tick >= 500 and not self.images:
            assert len(set(raw[1024:])) > 12
            self.images[tick] = hashlib.sha256(raw).digest()
        self.states[tick] = self.engine.last["cars"]

    async def close(self):
        if self.engine:
            self.engine.close()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except ssl.SSLError as exc:
            if exc.reason != "APPLICATION_DATA_AFTER_CLOSE_NOTIFY":
                raise
            # A final tick can already be in flight when the test closes its socket.


async def check(hub, port, count, finish=False, settings=None):
    lobby = None
    drivers = []
    try:
        for i in range(count):
            d = Driver()
            await d.join(hub,port,i,f"R{count} P{i}",lobby.id if lobby else None)
            lobby = d.room
            drivers.append(d)
        if settings:
            drivers[0].send(dict(type="settings", settings=settings))
            while not all(lobby.settings[k] == v for k, v in settings.items()):
                for d in drivers:
                    d.poll()
                await asyncio.sleep(.002)
        for d in drivers:
            d.send(dict(type="ready", value=True))
        while not lobby.all_ready():
            await asyncio.sleep(.001)
        if count < 4:
            drivers[0].send(dict(type="start"))
        while not all(d.engine for d in drivers):
            for d in drivers:
                d.poll()
            await asyncio.sleep(.002)
        race = lobby.race
        if settings and settings.get("random_grid"):
            slots = race.match["slots"]
            assert all("loadout" not in player for player in lobby.roster()["players"])
            host_model = slots[0]["loadout"]["car"]
            assert all(0 <= s["loadout"]["car"] <= 5 for s in slots)
            assert all(abs(s["loadout"]["car"] - host_model) <= 1 for s in slots[1:])
            assert all(set(s["supplies"]) <= {"mines", "spikes"} for s in slots)
        elif settings:
            assert all(race.match["settings"][k] == v for k, v in settings.items())
        assert [s["kind"] for s in race.match["slots"]] == ["human"]*count + ["bot"]*(4-count)
        async def advance(tick):
            while not all(tick in d.checks for d in drivers):
                for d in drivers:
                    d.poll()
                await asyncio.sleep(.002)
            states = [d.checks[tick] for d in drivers]
            assert all(s == states[0] for s in states), (tick, states)
            return states[0]["cars"]
        grid = await advance(70)
        assert len({tuple(car[:2]) for car in grid}) == 4, grid
        idle = await advance(280)
        for i, car in enumerate(idle):
            distance = sum(abs(x-y) for x,y in zip(car[:2],grid[i][:2]))
            if i >= count:
                assert distance > 10, (i, distance)
            elif count == 4:
                assert distance <= 2, (i, distance)
        drivers[-1].send(dict(type="input", id=race.match["id"], keys=0x42))
        await advance(350)
        drivers[-1].send(dict(type="input", id=race.match["id"], keys=0))
        tick = 350
        before = idle
        for i,d in enumerate(drivers):
            d.send(dict(type="input", id=race.match["id"], keys=1))
            tick += 70
            moved = await advance(tick)
            assert sum(abs(x-y) for x,y in zip(moved[i][:2],before[i][:2])) > 10
            d.send(dict(type="input", id=race.match["id"], keys=0))
            before = moved
        for d in drivers:
            d.send(dict(type="input", id=race.match["id"], keys=1|8|16|32|64))
        await advance(tick + 210)
        assert len({next(iter(d.images.values())) for d in drivers}) == count
        if finish:
            for d in drivers:
                d.send(dict(type="input", id=race.match["id"], keys=0))
            while not all(hasattr(d,"result") for d in drivers):
                for d in drivers:
                    d.poll()
                await asyncio.sleep(.002)
            assert all(d.result == drivers[0].result for d in drivers)
        print(f"PASS track {race.match['settings']['track']} model {race.match['settings']['car']}, "
              f"{count} clients + {4-count} bots, tick {race.tick}, "
              f"{len(drivers[0].checks)} matching checkpoints, distinct local cameras, "
              f"{drivers[0].tick_bytes/race.tick:.0f} TCP payload bytes/tick per client"
              + (", finish received" if finish else ""), flush=True)
    finally:
        for d in drivers:
            await d.close()



async def main():
    hub=Service(countdown=.05,laps=1)
    port=await hub.listen(port=0)
    try:
        if "--random-grid" in sys.argv:
            settings = dict(track=1, laps=1, car=6, engine=0, tire=0, armour=0, random_grid=1)
            for count in (2, 4, 1):
                await asyncio.wait_for(check(hub, port, count, finish=count == 1, settings=settings), 180)
        elif "--adversary" in sys.argv:
            settings = dict(track=10, laps=1, car=6, engine=0, tire=0, armour=0,
                            mines=1, spikes=1, bot_car=6)
            for count in (4, 2, 1):
                # Three bots can complete the race when the test drivers park.
                await asyncio.wait_for(check(hub, port, count, finish=count == 1, settings=settings), 180)
        elif "--finish" in sys.argv:
            await asyncio.wait_for(check(hub,port,1,finish=True),220)
        else:
            settings=dict(track=1,laps=1,car=0,engine=0,tire=0,armour=0,mines=1,spikes=1,bot_car=2)
            await asyncio.wait_for(asyncio.gather(*(check(hub,port,n,settings=settings) for n in (2,4))),70)
    finally:
        await hub.close()


if __name__ == "__main__":
    asyncio.run(main())
