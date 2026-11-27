"""Run a one-lap Windows race with no player input and verify the three AI finishes."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        runtime = Path(folder)
        shutil.copytree(ROOT / "Client", runtime, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("logs", "dr.cfg", "game.log"))
        env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
        subprocess.run([str(runtime / "DreeRally.exe"), "-window", "--quick-race", "--laps", "1"],
                       cwd=runtime, env=env, timeout=150, check=True)
        log = next((runtime / "logs").glob("session-*.log")).read_text()
        finishes = re.findall(r"RESULT car=([1-3]) lap=1 place=([1-4]) finished=1", log)
        if {car for car, _ in finishes} != {"1", "2", "3"} or {place for _, place in finishes} != {"1", "2", "3"}:
            raise SystemExit("Unexpected race result:\n" + log[-1800:])
        print("All three bots finished the lap and the game exited normally.")
        # Reference rolls from the DOS career generator with seed 123.
        subprocess.run([str(runtime / "DreeRally.exe"), "-window", "--quick-race", "--car", "4",
                        "--engine","3","--tire","4","--armour","3","--bot-car","5",
                        "--bot-cars","-1","0","3","--smoke-frames","30"],
                       cwd=runtime, env={**env,"DRMP_SEED":"123"}, timeout=45, check=True)
        latest = max((runtime / "logs").glob("session-*.log"), key=lambda p:p.stat().st_mtime_ns)
        rows = re.findall(r"GRID slot=(\d) name=([A-Z0-9 ]+) model=(\d) engine=(\d) tires=(\d) armor=(\d)",
                          latest.read_text())
        assert rows[-4:] == [("0","PLAYER","4","3","4","3"), ("1","SAM SPEED","5","0","1","0"),
                             ("2","LIZ ARDEN","0","0","0","0"), ("3","CLINT WEST","3","0","2","2")], rows
        print("Mixed grid matches original models and DOS upgrade rolls. Player keeps all selected upgrades.")


if __name__ == "__main__":
    main()
