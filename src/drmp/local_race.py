"""Drive a local Dree engine from the lobby's ordered input stream."""
from contextlib import ExitStack
import mmap
import os
from pathlib import Path
import secrets
import shutil
import struct
import subprocess
import tempfile

from .race import TICK_RATE
from .settings import race_args, PAINTS, UPGRADES

HISTORY = 256
STATE = struct.Struct("<II28i")
CHECKS = 16 + HISTORY*4
SEQUENCE = CHECKS + 4*STATE.size
VISIBLE = SEQUENCE + 4
IMAGE = VISIBLE + STATE.size
IMAGE_END = IMAGE + 1024 + 320*200
MAPPING_SIZE = IMAGE_END + 48
WIDE_WIDTH = 427
ULTRA_WIDTH = 560
POST_FX = MAPPING_SIZE + ULTRA_WIDTH*200
WORD = struct.Struct("<I")


class LocalRace:
    def __init__(self, runtime, match, slot, *, widescreen=False, enhanced_graphics=False, ultrawide=False):
        self.match = match
        self.accepted = self.shown = self.checked = 0
        self.loaded = self.finished = False
        self.last = None
        self.resources = ExitStack()
        try:
            directory = Path(self.resources.enter_context(tempfile.TemporaryDirectory(prefix="drmp-")))
            for asset in runtime.iterdir():
                if asset.suffix.lower() in {".bpa", ".haf"}:
                    try:
                        os.link(asset, directory / asset.name)
                    except OSError:
                        shutil.copyfile(asset, directory / asset.name)
            for folder in ("lang", "mods"):
                shutil.copytree(runtime / folder, directory / folder)
            key = "Local\\DRMP-" + secrets.token_hex(16)
            size = POST_FX + ULTRA_WIDTH*200*8 if enhanced_graphics else POST_FX if widescreen or ultrawide else MAPPING_SIZE
            self.memory = self.resources.enter_context(mmap.mmap(-1, size, tagname=key))
            humans = [s for s in match["slots"] if s["kind"] == "human"]
            env = dict(os.environ, SDL_VIDEODRIVER="dummy",
                       DRMP_HUMANS=str(len(humans)), DRMP_SLOT=str(slot), DRMP_PARENT=str(os.getpid()),
                       DRMP_SEED=str(match["seed"]), DRMP_MAPPING=key,
                       DRMP_WIDESCREEN="2" if ultrawide else "1" if widescreen else "0",
                       DRMP_ENHANCED_GRAPHICS="1" if enhanced_graphics else "0",
                       DRMP_MOTION="0")  # Native presenter alone requests the optional sprite layers.
            for i, human in enumerate(humans):
                env[f"DRMP_NAME{i}"] = human["name"].encode("ascii", "replace").decode()[:11]
            cfg = match["settings"]
            paints = [str(s["paint"] if s.get("paint") is not None else PAINTS[s["color"]][1]) for s in match["slots"]]
            drivers = ["--pickup-value",str(cfg["pickup_value"])] if "pickup_value" in cfg else []
            for i, entrant in enumerate(match["slots"]):
                equipment=sum(bit for key,bit in (("mines",1),("spikes",2),("rocket",4)) if key in entrant.get("supplies",()))
                drivers.extend(["--equipment",str(i),str(equipment),str(entrant.get("sabotage_damage",0))])
            for i, entrant in enumerate(match["slots"]):
                if "loadout" in entrant:
                    d=entrant["loadout"]
                    drivers.extend(["--driver",str(i),*(str(d[k]) for k in ("car",*UPGRADES,"damage"))])
            self.process = subprocess.Popen([str(runtime / "DreeRally.exe"), "-window", "-gl",
                "--quick-race", *race_args(cfg), "--paints", *paints, *drivers,
                "--rivals", *(str(s.get("rival", 0)) for s in match["slots"])],
                cwd=directory, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
        except BaseException:
            self.resources.close()
            raise

    def close(self):
        try:
            if self.process.poll() is None:
                self.process.terminate()
            self.process.wait()
        finally:
            self.resources.close()

    def input_tick(self, packet):
        tick, keys = packet["tick"], packet["keys"]
        if (type(tick) is not int or tick != self.accepted+1 or
                not isinstance(keys, list) or len(keys) != 4 or
                any(type(k) is not int or not 0 <= k < 128 for k in keys)):
            raise ValueError("Нарушен порядок команд гонки.")
        if tick - WORD.unpack_from(self.memory, 8)[0] >= HISTORY:
            raise ValueError("Локальный движок отстал от сервера.")
        offset = 16 + 4*(tick % HISTORY)
        self.memory[offset:offset+4] = bytes(keys)
        WORD.pack_into(self.memory, 4, tick)
        self.accepted = tick

    def state(self, offset):
        tick, digest, *values = STATE.unpack_from(self.memory, offset)
        return dict(id=self.match["id"], tick=tick, hash=digest,
                    cars=[values[i:i+5] for i in range(0, 20, 5)],
                    laps=[values[i:i+2] for i in range(20, 28, 2)])

    def poll(self, send, show):
        loaded, _, completed, finish = struct.unpack_from("<4I", self.memory)
        if loaded and not self.loaded:
            self.loaded = True
            send(dict(type="loaded", id=self.match["id"]))
        while self.checked + TICK_RATE <= completed:
            self.checked += TICK_RATE
            state = self.state(CHECKS + STATE.size*((self.checked//TICK_RATE) % 4))
            if state["tick"] != self.checked:
                raise ValueError("Утрачен контрольный такт гонки.")
            send(dict(type="checkpoint", **state))
        if completed > self.shown:
            seq, = WORD.unpack_from(self.memory, SEQUENCE)
            if not seq % 2:
                state = self.state(VISIBLE)
                raw = self.memory[IMAGE:IMAGE_END]
                if WORD.unpack_from(self.memory, SEQUENCE)[0] == seq:
                    self.shown = state["tick"]
                    self.last = state
                    show(self.shown, raw)
        if finish and not self.finished:
            self.finished = True
            send(self.finish_report())
        if not self.finished and self.process.poll() is not None and not WORD.unpack_from(self.memory, 12)[0]:
            raise RuntimeError(f"Локальный Dree завершился с кодом {self.process.returncode}.")

    def finish_report(self):
        return dict(type="done", progress=list(struct.unpack_from("<4i",self.memory,IMAGE_END+32)),
                    cash_units=list(struct.unpack_from("<4i",self.memory,IMAGE_END+16)),
                    damage=list(struct.unpack_from("<4i",self.memory,IMAGE_END)), **self.state(VISIBLE))
