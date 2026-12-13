"""Pick up a real mushroom on a disposable Suburbia track and compare both cameras."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time
from unittest.mock import patch

from PIL import Image, ImageChops
from track_previews import menu_entries

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.local_race import LocalRace, IMAGE, IMAGE_END, MAPPING_SIZE, ULTRA_WIDTH, WIDE_WIDTH


def fixture(runtime, directory, slot=1):
    directory.mkdir()
    for asset in runtime.iterdir():
        if asset.name == "TR1.BPA":
            archive = asset.read_bytes()
            info = dict(menu_entries(archive))["TR1-INF.BIN"]
            assert archive.count(info) == 1
            changed = bytearray(info)
            # A single small-item spawn at the designated driver's starting position.
            changed[60:156] = bytes(96)
            car = (3+slot*3)*4
            changed[60:68] = info[car:car+8]
            (directory / asset.name).write_bytes(archive.replace(info, changed))
        elif asset.suffix.lower()==".dll" or asset.name=="DreeRally.exe":
            shutil.copy2(asset,directory/asset.name)
        elif asset.suffix.lower() in (".bpa",".haf"):
            os.link(asset, directory / asset.name)
        elif asset.name in ("lang","mods"):
            shutil.copytree(asset,directory / asset.name)


def step(game, tick, width):
    while game.accepted < tick:
        n = game.accepted + 1
        game.input_tick(dict(tick=n,keys=[0, int(n>640), 0, 0]))
    deadline = time.monotonic()+12
    while game.shown != tick:
        game.poll(lambda _:None,lambda *_:None)
        assert time.monotonic()<deadline, (game.shown,tick)
        time.sleep(.001)
    pixels=game.memory[MAPPING_SIZE:MAPPING_SIZE+width*200] if width>320 else game.memory[IMAGE+1024:IMAGE_END]
    return Image.frombytes("L",(width,200),pixels)


def changed_pixels(a,b,region):
    return sum(ImageChops.difference(a.crop(region),b.crop(region)).histogram()[1:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime",type=Path,default=ROOT/"Client")
    camera=parser.add_mutually_exclusive_group()
    camera.add_argument("--widescreen",action="store_true")
    camera.add_argument("--ultrawide",action="store_true")
    parser.add_argument("--enhanced",action="store_true")
    parser.add_argument("--preview",action="store_true")
    args=parser.parse_args()
    width=ULTRA_WIDTH if args.ultrawide else WIDE_WIDTH if args.widescreen else 320
    config = dict(track=1,laps=4,car=0,engine=0,tire=0,armour=0)
    slots = [dict(kind="human",name=f"DRIVER{i}",color=i) for i in range(4)]
    match = dict(id="mushroom",seed=8192,settings=config,slots=slots)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as tmp, ExitStack() as cleanup:
        runtime = Path(tmp)/"fixture"
        fixture(args.runtime,runtime)
        views=[]
        for forced in ("0","1"):
            # The control picks up an ordinary item from the same spawn, on the same seed.
            with patch.dict(os.environ,DREERALLY_FORCE_MUSHROOM=forced):
                for slot in (0,1):
                    game=LocalRace(runtime,match,slot,widescreen=args.widescreen,ultrawide=args.ultrawide,
                                   enhanced_graphics=args.enhanced)
                    cleanup.callback(game.close)
                    views.append(game)
        warped=[]
        for tick in range(20,1281,20):
            host,guest,host_pickup,guest_pickup=[step(g,tick,width) for g in views]
            assert views[2].last["hash"]==views[3].last["hash"], ("desync",tick)
            area=(64,0,width,200)
            assert changed_pixels(host,host_pickup,area)<2500, ("other camera distorted",tick)
            if changed_pixels(guest,guest_pickup,area)>8000:
                warped.append(tick)
                assert changed_pixels(guest,guest_pickup,(0,0,64,200))<1024, ("HUD distorted",tick)
                if width>320 and tick==560:
                    assert changed_pixels(guest,guest_pickup,(320,0,width,200))>1200, "right side not affected"
                if tick==560 and args.preview:
                    preview=Image.new("RGB",(2*width,200))
                    for i,(frame,game) in enumerate(((guest,views[1]),(guest_pickup,views[3]))):
                        frame.putpalette(game.memory[IMAGE:IMAGE+1024],"BGRX")
                        preview.paste(frame.convert("RGB"),(width*i,0))
                    preview.resize((3*width,360),Image.Resampling.NEAREST).save(ROOT/"build/mushroom-comparison.png")
        assert warped and warped==list(range(warped[0],warped[0]+560,20)), warped
        assert warped[0]>20 and warped[-1]<1280
        print(f"Second driver: 560 ticks of distortion starting around tick {warped[0]}. "
              "First camera stayed clear; checkpoints agreed.")


if __name__=="__main__":
    main()
