"""Build the pinned dRally sources with a workspace-local Zig toolchain."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import tarfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"


def main():
    zig_dir = TOOLS / "zig-windows-x86_64-0.13.0"
    if not zig_dir.exists():
        with zipfile.ZipFile(TOOLS / "zig.zip") as archive:
            archive.extractall(TOOLS)
    for name, dirname in [("SDL2", "SDL2-2.30.9"), ("SDL2_net", "SDL2_net-2.2.0")]:
        if not (TOOLS / dirname).exists():
            with tarfile.open(TOOLS / f"{name}.tar.gz") as archive:
                archive.extractall(TOOLS, filter="data")
    source = ROOT / "upstream" / "dRally"
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    sdl = TOOLS / "SDL2-2.30.9" / "x86_64-w64-mingw32"
    net = TOOLS / "SDL2_net-2.2.0" / "x86_64-w64-mingw32"
    ns = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
    project = ET.parse(source / "dRally.vcxproj")
    files = [source / e.attrib["Include"].strip() for e in project.findall(".//m:ClCompile[@Include]", ns)]
    env = os.environ.copy()
    env["ZIG_GLOBAL_CACHE_DIR"] = str(build / "zig-cache")
    flags = ["-target", "x86_64-windows-gnu", "-O1", "-g", "-fno-strict-aliasing",
             "-Wno-incompatible-pointer-types", "-Wno-pointer-sign", "-Wno-implicit-function-declaration",
             "-Wno-int-conversion", "-DSDL_MAIN_HANDLED", "-DDR_LETTERBOX",
             "-I" + str(sdl / "include"), "-I" + str(net / "include"),
             "-I" + str(source)]
    # The original multiplayer menus contain aborting stubs. Leave that code disabled.
    files.append(ROOT / "src" / "quickrace.c")
    command = flags + [str(p) for p in files] + [str(sdl / "lib" / "libSDL2.dll.a"),
                str(net / "lib" / "libSDL2_net.dll.a"), "-o", str(build / "drmp-game.exe")]
    response = build / "compile.rsp"
    response.write_text("\n".join('"' + s.replace("\\", "/") + '"' for s in command), encoding="utf-8")
    with (build / "compile.log").open("w", encoding="utf-8") as log:
        result = subprocess.run([str(zig_dir / "zig.exe"), "cc", "@" + str(response)],
                                cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print((build / "compile.log").read_text(encoding="utf-8")[-15000:])
        raise SystemExit(result.returncode)
    for directory, filename in [(sdl, "SDL2.dll"), (net, "SDL2_net.dll")]:
        shutil.copy2(directory / "bin" / filename, build / filename)
    print(build / "drmp-game.exe")


if __name__ == "__main__":
    main()
