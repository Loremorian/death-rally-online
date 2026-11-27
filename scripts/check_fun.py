"""Compare fixed-seed checkpoints with the two arcade switches independently."""
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from drmp.local_race import LocalRace


def simulate(mines,turbo):
    cfg=dict(track=1,laps=4,car=0,engine=0,tire=0,armour=0,mines=1,
             unlimited_mines=mines,unlimited_turbo=turbo)
    slots=[dict(kind="human",name="DRIVER",color=0),
           *(dict(kind="bot",color=i+1,rival=i) for i in range(3))]
    game=LocalRace(ROOT/"Client",dict(id="fun",seed=98,settings=cfg,slots=slots),0)
    checks={}
    def report(packet):
        if packet["type"]=="checkpoint": checks[packet["tick"]]=packet["hash"]
    def wait(predicate):
        deadline=time.monotonic()+15
        while not predicate():
            game.poll(report,lambda *_:None)
            assert time.monotonic()<deadline
            time.sleep(.001)
    try:
        wait(lambda:game.loaded)
        for tick in range(1,771):
            # First compare stock cars. Use turbo alone, then add mines.
            keys=0 if tick<=210 else 17 if tick<=490 else 81
            game.input_tick(dict(tick=tick,keys=[keys,0,0,0]))
            if tick%70==0: wait(lambda:tick in checks)
        return checks
    finally:
        game.close()


if __name__=="__main__":
    stock=simulate(0,0)
    mines=simulate(1,0)
    turbo=simulate(0,1)
    both=simulate(1,1)
    assert stock[210]==mines[210]==turbo[210]==both[210]
    assert stock[350]==mines[350] and turbo[350]==both[350] and stock[350]!=turbo[350]
    assert any(stock[t]!=mines[t] and turbo[t]!=both[t] for t in (560,630,700,770))
    print("Four native races agreed before use; each resource switch changed its own simulation after use.")
