"""Replay identical inputs in the stable, classic preview and wide preview engines."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.local_race import IMAGE, IMAGE_END, MAPPING_SIZE, POST_FX, ULTRA_WIDTH, WIDE_WIDTH, LocalRace
from track_previews import decode_image, menu_entries


def check_banners(stable, preview):
    """Find original banner sprite frames at the edge during a real one-lap race."""
    assets = dict(menu_entries((preview / "ENGINE.BPA").read_bytes()))
    def frames(name, count):
        data = decode_image(assets[name], count * 80 * 60)
        return [data[i:i+4800] for i in range(0, len(data), 4800)]

    lights = frames("GEN-LAM.BPK", 3)
    flags = frames("GEN-FLA.BPK", 64)
    match = dict(id="banners", seed=8554, settings=dict(track=1, laps=1, car=0, engine=0, tire=0, armour=0),
                 slots=[dict(kind="human" if i == 0 else "bot", name=f"DRIVER{i}", color=i, rival=i)
                        for i in range(4)])
    seen = set()
    required = {(0,False),(0,True),(1,True),(2,False),("flag",False),("flag",True)}
    with ExitStack() as stack:
        games = []
        for runtime, aspect in ((stable, 0), (preview, 0), (preview, 1), (preview, 2)):
            game = LocalRace(runtime, match, 0, widescreen=aspect==1, ultrawide=aspect==2)
            stack.callback(game.close)
            games.append(game)
        for tick in range(20, 6001, 20):
            for game in games:
                while game.accepted < tick:
                    game.input_tick(dict(tick=game.accepted+1, keys=[0]*4))
            deadline = time.monotonic() + 12
            while any(game.shown < tick and not game.finished for game in games):
                for game in games:
                    game.poll(lambda _: None, lambda *_: None)
                assert time.monotonic() < deadline, tick
                time.sleep(.001)
            old, classic, wide, ultra = games
            assert old.last == classic.last == wide.last == ultra.last, tick
            assert old.memory[IMAGE:IMAGE_END] == classic.memory[IMAGE:IMAGE_END], tick
            pixels = old.memory[IMAGE+1024:IMAGE_END]
            for phase, sprite in enumerate(lights if tick < 290 else flags):
                # The classic sprite enters from the right. Match the visible
                # columns to its original art, then check the same crop in 16:9.
                for visible in range(8, 81):
                    x = 320 - visible
                    if pixels[x:x+visible] != sprite[:visible]:
                        continue
                    if not all(pixels[y*320+x:(y+1)*320] == sprite[y*80:y*80+visible] for y in range(60)):
                        continue
                    for game, width in ((wide, WIDE_WIDTH), (ultra, ULTRA_WIDTH)):
                        wide_pixels = game.memory[MAPPING_SIZE:MAPPING_SIZE+width*200]
                        assert all(wide_pixels[(y+1)*width-visible:(y+1)*width]
                                   == sprite[y*80:y*80+visible] for y in range(60)), (tick, phase, visible, width)
                    seen.add((phase if tick < 290 else "flag", visible == 80))
            if old.finished or required <= seen:
                break
        assert required <= seen, required - seen
    print("PASS start lights and animated finish flag, sliding and docked at the right edge; classic frames match.")


def run(stable, preview, track, enhanced):
    match = dict(id="graphics", seed=8554,
                 settings=dict(track=track, laps=4, car=0, engine=0, tire=0, armour=0),
                 slots=[dict(kind="human", name=f"DRIVER{i}", color=i) for i in range(4)])
    with ExitStack() as stack:
        old = LocalRace(stable, match, 0)
        stack.callback(old.close)
        classic = LocalRace(preview, match, 0)
        stack.callback(classic.close)
        wide = LocalRace(preview, match, 0, widescreen=True)
        stack.callback(wide.close)
        ultra = LocalRace(preview, match, 0, ultrawide=True)
        stack.callback(ultra.close)
        games = (old, classic, wide, ultra)
        if enhanced:
            soft = LocalRace(preview, match, 0, enhanced_graphics=True)
            stack.callback(soft.close)
            soft_wide = LocalRace(preview, match, 0, widescreen=True, enhanced_graphics=True)
            stack.callback(soft_wide.close)
            soft_ultra = LocalRace(preview, match, 0, ultrawide=True, enhanced_graphics=True)
            stack.callback(soft_ultra.close)
            games += (soft, soft_wide, soft_ultra)
        for target in range(35, 561, 35):
            for game in games:
                for tick in range(game.accepted+1, target+1):
                    game.input_tick(dict(tick=tick, keys=[int(tick>220)]*4))
            until = time.monotonic()+12
            while any(game.shown!=target for game in games):
                for game in games:
                    game.poll(lambda _: None, lambda *_: None)
                assert time.monotonic()<until, (track,target,[g.shown for g in games])
                time.sleep(.001)
            assert all(old.last==game.last for game in games), (track,target)
            assert old.memory[IMAGE:IMAGE_END] == classic.memory[IMAGE:IMAGE_END], (track,target)
        for game,width in ((wide,WIDE_WIDTH),(ultra,ULTRA_WIDTH)):
            pixels=game.memory[MAPPING_SIZE:MAPPING_SIZE+width*200]
            side=bytes(pixels[y*width+x] for y in range(70,180) for x in range(width-27,width))
            assert any(side), (track,"unrendered right side",width)
            if game is ultra:
                for y in range(200):
                    assert pixels[y*width:y*width+64] == classic.memory[
                        IMAGE+1024+y*320:IMAGE+1024+y*320+64], (track,y,"ultrawide HUD")
        if enhanced:
            for game,width in ((soft,320),(soft_wide,WIDE_WIDTH),(soft_ultra,ULTRA_WIDTH)):
                data=game.memory[POST_FX:POST_FX+width*200*8]
                assert len(data)==width*200*8
                # Individual views can have no active effects, such as when
                # every car and shadow is off screen. Track 1 sees both here.
                if track==1:
                    assert any(data[3::4]), (width,"no light or shadow edges on Suburbia")
                assert all(not any(data[y*width*8:y*width*8+64*8]) for y in range(200)), "effects on HUD"
        print(f"Track {track}: classic pixels match stable, all {len(games)} race states agree.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stable", type=Path, default=ROOT/"build/r3-original-art-smoke/Client")
    parser.add_argument("--preview", type=Path, default=ROOT/"build/graphics-preview/Client")
    parser.add_argument("--tracks", type=int, nargs="+", default=[1, 2, 3, 4, 5, 6, 7, 8, 9])
    parser.add_argument("--enhanced", action="store_true")
    parser.add_argument("--banners", action="store_true", help="Compare start and finish against original sprite frames")
    args = parser.parse_args()
    if args.banners:
        check_banners(args.stable.resolve(), args.preview.resolve())
    else:
        for track in args.tracks:
            run(args.stable.resolve(), args.preview.resolve(), track, args.enhanced)
