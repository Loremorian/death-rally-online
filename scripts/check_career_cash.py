"""Collect both sizes of cash in real Dree races and verify the resulting wallet."""
import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from check_mushroom import ROOT, LocalRace, fixture, menu_entries
from check_pickups import PICKUP_HZ, pickup_sounds
from drmp.accounts import Accounts
from drmp.race import Race
from drmp.settings import RIVALS


def run(driver_db, runtime, seed, expected, check_audio):
    cfg=dict(track=1,laps=1,car=0,engine=0,tire=0,armour=0,pickup_value=50)
    slots=[dict(kind="human",name="DRIVER",color=0)]
    slots.extend(dict(kind="bot",name=RIVALS[i],rival=i,color=i) for i in range(1,4))
    match=dict(id=f"cash-{seed}",mode="career",tier=0,seed=seed,settings=cfg,slots=slots)
    race=Race(match,["DRIVER"],None)
    balance=driver_db.career.view("DRIVER")["money"]
    with tempfile.TemporaryDirectory(dir=runtime.parent) as run_dir, patch.object(tempfile,"tempdir",run_dir), \
            patch.dict("os.environ",DRMP_TRACE_AUDIO="1"), closing(LocalRace(runtime,match,0)) as game:
        deadline=time.monotonic()+60
        while not game.finished:
            race.tick+=25
            for tick in range(game.accepted+1,race.tick+1):
                game.input_tick(dict(tick=tick,keys=[0]*4))
            while game.shown<race.tick and not game.finished:
                game.poll(lambda msg:race.report("DRIVER",msg),lambda *_:None)
                assert time.monotonic()<deadline,game.shown
                time.sleep(.001)
        if check_audio:
            log=next(Path(run_dir).glob("drmp-*/logs/session-*.log")).read_text()
            kind=3 if expected==1 else 7
            assert any(item==kind and rate==PICKUP_HZ and volume>0 for item,rate,volume in pickup_sounds(log,0)),kind
            print(f"Cash type {kind}: original pickup instrument 18 played at {PICKUP_HZ} Hz.",flush=True)
    assert not race.error and race.cash_units[0]==expected,(race.error,race.cash_units)
    assert race.last[0][3] == 4, race.last
    receipt=driver_db.finish(match,race.last,race.laps,race.damage,race.cash_units,race.progress)["DRIVER"]
    assert receipt["pickups"]==0 and not receipt["game_over"],receipt
    assert receipt["earned"] == 0, receipt
    assert balance+receipt["earned"]+receipt["pickups"]==driver_db.career.view("DRIVER")["money"]
    assert driver_db.finish(match,race.last,race.laps,race.damage,race.cash_units,race.progress)=={}
    print(f"seed {seed}: 4th place, {race.cash_units[0]} units collected, no payout, balance ${receipt['money']}",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime",type=Path,default=ROOT/"Client")
    parser.add_argument("--check-audio",action="store_true")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
        runtime=Path(folder)/"runtime"
        fixture(args.runtime,runtime,slot=0)
        track=runtime/"TR1.BPA"
        data=track.read_bytes()
        info=dict(menu_entries(data))["TR1-INF.BIN"]
        changed=bytearray(info)
        # The two possible large-item locations also overlap the idle human.
        changed[156:172]=info[12:20]*2
        track.write_bytes(data.replace(info,changed))
        for seed,expected in ((8,1),(16,10)):
            db=Accounts(":memory:")
            with closing(db.db):
                asyncio.run(db.login("DRIVER","cash-test-8"))
                run(db,runtime,seed,expected,args.check_audio)
