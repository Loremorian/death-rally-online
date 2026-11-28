"""Replay identical inputs in the stable, classic preview and wide preview engines."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.local_race import IMAGE, IMAGE_END, MAPPING_SIZE, POST_FX, WIDE_WIDTH, LocalRace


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
        games = (old, classic, wide)
        if enhanced:
            soft = LocalRace(preview, match, 0, enhanced_graphics=True)
            stack.callback(soft.close)
            soft_wide = LocalRace(preview, match, 0, widescreen=True, enhanced_graphics=True)
            stack.callback(soft_wide.close)
            games += (soft, soft_wide)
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
        pixels = wide.memory[MAPPING_SIZE:]
        assert len(pixels)==WIDE_WIDTH*200
        side = bytes(pixels[y*WIDE_WIDTH+x] for y in range(70,180) for x in range(400,WIDE_WIDTH))
        assert any(side), (track,"unrendered right side of wide frame")
        if enhanced:
            for game,width in ((soft,320),(soft_wide,WIDE_WIDTH)):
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
    args = parser.parse_args()
    for track in args.tracks:
        run(args.stable.resolve(), args.preview.resolve(), track, args.enhanced)
