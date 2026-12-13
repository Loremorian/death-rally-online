"""Compile the Windows x86 rendering check with the game's actual track palettes."""
import os
from pathlib import Path
import subprocess
import tempfile

from track_previews import menu_entries

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/DreeRally"

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
        tables = Path(temp) / "track-light-tables.bin"
        with tables.open("wb") as out:
            for track in range(1, 10):
                data = (ROOT / f"Client/TR{track}.BPA").read_bytes()
                table = dict(menu_entries(data))[f"TR{track}-LIT.TAB"]
                assert len(table) == 256
                out.write(table)
        exe = Path(temp) / "check-render.exe"
        compiler = ROOT / "tools/zig-windows-x86_64-0.13.0/zig.exe"
        env = {**os.environ, "ZIG_GLOBAL_CACHE_DIR":str(ROOT / "build/zig-cache")}
        subprocess.run([compiler, "cc", "-target", "x86-windows-gnu", "-fms-extensions", "-fcommon",
                        "-include", "windows.h", "-I", ROOT / "src", "-I", SOURCE, "-I", SOURCE / "libincludes",
                        ROOT / "tests/race_render.c", ROOT / "src/dree_race_render.c",
                        SOURCE / "race/lightSystem.c", "-o", exe], check=True, env=env)
        subprocess.run([exe,tables], check=True)
        motion=Path(temp)/"frame-motion.exe"
        subprocess.run([compiler,"c++","-target","x86_64-windows-gnu","-std=c++17",
                        "-I", ROOT/"src", ROOT/"tests/frame_motion.cpp","-o",motion],check=True,env=env)
        subprocess.run([motion],check=True)
        from build_client import rival_include
        grid=Path(temp)/"demo-grid.exe"
        subprocess.run([compiler,"c++","-target","x86_64-windows-gnu","-std=c++17",
                        "-I", ROOT/"src","-I",rival_include(),ROOT/"tests/demo_grid.cpp",
                        ROOT/"src/native/json11/json11.cpp","-o",grid],check=True,env=env)
        subprocess.run([grid],check=True)

