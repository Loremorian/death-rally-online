"""Copy only required game resources into a separate writable runtime."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ["ENGINE.BPA", "IBFILES.BPA", "MENU.BPA", "MUSICS.BPA"] + [f"TR{i}.BPA" for i in range(10)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "Drally-OfWin")
    parser.add_argument("--destination", type=Path, default=ROOT / "runtime")
    args = parser.parse_args()
    source, destination = args.source.resolve(), args.destination.resolve()
    if source == destination:
        parser.error("Source and runtime must be different directories")
    required = ASSETS + ["ENDANI.HAF", "SANIM.HAF"]
    available = {p.name.upper(): p for p in source.iterdir() if p.is_file()}
    missing = [name for name in required if name not in available]
    if missing:
        parser.error("Missing assets: " + ", ".join(missing))
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "CINEM").mkdir(exist_ok=True)
    hashes = {}
    for name in ASSETS:
        shutil.copy2(available[name], destination / name)
        hashes[name] = hashlib.sha256(available[name].read_bytes()).hexdigest()
    for name in ["ENDANI.HAF", "ENDANI0.HAF", "SANIM.HAF"]:
        if name in available:
            shutil.copy2(available[name], destination / "CINEM" / name)
    (destination / "CDROM.INI").write_text("./CINEM\n", encoding="ascii")
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    (destination / "assets.json").write_text(json.dumps({"sha256": fingerprint, "files": hashes}, indent=2))
    for name in ["drmp-game.exe", "SDL2.dll", "SDL2_net.dll"]:
        if (ROOT / "build" / name).exists():
            shutil.copy2(ROOT / "build" / name, destination / name)
    print(f"Assets OK: {len(hashes)} archives; fingerprint {fingerprint}")
    print(destination)


if __name__ == "__main__":
    main()
