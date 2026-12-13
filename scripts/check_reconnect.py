"""Drive two real engines through a reconnect, a forfeited seat and verified settlement."""
import argparse
import asyncio
import json
from pathlib import Path

import check_network
from check_network import Driver, Service
from drmp.replay import Verifier


async def run(runtime):
    check_network.RUNTIME = runtime
    assets = json.loads((runtime/"assets.json").read_text())["sha256"]
    hub = Service(laps=1, assets=assets, verifier=Verifier(runtime))
    port = await hub.listen(port=0)
    drivers = []

    async def until(predicate):
        async with asyncio.timeout(180):
            while not predicate():
                for driver in drivers:
                    driver.poll()
                await asyncio.sleep(.003)

    try:
        for i, name in enumerate(("FIRST","SECOND")):
            d = Driver()
            await d.join(hub, port, i, name, drivers[0].room.id if drivers else None)
            drivers.append(d)
        first, second = drivers
        for d in drivers:
            d.send(dict(type="ready",value=True))
        await until(first.room.all_ready)
        first.send(dict(type="start"))
        await until(lambda: all(140 in d.checks for d in drivers))
        race = first.room.race
        player_id = race.players[0].id
        drivers.remove(first)
        await first.close()
        await until(lambda: "FIRST" in hub.reservations and 210 in second.checks)
        returning = Driver()
        returning.slot = 0
        returning.reader, returning.writer, welcome = await hub.client(port,"FIRST",assets,enter=False,compact_ticks=True)
        assert welcome["id"] == player_id
        returning.task = asyncio.create_task(returning.receive())
        drivers.append(returning)
        returning.send(dict(type="input",id=race.match["id"],keys=1))
        await until(lambda: len(race.active)==2 and min(race.confirmed)>=350)
        assert race.keys[0]==1, "held accelerator lost during catch-up"
        assert returning.compact_packets and race.players[0].compact_ticks
        assert returning.tick_bytes < second.tick_bytes / 3
        print("Compact reconnect vs full input bytes",returning.tick_bytes,second.tick_bytes,flush=True)
        hub.reconnect_seconds = .2
        drivers.remove(returning)
        await returning.close()
        await until(lambda: player_id not in hub.members)
        await until(lambda: hasattr(second, "result"))
        assert hub.db.profile("SECOND")["races"] == 1
        assert hub.db.profile("FIRST")["races"] == 0
        assert hub.db.db.execute("SELECT count(*) FROM finishes").fetchone()[0] == 1
        print("PASS: real engines reconnected, retained slots, finished and settled once.")
    finally:
        try:
            await asyncio.gather(*(driver.close() for driver in drivers), return_exceptions=True)
        finally:
            await hub.close()


async def career_exit(runtime):
    """Last human leaves after green. Apply real replay damage, no leaderboard entry."""
    check_network.RUNTIME = runtime
    assets = json.loads((runtime/"assets.json").read_text())["sha256"]
    hub = Service(assets=assets, runtime=runtime)
    port = await hub.listen(port=0)
    d=Driver()
    try:
        d.slot=0
        d.reader,d.writer,_=await hub.client(port,"DRIVER",assets,enter=False)
        p=hub.online["DRIVER"]
        with hub.db.db:
            hub.db.db.execute("UPDATE garage SET damage=26 WHERE name='DRIVER'")
            hub.db.db.execute("INSERT INTO supplies VALUES('DRIVER',0,'mines')")
        d.task=asyncio.create_task(d.receive())
        hub.action(p,dict(type="create",mode="career"))
        hub.action(p,dict(type="start_round",tier=0))
        room=hub.members[p.id]
        async with asyncio.timeout(30):
            while 280 not in d.checks:
                d.poll()
                await asyncio.sleep(.003)
        race=room.race
        task=room.race_task
        hub.action(p,dict(type="leave",race=race.match["id"]))
        assert race.abandoned
        try:
            hub.action(p,dict(type="shop",car=0,item="drive",revision=0))
        except ValueError as exc:
            assert "предыдущего" in str(exc)
        else:
            raise AssertionError("Garage changed during settlement")
        await asyncio.wait_for(task,45)
        assert not hub.career_busy and not hub.db.career.equipped("DRIVER",0)
        assert hub.db.career.active("DRIVER")["damage"]>=26
        assert hub.db.career.view("DRIVER")["revision"]==1
        assert hub.db.profile("DRIVER")["races"]==0 and hub.db.career.stats(1)["races"]==0
        assert hub.db.db.execute("SELECT count(*) FROM abandoned_races").fetchone()[0]==1
        print("PASS: verified abandoned career, spent supplies, retained damage, unlocked garage, no ranking.")
    finally:
        if hasattr(d,"writer"): await d.close()
        await hub.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=check_network.RUNTIME)
    parser.add_argument("--career-exit", action="store_true")
    args=parser.parse_args()
    asyncio.run((career_exit if args.career_exit else run)(args.runtime.resolve()))
