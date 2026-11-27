"""Build v0.0.1 downloads from curated files and freshly packaged executables."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build_client import ROOT, build_client
from build_portable import main as build_portable
from lobby_art import write_menu_art

VERSION = (ROOT / "VERSION").read_text(encoding="ascii").strip()
PREFIX = f"Death-Rally-Online-{VERSION}"
SERVER_PREFIX = "Death-Rally-Online-" + (ROOT/"SERVER_VERSION").read_text(encoding="ascii").strip()
REPO = "https://github.com/Loremorian/death-rally-online/blob/main/"


def archive(path, source):
    with ZipFile(path, "w", ZIP_DEFLATED) as out:
        for file in sorted(source.rglob("*")):
            if file.is_file():
                out.write(file, file.relative_to(source.parent))


def guides(folder):
    shutil.copyfile(ROOT/"LICENSE", folder/"LICENSE")
    shutil.copyfile(ROOT/"docs/QUICKSTART.md", folder/"QUICKSTART.md")
    credits = (ROOT/"CREDITS.md").read_text(encoding="utf-8")
    credits = re.sub(r"\]\(((?:licenses|docs|src)/[^)]+)\)", lambda m: "]("+REPO+m[1]+")", credits)
    (folder/"CREDITS.md").write_text(credits, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable", type=Path, help="Fresh output from build_portable.py")
    parser.add_argument("--client-only", action="store_true", help="Rebuild only the portable client and release checksums")
    args = parser.parse_args()
    portable = args.portable.resolve() if args.portable else build_portable()
    target = ROOT / f"build/public-v{VERSION}"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"build", prefix="public-package-") as tmp:
        stage = Path(tmp)
        client = stage/"Client"
        client.mkdir()
        private = portable/"Client"
        filenames = json.loads((private/"assets.json").read_text())["files"]
        for name in ("assets.json","DreeRally.exe",*(n for n in filenames if n.startswith(("lang/","mods/")))):
            dest = client/name
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(private/name, dest)
        shutil.copytree(private/"licenses",client/"licenses",ignore=shutil.ignore_patterns("Death-Rally-EULA.txt"))
        guides(client)
        build_client(client/"DreeClient.exe", bundled_art=False)
        subprocess.run([sys.executable,"-m","PyInstaller","--onefile","--noupx","--console","--log-level","WARN",
                        "--paths",str(ROOT/"src"),"--distpath",str(client),"--workpath",str(stage/"work"),
                        "--specpath",str(stage),"--name","PrepareClient",str(ROOT/"scripts/prepare_public_client.py")],check=True)
        for extra in client.glob("*.lib"):
            extra.unlink()
        # Both the installer and portable archive contain the same game files.
        for name, expected in filenames.items():
            source = private / name
            if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
                raise ValueError(f"Incorrect game file: {name}")
            destination = client / name
            destination.parent.mkdir(exist_ok=True, parents=True)
            if not destination.exists():
                shutil.copyfile(source, destination)
        for name in ("ENDANI.haf", "ENDANI0.HAF", "SANIM.haf"):
            source = private / name
            if source.is_file():
                shutil.copyfile(source, client / name)
        shutil.copyfile(ROOT / "Drally-OfWin/DR.ICO", client / "DR.ICO")
        shutil.copyfile(ROOT / "Drally-OfWin/license.txt", client / "licenses/Death-Rally-EULA.txt")
        write_menu_art(client, client / "previews")
        portable_archive = stage / f"{PREFIX}-Windows-Client.zip"
        archive(portable_archive, client)
        with ZipFile(portable_archive) as bundle:
            if bundle.testzip() is not None:
                raise ValueError("Portable client archive is damaged")
            for entry in bundle.infolist():
                name = Path(entry.filename)
                if name.name.lower() in {"identity.pem", "server.log", "client.ini", "game.log", "dr.cfg"} or name.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".key", ".pem"}:
                    raise ValueError(f"Private or runtime file in client archive: {entry.filename}")
            for name, expected in filenames.items():
                if hashlib.sha256(bundle.read("Client/" + name)).hexdigest() != expected:
                    raise ValueError(f"Incorrect packaged game file: {name}")
        if args.client_only:
            checksums = target / "SHA256SUMS.txt"
            entries = {}
            for line in checksums.read_text(encoding="ascii").splitlines():
                digest, name = line.split("  ", 1)
                existing = target / name
                if hashlib.sha256(existing.read_bytes()).hexdigest() != digest:
                    raise ValueError(f"Existing release checksum mismatch: {name}")
                entries[name] = digest
            entries[portable_archive.name] = hashlib.sha256(portable_archive.read_bytes()).hexdigest()
            upload = target / (".upload-" + uuid4().hex)
            try:
                shutil.copyfile(portable_archive, upload)
                upload.replace(target / portable_archive.name)
            finally:
                upload.unlink(missing_ok=True)
            checksums.write_text("".join(f"{entries[name]}  {name}\n" for name in sorted(entries)), encoding="ascii")
            print(target / portable_archive.name)
            return
        compiler = ROOT/"tools/inno/ISCC.exe"
        if not compiler.is_file():
            raise RuntimeError("Install the Inno Setup compiler in tools/inno before building the release.")
        subprocess.run([str(compiler),f"/DClientDir={client}",f"/DClientVersion={VERSION}",
                        f"/O{stage}",str(ROOT/"scripts/client_setup.iss")],check=True)
        server = stage/"Server"
        server.mkdir()
        for name in ("Dree-Server.exe","assets.json","client-version.txt","server-version.txt"):
            shutil.copy2(portable/"Server"/name,server/name)
        shutil.copytree(portable/"Server/_internal",server/"_internal")
        guides(server)
        archive(stage/f"{SERVER_PREFIX}-Windows-Server.zip",server)
        linux = stage/f"{SERVER_PREFIX}-Linux-Server.zip"
        shutil.copyfile(portable/"Dree-Server-Linux.zip",linux)
        with ZipFile(linux,"a",ZIP_DEFLATED) as out:
            for name in ("QUICKSTART.md","CREDITS.md","LICENSE"):
                out.write(server/name,name)
        sums = []
        for path in sorted(stage.glob("Death-Rally-Online-*")):
            if path.suffix == ".zip":
                with ZipFile(path) as out:
                    assert out.testzip() is None
                    for name in out.namelist():
                        entry=Path(name)
                        assert entry.name.lower() not in {"identity.pem","server.log","client.ini","game.log","dr.cfg"}
                        forbidden = {".sqlite",".sqlite3",".db",".key"}
                        if path != portable_archive:
                            forbidden.update({".bpa",".haf"})
                        assert entry.suffix.lower() not in forbidden
            sums.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
            # Copy into the public directory before renaming. Files moved
            # directly from a private Windows temp directory retain its ACL.
            upload = target / (".upload-" + uuid4().hex)
            try:
                shutil.copyfile(path, upload)
                upload.replace(target/path.name)
            finally:
                upload.unlink(missing_ok=True)
        (target/"SHA256SUMS.txt").write_text("\n".join(sums)+"\n",encoding="ascii")
    print(target)


if __name__ == "__main__":
    main()
