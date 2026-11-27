"""Build the standalone Win32 C++ lobby with the same Zig toolchain as Dree."""
from pathlib import Path
import json
import os
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from shutil import copy2
from client_licenses import install
from lobby_art import build_menu_resource

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "Client" / "DreeClient.exe"


def rival_include():
    sys.path.insert(0, str(ROOT / "src"))
    from drmp.settings import RIVALS, RIVAL_MODELS
    directory = ROOT / "build" / "include"
    directory.mkdir(parents=True, exist_ok=True)
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    import re
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:[0-9]|1[0-7])\.(?:[0-9]|1[0-7])-r(?:[1-9]|1[0-7])", version):
        raise ValueError("Invalid VERSION")
    (directory / "client_version.h").write_text(f'#define DRMP_CLIENT_VERSION "{version}"\n', encoding="ascii")
    (directory / "classic_grid.h").write_text(
        "#pragma once\nstatic const char *const rivals[] = {" +
        ", ".join(map(json.dumps, RIVALS)) + "};\nstatic const int rival_models[] = {" +
        ", ".join(map(str, RIVAL_MODELS)) + "};\n", encoding="ascii")
    return directory


def build_client(output=EXE, *, bundled_art=True):
    source = ROOT / "src/native"
    compiler = ROOT / "tools/zig-windows-x86_64-0.13.0/zig.exe"
    env = {**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(ROOT / "build/zig-cache")}
    if bundled_art:
        artwork = build_menu_resource(ROOT)
    else:
        icon_dir = ROOT / "build/client-icon"
        icon_dir.mkdir(parents=True, exist_ok=True)
        copy2(ROOT / "Drally-OfWin/DR.ICO", icon_dir / "rally.ico")
        artwork = icon_dir / "icon.rc"
        artwork.write_text('103 ICON "rally.ico"\n', encoding="ascii")
    subprocess.run([str(compiler), "c++", "-target", "x86_64-windows-gnu", "-std=c++17",
                    "-Os", "-s", "-municode", "-Wl,--subsystem,windows", "-Wno-unqualified-std-cast-call",
                    "-I" + str(rival_include()), str(source / "client.cpp"), str(source / "client.rc"),
                    str(artwork),
                    str(source / "json11/json11.cpp"), "-lws2_32", "-lcrypt32", "-lsecur32",
                    "-liphlpapi", "-lgdi32", "-lmsimg32", "-lshell32", "-lcomctl32", "-lcomdlg32", "-luxtheme", "-lole32", "-o", str(output)], cwd=source, check=True, env=env)
    print(f"{output} ({output.stat().st_size:,} bytes)")
    return output


def package_client():
    exe = build_client()
    runtime = ROOT / "Client"
    files = json.loads((runtime / "assets.json").read_text())["files"]
    archive = ROOT / "Dree-LAN-Client.zip"
    temporary = archive.with_suffix(".zip.tmp")
    guide = runtime / "Как играть.txt"
    copy2(ROOT / "docs" / guide.name, guide)
    notices = install(ROOT, runtime)
    with ZipFile(temporary, "w", ZIP_DEFLATED) as bundle:
        for path in [exe, guide, *notices, runtime / "assets.json", *runtime.glob("*.haf"),
                     *(runtime / name for name in files)]:
            bundle.write(path, path.relative_to(runtime))
    temporary.replace(archive)
    return archive


if __name__ == "__main__":
    print(package_client())

