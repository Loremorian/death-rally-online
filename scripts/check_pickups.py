"""Exercise boost, ammunition and both wrenches in the second driver's race."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import tempfile
import time
from unittest.mock import patch

from check_mushroom import ROOT, LocalRace, fixture, menu_entries

# The Windows race bank uses relative note -12 and fine tune 0 for MINE.
# The original 0x21000 pickup pitch gives XM period 4712 and 7613 Hz.
PICKUP_HZ = 7613


def drive(runtime, folder, seed):
    slots = [dict(kind="human", name=f"DRIVER{i}", color=i,
                  loadout=dict(car=0, engine=0, tire=0, armour=0, damage=43 if i==1 else 0))
             for i in range(4)]
    config = dict(track=1, laps=4, car=0, engine=0, tire=0, armour=0)
    match = dict(id="pickups", slots=slots, settings=config, seed=seed)
    with patch.object(tempfile, "tempdir", str(folder)), patch.dict("os.environ",DRMP_TRACE_AUDIO="1"), closing(LocalRace(runtime, match, 1)) as game:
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
    return log,[tuple(map(int, values)) for values in re.findall(
        r"pickup slot=1 type=(\d+) life=(\d+)/(\d+) turbo=(\d+)/(\d+) ammo=(\d+)/(\d+)", log)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT/"Client")
    parser.add_argument("--check-audio",action="store_true")
    args=parser.parse_args()
    confirmed = set()
    sounds=set()
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp:
        folder = Path(tmp)
        runtime = folder / "fixture"
        fixture(args.runtime, runtime)
        track = runtime/"TR1.BPA"
        data = track.read_bytes()
        info = dict(menu_entries(data))["TR1-INF.BIN"]
        changed = bytearray(info)
        changed[156:172] = info[24:32]*2
        track.write_bytes(data.replace(info,changed))
        for seed in (0,7,14):
            log, pickups=drive(runtime,folder,seed)
            for kind, rate, volume in pickup_sounds(log,1):
                if kind in (1,2,3,7):
                    if args.check_audio:
                        assert rate==PICKUP_HZ and volume>0,(kind,rate,volume)
                    sounds.add(kind)
            for kind, hp, hp2, boost, boost2, ammo, ammo2 in pickups:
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
                break
    if args.check_audio:
        assert {1,2} <= sounds, f"Missing the local pickup effect for {sorted({1,2} - sounds)}"
        print(f"Local voice 4 played original instrument 18 at {PICKUP_HZ} Hz: {sorted(sounds)}",flush=True)
    if confirmed == {1,2,5,8}:
        return
    raise AssertionError(f"Missing items: {sorted({1,2,5,8} - confirmed)}")


def pickup_sounds(log,slot):
    return [(int(kind),int(rate),int(volume)) for rate,volume,kind in re.findall(
        rf"SFX play voice=4 id=18 rate=(\d+) volume=(\d+) playing=1[^\n]*\n\[\d+\] pickup slot={slot} type=(\d+)",log)]


if __name__ == "__main__":
    main()
