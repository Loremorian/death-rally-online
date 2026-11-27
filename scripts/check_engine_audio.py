"""Measure FMOD engine loops for all six cars against the Windows release."""
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from drmp.local_race import LocalRace
from drmp.settings import CARS


def reference_rates():
    # Constant operands used by dr.exe's XM period and frequency routines.
    import pefile
    with pefile.PE(str(ROOT/"Drally-OfWin/dr.exe"),fast_load=True) as pe:
        def value(address, fmt="f"):
            data = pe.get_data(address-pe.OPTIONAL_HEADER.ImageBase, struct.calcsize(fmt))
            return struct.unpack("<"+fmt,data)[0]
        rates = []
        for relative in (0,0,-21,0,-10,0):
            note = 163840*value(0x4444f4)*value(0x4444f0) + value(0x4444ec)-value(0x4444f0)+relative
            period = int(value(0x4444e4)-note*value(0x4444e8))
            rates.append(int(value(0x4444d0,"d")*2**((value(0x4444dc)-period)*value(0x4444d8))))
    return rates


def check(model, expected, folder):
    slots = [dict(kind="human",name="TEST",color=0),
             *(dict(kind="bot",rival=i,color=i+1) for i in range(3))]
    cfg = dict(track=1,laps=4,car=model,engine=0,tire=0,armour=0)
    game = LocalRace(ROOT/"Client",dict(id="audio",seed=81,slots=slots,settings=cfg),0)
    try:
        start = time.monotonic()
        while not game.loaded:
            assert time.monotonic()-start < 20
            game.poll(lambda _:None, lambda *_:None)
            time.sleep(.01)
        start = time.monotonic()
        for tick in range(1,351):
            game.input_tick(dict(tick=tick,keys=[int(tick>190),0,0,0]))
            game.poll(lambda _:None, lambda *_:None)
            time.sleep(max(0,start+tick/70-time.monotonic()))
        log = next(folder.glob("drmp-*/logs/session-*.log")).read_text(errors="replace")
        sample = 25 + model
        assert f"SFX play voice=1 id={sample} rate={expected} " in log, CARS[model]
        values = re.findall(rf"SFX mix tick=(\d+) voice=1 id={sample} hz=(\d+) peak=([.\d]+)", log)
        moving = {int(rate) for tick,rate,peak in values if int(tick)>190}
        assert len(moving)>2 and max(moving)>expected, (CARS[model],moving)
        assert any(float(peak)>0 for _,_,peak in values)
        print(f"{CARS[model]}: sample {sample}, idle {expected} Hz, acceleration up to {max(moving)} Hz",flush=True)
    finally:
        game.close()


if __name__ == "__main__":
    os.environ["DRMP_TRACE_AUDIO"]="1"
    if "--workshop" in sys.argv:
        folder=ROOT/"Client"
        run=subprocess.run([str(folder/"DreeRally.exe"),"--menu-music"],cwd=folder,input=b"URC",
                           capture_output=True,timeout=15,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        events=re.findall(rb"shop sample=(\d+) playing=(\d+) rate=(\d+)",run.stderr)
        assert [int(sample) for sample,_,_ in events]==[28,31,28,4], (run.stdout,run.stderr)
        assert all(playing==b"1" and int(rate)>0 for _,playing,rate in events),events
        assert b"playing=1" in run.stdout,run.stdout
        print("Workshop FMOD sample, playback and frequency:",events)
        sys.exit(0)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as directory:
        tempfile.tempdir = directory
        for model, expected in enumerate(reference_rates()):
            check(model, expected, Path(directory))
