"""Exercise boost, ammunition and both wrenches in the second driver's race."""
from contextlib import closing
from pathlib import Path
import re
import tempfile
import time
from unittest.mock import patch

from check_mushroom import ROOT, LocalRace, fixture, menu_entries


def drive(runtime, folder, seed):
    slots = [dict(kind="human", name=f"DRIVER{i}", color=i,
                  loadout=dict(car=0, engine=0, tire=0, armour=0, damage=43 if i==1 else 0))
             for i in range(4)]
    config = dict(track=1, laps=4, car=0, engine=0, tire=0, armour=0)
    match = dict(id="pickups", slots=slots, settings=config, seed=seed)
    with patch.object(tempfile, "tempdir", str(folder)), closing(LocalRace(runtime, match, 1)) as game:
        deadline = time.monotonic() + 30
        for end in range(20, 1801, 20):
            for tick in range(game.accepted+1, end+1):
                keys = 48 if tick>195 else 0
                game.input_tick(dict(tick=tick, keys=[0,keys,0,0]))
            while game.shown < end:
                game.poll(lambda _:None, lambda *_:None)
                assert time.monotonic() < deadline, (seed, end, game.shown)
                time.sleep(.001)
        log = next(folder.glob("drmp-*/logs/session-*.log")).read_text()
    return [tuple(map(int, values)) for values in re.findall(
        r"pickup slot=1 type=(\d+) life=(\d+)/(\d+) turbo=(\d+)/(\d+) ammo=(\d+)/(\d+)", log)]


def main():
    confirmed = set()
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp:
        folder = Path(tmp)
        runtime = folder / "fixture"
        fixture(ROOT/"Client", runtime)
        track = runtime/"TR1.BPA"
        data = track.read_bytes()
        info = dict(menu_entries(data))["TR1-INF.BIN"]
        changed = bytearray(info)
        changed[156:172] = info[24:32]*2
        track.write_bytes(data.replace(info,changed))
        for seed in (0,7,14):
            for kind, hp, hp2, boost, boost2, ammo, ammo2 in drive(runtime,folder,seed):
                if kind not in (1,2,5,8):
                    continue
                before = {1:ammo, 2:boost, 5:hp, 8:hp}[kind]
                after = {1:ammo2, 2:boost2, 5:hp2, 8:hp2}[kind]
                grants = {1:(30,), 2:(15,), 5:range(2,6), 8:(20,)}[kind]
                assert after in [min(102400, before+grant*1024) for grant in grants], (kind,before,after)
                if before < after and kind not in confirmed:
                    print(f"seed {seed}: item {kind}, {before} -> {after} (102400 = full)",flush=True)
                    confirmed.add(kind)
            if confirmed == {1,2,5,8}:
                return
    raise AssertionError(f"Missing items: {sorted({1,2,5,8} - confirmed)}")


if __name__ == "__main__":
    main()
