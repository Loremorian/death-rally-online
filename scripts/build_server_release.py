"""Build separate Windows and Linux server archives without changing the client."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
server_version = (ROOT / "SERVER_VERSION").read_text(encoding="ascii").strip()
out = ROOT / "build" / f"server-v{server_version}"
out.mkdir(parents=True, exist_ok=True)
prefix = f"Death-Rally-Online-Server-{server_version}"
with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="server-package-") as tmp:
    stage = Path(tmp)
    entry = stage / "server_main.py"
    entry.write_text('import sys\nfrom drmp.server import main\nsys.argv[1:1] = ["--bind", "0.0.0.0"]\nmain()\n', encoding="utf-8")
    env = os.environ.copy()
    deps = ROOT / "build/server-deps"
    if deps.is_dir():
        env["PYTHONPATH"] = os.pathsep.join([str(deps), env.get("PYTHONPATH", "")])
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onedir", "--noupx", "--console", "--log-level", "WARN",
                    "--paths", str(ROOT / "src"), "--name", "Dree-Server", "--distpath", str(stage / "dist"),
                    "--workpath", str(stage / "work"), "--specpath", str(stage), str(entry)], check=True, env=env)
    server = stage / "dist/Dree-Server"
    for source, name in ((ROOT/"Client/assets.json", "assets.json"), (ROOT/"VERSION", "client-version.txt"),
                         (ROOT/"SERVER_VERSION", "server-version.txt"), (ROOT/"docs/server.md", "README.md"),
                         (ROOT/"LICENSE", "LICENSE"), (ROOT/"CREDITS.md", "CREDITS.md")):
        shutil.copyfile(source, server / name)
    for name in ("client-version.txt", "server-version.txt"):
        path = server / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    windows = out / f"{prefix}-Windows.zip"
    with ZipFile(windows, "w", ZIP_DEFLATED) as z:
        for file in sorted(server.rglob("*")):
            if file.is_file():
                z.write(file, "Server/" + file.relative_to(server).as_posix())
    linux = out / f"{prefix}-Linux.zip"
    with ZipFile(linux, "w", ZIP_DEFLATED) as z:
        for module in ("__init__", "accounts", "career", "meet", "server", "server_tls", "room", "settings", "race", "lan", "replay", "local_race"):
            name = f"src/drmp/{module}.py"
            z.write(ROOT/name, name)
        for name in ("assets.json", "client-version.txt", "server-version.txt", "README.md", "LICENSE", "CREDITS.md"):
            z.write(server / name, name)
    checksums = []
    for path in (linux, windows):
        with ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError("Damaged archive")
            for item in z.namelist():
                p = Path(item)
                if p.name.lower() in {"identity.pem", "server.log", "client.ini", "game.log", "dr.cfg"} or p.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".pem", ".key", ".bpa", ".haf"}:
                    raise ValueError(f"Private file in archive: {item}")
        checksums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    (out / "SHA256SUMS.txt").write_text("".join(checksums), encoding="ascii")
print(out)
