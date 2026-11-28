"""Build DreeRally's Windows/x86 branch with workspace-local Zig."""
from pathlib import Path
from prepare_runtime import ASSETS
from track_previews import build_previews
import argparse
import hashlib
import json
import os
import subprocess
import shutil
import sys
import xml.etree.ElementTree as ET
from build_client import build_client, package_client, rival_include

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drmp.settings import PAINTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, help="Build a separate client folder under build for testing")
    args = parser.parse_args()
    runtime = args.runtime.resolve() if args.runtime else ROOT / "Client"
    if args.runtime and not runtime.is_relative_to(ROOT / "build"):
        parser.error("--runtime must be under build")
    source = ROOT / "upstream" / "DreeRally"
    build = ROOT / "build" / "dree"
    build.mkdir(parents=True, exist_ok=True)
    ns = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
    project = ET.parse(source / "DreeRally.vcxproj")
    files = [source / e.attrib["Include"].replace("\\", "/") for e in project.findall(".//m:ClCompile[@Include]", ns)]
    files.append(ROOT / "src/dree_quickrace.c")
    files.append(ROOT / "src/dree_network.c")
    files.append(ROOT / "src/dree_race_render.c")
    files.append(ROOT / "src/dree_vegetation.c")
    files.append(ROOT / "src/dree_effects.c")
    files.append(ROOT / "src/dree_menu_music.c")
    files.append(ROOT / "src/dree_window.c")
    flags = ["-target", "x86-windows-gnu", "-O0", "-s", "-fno-strict-aliasing", "-fms-extensions", "-fcommon",
             "-fno-sanitize=undefined", "-fwrapv",
             "-Wno-incompatible-pointer-types", "-Wno-pointer-sign", "-Wno-implicit-function-declaration",
             "-Wno-int-conversion", "-Wno-implicit-int", "-D_NO_MINIFMOD", "-D_CRT_SECURE_NO_WARNINGS",
             "-include", "windows.h", "-I" + str(rival_include()),
             "-I" + str(ROOT / "src"), "-I" + str(source / "libincludes"), "-I" + str(source / "libs"), "-I" + str(source)]
    command = flags + [str(p) for p in files] + [str(source / "MINGW32/libs/libSDL.dll.a"),
               str(source / "libs/fmodvc.lib"), "-lopengl32", "-lgdi32", "-lwinmm", "-mwindows",
               "-o", str(build / "DreeRally.exe")]
    response = build / "compile.rsp"
    response.write_text("\n".join('"' + s.replace("\\", "/") + '"' for s in command), encoding="utf-8")
    env = os.environ.copy()
    env["ZIG_GLOBAL_CACHE_DIR"] = str(ROOT / "build" / "zig-cache")
    with (build / "compile.log").open("w", encoding="utf-8") as log:
        result = subprocess.run([str(ROOT / "tools/zig-windows-x86_64-0.13.0/zig.exe"), "cc", "@" + str(response)],
                                cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print((build / "compile.log").read_text(encoding="utf-8")[-16000:])
        raise SystemExit(result.returncode)
    runtime.mkdir(parents=True, exist_ok=True)
    for path in (ROOT / "Drally-OfWin").iterdir():
        if path.suffix.lower() in {".bpa", ".haf", ".dll"}:
            shutil.copy2(path, runtime / path.name)
    shutil.copy2(build / "DreeRally.exe", runtime / "DreeRally.exe")
    for name in ["lang", "mods"]:
        shutil.copytree(source / name, runtime / name, dirs_exist_ok=True)
    files = [*ASSETS, "DreeRally.exe", "SDL.dll", "fmod.dll", "msvcr71.dll"]
    files += build_previews(runtime, PAINTS)
    files += [p.relative_to(runtime).as_posix() for folder in ("mods", "lang")
              for p in (runtime / folder).rglob("*") if p.is_file()]
    hashes = {name: hashlib.sha256((runtime / name).read_bytes()).hexdigest() for name in files}
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    (runtime / "assets.json").write_text(json.dumps({"sha256": fingerprint, "files": hashes}, indent=2))
    if args.runtime:
        from lobby_art import write_menu_art
        from client_licenses import install
        install(ROOT, runtime)
        write_menu_art(runtime, runtime / "previews")
        build_client(runtime / "DreeClient.exe", bundled_art=False)
    else:
        package_client()
    print(runtime / "DreeRally.exe")


if __name__ == "__main__":
    main()

