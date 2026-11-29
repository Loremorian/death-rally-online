"""Build standalone Windows client and server folders for a LAN session."""
import shutil
import os
import subprocess
import sys
import tempfile
from build_client import package_client
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]


def main():
    staging = Path(tempfile.mkdtemp(prefix="portable-", dir=ROOT / "build"))
    release = staging / "Death Rally LAN"
    client = release / "Client"
    client.mkdir(parents=True)
    with ZipFile(package_client()) as archive:
        archive.extractall(client)
    entry = staging / "server_main.py"
    entry.write_text('import sys\nfrom drmp.server import main\nsys.argv[1:1] = ["--bind", "0.0.0.0"]\nmain()\n', encoding="utf-8")
    env = os.environ.copy()
    if (ROOT / "build/server-deps").is_dir():
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "build/server-deps"), env.get("PYTHONPATH", "")])
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onedir", "--noupx", "--console", "--log-level", "WARN",
                    "--paths", str(ROOT / "src"), "--name", "Dree-Server", "--distpath", str(staging / "dist"),
                    "--workpath", str(staging / "work"), "--specpath", str(staging), str(entry)], check=True, env=env)
    server = release / "Server"
    (staging / "dist/Dree-Server").rename(server)
    shutil.copy2(ROOT / "Client/assets.json", server / "assets.json")
    shutil.copy2(ROOT / "VERSION", server / "client-version.txt")
    shutil.copy2(ROOT / "SERVER_VERSION", server / "server-version.txt")
    shutil.copytree(server, ROOT / "Server", dirs_exist_ok=True)
    shutil.copy2(ROOT / "docs/Как играть.txt", release / "Как играть.txt")
    design_docs = ("network-protocol.md", "gameplay.md", "server.md", "Как играть.txt")
    (release / "docs").mkdir()
    for name in design_docs:
        shutil.copy2(ROOT / "docs" / name, release / "docs" / name)
    with ZipFile(release/"Dree-Server-Linux.zip","w",ZIP_DEFLATED) as archive:
        for module in ("__init__","accounts","career","meet","server","server_tls","room","settings","race","lan","replay","local_race"):
            name=f"src/drmp/{module}.py"
            archive.write(ROOT/name,name)
        archive.write(ROOT/"Client/assets.json","assets.json")
        archive.write(ROOT/"VERSION","client-version.txt")
        archive.write(ROOT/"SERVER_VERSION","server-version.txt")
        archive.write(ROOT/"docs/server.md","README.md")
    print(release, flush=True)
    return release


if __name__ == "__main__":
    main()
