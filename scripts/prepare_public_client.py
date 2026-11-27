"""Prepare a release client from the player's Death Rally for Windows installation."""
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from lobby_art import write_menu_art
from prepare_runtime import ASSETS
from track_previews import build_previews

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.settings import PAINTS


def prepare(source, client):
    hashes = json.loads((client / "assets.json").read_text())["files"]
    with tempfile.TemporaryDirectory(dir=client) as tmp:
        stage = Path(tmp)
        for name in [*ASSETS, "SDL.dll", "fmod.dll", "msvcr71.dll"]:
            shutil.copyfile(source / name, stage / name)
            if hashlib.sha256((stage / name).read_bytes()).hexdigest() != hashes[name]:
                raise ValueError(f"Incompatible file / Несовместимый файл: {name}")
        for name in ("ENDANI.HAF", "ENDANI0.HAF", "SANIM.HAF", "DR.ICO"):
            if (source / name).is_file():
                shutil.copyfile(source / name, stage / name)
        if (source / "license.txt").is_file():
            (stage / "licenses").mkdir()
            shutil.copyfile(source / "license.txt", stage / "licenses/Death-Rally-EULA.txt")
        for name in build_previews(stage, PAINTS):
            if hashlib.sha256((stage / name).read_bytes()).hexdigest() != hashes[name]:
                raise ValueError(f"Preview verification failed: {name}")
        write_menu_art(stage, stage / "previews")
        for file in stage.rglob("*"):
            if file.is_file():
                dest = client / file.relative_to(stage)
                dest.parent.mkdir(exist_ok=True, parents=True)
                # Windows preserves a moved file's ACL. Create the final
                # file beside its destination so it inherits the Client ACL.
                staged_file = dest.with_name(f".prepare-{uuid4().hex}.tmp")
                try:
                    with file.open("rb") as src, staged_file.open("xb") as stream:
                        shutil.copyfileobj(src, stream)
                    staged_file.replace(dest)
                finally:
                    staged_file.unlink(missing_ok=True)


def main():
    default = Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT / "Client"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--client", type=Path, default=default)
    args = parser.parse_args()
    try:
        source = args.source or Path(input("Death Rally for Windows installation folder / Папка оригинальной игры:\n> ").strip().strip('"'))
        prepare(source, args.client)
        print("Ready! Start DreeClient.exe. / Готово! Запустите DreeClient.exe.")
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        if args.source is None:
            input("Press Enter / Нажмите Enter")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
