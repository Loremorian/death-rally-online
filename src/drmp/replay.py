"""Verify a server-recorded input stream with a private instance of the real engine."""
import asyncio
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import time

from .local_race import LocalRace
from .race import MAX_TICKS, Race


def simulate(runtime, match, inputs):
    if not inputs or len(inputs) % 4 or len(inputs) > MAX_TICKS * 4:
        raise ValueError("Invalid input recording")
    result = Race(match, [0], None)
    result.tick = len(inputs) // 4
    with closing(LocalRace(runtime, match, 0)) as engine:
        deadline = time.monotonic() + 20
        last_tick = -1
        while not engine.finished:
            engine.poll(lambda event: result.report(0, event), lambda *_: None)
            if result.error:
                raise ValueError(result.error)
            if engine.finished:
                break
            if engine.shown != last_tick:
                deadline = time.monotonic() + 15
                last_tick = engine.shown
            if time.monotonic() > deadline:
                raise ValueError("The trusted engine did not finish the recorded race")
            for tick in range(engine.accepted + 1, min(result.tick, engine.shown + 140) + 1):
                engine.input_tick(dict(tick=tick, keys=list(inputs[(tick-1)*4:tick*4])))
            time.sleep(.002)
    return summary(result)


def summary(race):
    finish = next(iter(race.finished.values()))
    return deepcopy(dict(finish=list(finish), best_laps=race.laps))


def worker():
    # The parent supplies the match and input log over a private pipe.
    request = json.loads(sys.stdin.buffer.readline(65536))
    inputs = sys.stdin.buffer.read(4 * MAX_TICKS + 1)
    print(json.dumps(simulate(Path.cwd(), request["match"], inputs)), flush=True)


class Verifier:
    def __init__(self, runtime, windows_server=None):
        self.runtime = runtime.resolve()
        self.workers = asyncio.Semaphore(2)
        if os.name == "nt":
            self.command = ([sys.executable, "--verify-race"] if getattr(sys, "frozen", False)
                            else [sys.executable, "-m", "drmp.replay"])
        else:
            if windows_server is None:
                raise ValueError("Для Linux укажите --windows-verifier с путём к Dree-Server.exe.")
            self.command = ["wine", str(windows_server.resolve()), "--verify-race"]
        if not (self.runtime / "DreeRally.exe").is_file():
            raise ValueError("В каталоге проверки отсутствует DreeRally.exe.")

    async def check(self, race):
        expected = summary(race)
        tick = expected["finish"][0]
        if not 1 <= tick <= MAX_TICKS or 4*tick > len(race.history):
            raise ValueError("Отсутствует запись команд гонки.")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
        env["PYTHONIOENCODING"] = "utf-8"
        async with self.workers:
            process = await asyncio.create_subprocess_exec(*self.command, cwd=self.runtime, env=env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            try:
                request = dict(match=race.match)
                data = json.dumps(request).encode("ascii") + b"\n" + race.history[:4*tick]
                stdout, _ = await asyncio.wait_for(process.communicate(data), 45 + tick/35)
            finally:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
        if process.returncode:
            raise ValueError("Серверный движок не подтвердил результат.")
        verified = json.loads(stdout)
        if verified["finish"] != expected["finish"] or verified["best_laps"] != expected["best_laps"]:
            raise ValueError("Серверный движок не подтвердил результат.")
        return verified


if __name__ == "__main__":
    worker()
