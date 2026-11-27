import asyncio
import json
import random
import ssl
import unittest

from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from check_service import Service, PROTOCOL
from drmp.settings import RIVALS, RIVAL_MODELS, draw_grid, select_rivals
from drmp.race import Race


class LobbyTests(unittest.IsolatedAsyncioTestCase):
    def test_compact_runs_reproduce_every_tick(self):
        race = Race({}, [], None)
        expected, decoded = [], []
        previous = [0]*4
        for tick in range(1,351):
            race.tick = tick
            if tick % 17 < 3 or tick in (69,70,71):
                race.keys[:] = [(tick*(i+1))%128 for i in range(4)]
            expected.append(list(race.keys))
            data = race.compact_tick(flush=tick == 1 or tick % 70 == 0)
            if not data:
                continue
            packet = json.loads(data)
            span = packet["t"] - len(decoded)
            self.assertTrue(1 <= span <= 3)
            decoded.extend([previous]*(span-1))
            if "k" in packet:
                previous = [(packet["k"] >> (7*i)) & 127 for i in range(4)]
            decoded.append(previous)
        self.assertEqual(decoded,expected)

    def test_classic_rivals_follow_each_model_and_exclude_player_names(self):
        order = range(20)
        cfg = dict(bot_car=-1, bot_cars=[-1]*3)
        for model in range(6):
            cfg["car"] = model
            picks = select_rivals(cfg, {"PLAYER"}, order)
            self.assertEqual(len(set(picks)), 3)
            self.assertEqual([RIVAL_MODELS[i] for i in picks], [model]*3)
        cfg.update(car=2, bot_car=5, bot_cars=[0,-1,3])
        self.assertEqual([RIVALS[i] for i in select_rivals(cfg, {"PLAYER"}, order)],
                         ["LIZ ARDEN","SAM SPEED","CLINT WEST"])
        cfg.update(bot_cars=[-1]*3)
        picks = select_rivals(cfg, {"SAM SPEED"}, order)
        self.assertEqual([RIVAL_MODELS[i] for i in picks],[5,5,4])
        self.assertNotIn("SAM SPEED", [RIVALS[i] for i in picks])
        self.assertEqual(select_rivals(cfg, {"A","B","C","D"}, order), [])

    async def asyncSetUp(self):
        self.service = Service(countdown=0.03,assets="a"*64)
        self.port = await self.service.listen(port=0)
        self.clients = []

    async def asyncTearDown(self):
        try:
            for _, writer in self.clients:
                writer.close()
            await asyncio.gather(*(w.wait_closed() for _, w in self.clients), return_exceptions=True)
        finally:
            await self.service.close()

    async def connect(self, name="Player", assets="a"*64, version=PROTOCOL):
        r,w,first = await self.service.client(self.port,name,assets,version,room=next(iter(self.service.rooms),None))
        self.clients.append((r,w))
        if self.service.rooms:
            self.lobby = next(iter(self.service.rooms.values()))
        return r,w,first

    async def send(self, writer, **message):
        writer.write(json.dumps(message).encode() + b"\n")
        await writer.drain()

    async def receive(self, reader, kind=None):
        async with asyncio.timeout(2):
            while True:
                data = await reader.readline()
                if not data:
                    raise EOFError("Disconnected before expected message")
                message = json.loads(data)
                if kind is None or message["type"] == kind:
                    return message

    async def test_one_player_start_assigns_three_bots(self):
        r, w, welcome = await self.connect()
        self.assertFalse(set(self.lobby.roster()["bot_names"]) & set(RIVALS))
        for invalid in (True, -1, 7):
            await self.send(w, type="avatar", avatar=invalid)
            await self.receive(r,"error")
        await self.send(w,type="avatar",avatar=6)
        self.assertEqual((await self.receive(r,"avatar"))["avatar"],6)
        self.assertEqual((await self.receive(r,"lobby"))["players"][0]["avatar"],6)
        self.assertEqual(self.service.db.profile("PLAYER")["avatar"],6)
        await self.send(w, type="ready", value=True)
        await self.send(w, type="start")
        match = await self.receive(r, "match")
        self.assertEqual(match["slots"][0]["id"], welcome["id"])
        self.assertEqual(match["slots"][0]["avatar"],6)
        self.assertEqual(match["settings"]["bot_cars"],[1,1,1])
        self.assertEqual([p["kind"] for p in match["slots"]], ["human", "bot", "bot", "bot"])
        self.assertTrue(match["network_gameplay"])

    def test_random_grid_modes(self):
        rng = random.Random(123)
        for player in range(6):
            cfg = dict(car=player, bot_car=-1, bot_cars=[-1,5,-1], bot_same=0)
            possible = {m for m in (player-1,player+1) if 0 <= m <= 5}
            seen, identities = set(), set()
            for i in range(50):
                frozen, rivals = draw_grid(cfg, {"ACE"}, rng)
                models = frozen["bot_cars"]
                seen.add(models[0])
                identities.add(tuple(rivals))
                self.assertEqual(models[1],5)
                self.assertIn(models[2],possible)
                self.assertEqual([RIVAL_MODELS[n] for n in rivals],models)
                self.assertEqual(len(set(rivals)),3)
            self.assertEqual(seen,possible)
            self.assertGreater(len(identities),1)
            frozen,rivals = draw_grid(dict(cfg, bot_same=1), {"ACE"}, rng)
            self.assertEqual(frozen["bot_cars"],[player]*3)
            self.assertEqual([RIVAL_MODELS[n] for n in rivals],[player]*3)
            self.assertEqual(cfg["bot_cars"],[-1,5,-1])

    async def test_live_counts_and_visibility_across_rooms(self):
        async def login(name, counts):
            r, w, hello = await self.service.client(self.port, name, "a"*64, enter=False, presence=True)
            self.clients.append((r, w))
            self.assertEqual((hello["presence"]["online"],hello["presence"]["racing"]), counts)
            self.assertEqual(hello["presence"]["registered"], counts[0])
            rooms = await self.receive(r, "rooms")
            return r, w, [row["title"] for row in rooms["rooms"]]

        async def counts(r, online, racing):
            update = await self.receive(r, "presence")
            self.assertEqual((update["online"],update["racing"]),(online,racing))
            self.assertEqual(update["registered"], max(online, self.service.db.db.execute("SELECT count(*) FROM players").fetchone()[0]))

        observer, _, _ = await login("Watcher", (1, 0))
        a, wa, _ = await login("A", (2, 0))
        await counts(observer, 2, 0)
        await self.send(wa, type="create", title="A")
        await self.receive(a, "lobby")
        b, wb, directory = await login("B", (3, 0))
        self.assertEqual(directory, ["A"])
        await self.send(wb, type="create", title="B")
        await self.receive(b, "lobby")
        await counts(observer, 3, 0)
        await counts(a, 3, 0)

        for i, (r, w) in enumerate(((a, wa), (b, wb)), 1):
            await self.send(w, type="ready", value=True)
            await self.send(w, type="start")
            await self.receive(r, "match")
            # Both the directory and the clients inside rooms receive the push.
            for subscriber in (observer, a, b):
                await counts(subscriber, 3, i)
        late, late_writer, directory = await login("Late", (4, 2))
        self.assertEqual(directory, [])
        await counts(observer, 4, 2)
        await self.send(wa, type="reset")
        await counts(observer, 4, 1)
        await counts(late, 4, 1)
        self.assertEqual([room["title"] for room in (await self.receive(late, "rooms"))["rooms"]], ["A"])
        wb.close()
        await counts(observer, 3, 0)
        late_writer.close()
        await counts(observer, 2, 0)

    async def test_four_ready_players_receive_identical_match_automatically(self):
        clients = [await self.connect(f"P{i}") for i in range(4)]
        for _, w, _ in clients:
            await self.send(w, type="ready", value=True)
        matches = [await self.receive(r, "match") for r, _, _ in clients]
        self.assertTrue(all(m == matches[0] for m in matches))
        self.assertEqual([s["kind"] for s in matches[0]["slots"]], ["human"]*4)

    async def test_two_and_three_players_fill_remaining_slots(self):
        clients = [await self.connect(f"P{i}") for i in range(2)]
        for count in (2, 3):
            if count == 3:
                await self.send(clients[0][1], type="reset")
                while self.lobby.state != "waiting":
                    await asyncio.sleep(0)
                clients.append(await self.connect("P2"))
            for _, writer, _ in clients:
                await self.send(writer, type="ready", value=True)
            # Process readiness from all connections before the host sends start.
            async with asyncio.timeout(2):
                while not self.lobby.all_ready():
                    await asyncio.sleep(0)
            await self.send(clients[0][1], type="start")
            matches = [await self.receive(r, "match") for r, _, _ in clients]
            self.assertTrue(all(m == matches[0] for m in matches))
            self.assertEqual(sum(s["kind"] == "bot" for s in matches[0]["slots"]), 4-count)

    async def test_fifth_player_and_mismatched_assets_rejected(self):
        await self.connect()
        _, _, error = await self.connect(assets="b"*64)
        self.assertEqual(error["type"], "error")
        self.assertEqual(error["type"],"error")
        for i in range(3):
            await self.connect(str(i))
        _, _, error = await self.connect("Fifth")
        self.assertIn("Комната", error["message"])

    async def test_non_host_cannot_start_or_reset(self):
        await self.connect("host")
        r, w, _ = await self.connect("guest")
        for action in ("start", "reset"):
            await self.send(w, type=action)
            error = await self.receive(r, "error")
            self.assertIn("host", error["message"])
        self.assertEqual(self.lobby.state, "waiting")

    async def test_personal_paint_and_free_bot_colors(self):
        host, guest = await self.connect(), await self.connect("guest")
        await self.send(guest[1], type="color", color=7)
        while True:
            state = await self.receive(host[0], "lobby")
            if [p["color"] for p in state["players"]] == [0, 7]:
                break
        for invalid in (7, 8, -1, True):
            await self.send(host[1], type="color", color=invalid)
            await self.receive(host[0], "error")
        await self.send(host[1], type="ready", value=True)
        await self.send(guest[1], type="ready", value=True)
        while not self.lobby.all_ready():
            await asyncio.sleep(0)
        await self.send(host[1], type="start")
        match = await self.receive(guest[0], "match")
        self.assertEqual([slot["color"] for slot in match["slots"]], [0, 7, 1, 2])

    async def test_disconnect_cancels_countdown_and_transfers_host(self):
        self.service.defaults["countdown"] = 0.2
        clients = [await self.connect(f"P{i}") for i in range(4)]
        for _, w, _ in clients:
            await self.send(w, type="ready", value=True)
        await self.receive(clients[0][0], "countdown")
        clients[0][1].close()
        await clients[0][1].wait_closed()
        await asyncio.sleep(0.25)
        self.assertEqual(self.lobby.state, "waiting")
        self.assertEqual(self.lobby.host_id, clients[1][2]["id"])
        self.assertFalse(any(p.ready for p in self.lobby.players.values()))

    async def test_wrong_protocol_and_invalid_ready(self):
        _, _, error = await self.connect(version=99)
        self.assertEqual(error["type"], "error")
        r, w, _ = await self.connect()
        await self.send(w, type="ready", value="yes")
        error = await self.receive(r, "error")
        self.assertIn("boolean", error["message"])

    async def test_client_version_and_live_update(self):
        path = Path(self.service.temp.name) / "required-version.txt"
        path.write_text("0.0.1-r2", encoding="ascii")
        self.service.client_version = path
        r, w, error = await self.service.client(self.port,"OLD","a"*64,enter=False,client_version="0.0.1-r1")
        self.assertEqual(error["type"],"error")
        self.assertIn("0.0.1-r2",error["message"])
        self.assertEqual(error["code"],"client_version")
        self.assertEqual(error["update_url"],"https://github.com/Loremorian/death-rally-online/releases/latest")
        w.close()
        await w.wait_closed()
        path.write_text("0.0.1-r3",encoding="ascii")
        r, w, accepted = await self.service.client(self.port,"NEW","a"*64,enter=False,client_version="0.0.1-r3")
        self.assertEqual(accepted["type"],"welcome")
        w.close()
        await w.wait_closed()
        path.unlink()
        r, w, missing = await self.service.client(self.port,"MISSING","a"*64,enter=False,client_version="0.0.1-r3")
        self.assertEqual(missing["type"],"error")
        w.close()
        await w.wait_closed()

    async def test_connection_limit_recovers_after_close(self):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname = False
        tls.verify_mode = ssl.CERT_NONE
        connections = []
        try:
            for _ in range(33):
                connections.append(await asyncio.open_connection("127.0.0.1",self.port,ssl=tls))
            message = json.loads(await asyncio.wait_for(connections[-1][0].readline(), 4))
            self.assertEqual(message["type"], "error")
            self.assertIn("соединений", message["message"])
            connections[0][1].close()
            await connections[0][1].wait_closed()
            for _ in range(100):
                if self.service.connection_counts.get("127.0.0.1",0) < 32:
                    break
                await asyncio.sleep(.01)
            self.assertLess(self.service.connection_counts.get("127.0.0.1",0),32)
        finally:
            for _, writer in connections:
                writer.close()
            await asyncio.gather(*(writer.wait_closed() for _,writer in connections),return_exceptions=True)
    async def test_admin_configures_grid_with_model_limits(self):
        host, guest = await self.connect("admin"), await self.connect("guest")
        self.assertEqual(self.lobby.settings["bot_mode"], "original")
        for key in ("mines", "spikes", "unlimited_mines", "unlimited_turbo"):
            self.assertEqual(self.lobby.settings[key], 0)
        settings = dict(car=5, track=7, laps=2, engine=4, tire=4, armour=4, bot_mode="dree", mines=1, spikes=1,
                        unlimited_mines=1, unlimited_turbo=1)
        await self.send(guest[1], type="settings", settings=settings)
        self.assertIn("host", (await self.receive(guest[0], "error"))["message"])
        await self.send(host[1], type="settings", settings=dict(settings, car=0))
        await self.receive(host[0], "error")
        await self.send(host[1], type="settings", settings=dict(settings, bot_mode="unknown"))
        await self.receive(host[0], "error")
        for invalid in (dict(mines=2), dict(spikes=True),dict(unlimited_mines=-1),dict(unlimited_turbo=True)):
            await self.send(host[1], type="settings", settings={**settings, **invalid})
            await self.receive(host[0], "error")
        await self.send(guest[1], type="ready", value=True)
        while not list(self.lobby.players.values())[1].ready:
            await asyncio.sleep(0)
        await self.send(host[1], type="settings", settings=settings)
        for reader, _, _ in (host, guest):
            while (msg := await self.receive(reader, "lobby"))["settings"]["car"] != 5:
                pass
            self.assertEqual(msg["settings"], dict(settings, weapons=True, bot_car=-1, bot_cars=[-1]*3))
            self.assertFalse(any(p["ready"] for p in msg["players"]))
        host[1].close()
        while self.lobby.host_id != guest[2]["id"]:
            await asyncio.sleep(0)
        await self.send(guest[1], type="settings", settings=dict(settings, track=9))
        while (await self.receive(guest[0], "lobby"))["settings"]["track"] != 9:
            pass

    async def test_race_waits_for_load_and_rejects_divergent_clients(self):
        clients = [await self.connect(f"P{i}") for i in range(2)]
        for _, writer, _ in clients:
            await self.send(writer, type="ready", value=True)
        while not self.lobby.all_ready():
            await asyncio.sleep(0)
        await self.send(clients[0][1], type="start")
        matches = [await self.receive(reader, "match") for reader, _, _ in clients]
        match = matches[0]["id"]
        await self.send(clients[0][1], type="loaded", id=match)
        await asyncio.sleep(.05)
        self.assertEqual(self.lobby.race.tick, 0)
        await self.send(clients[1][1], type="loaded", id=match)
        for i, (reader, writer, _) in enumerate(clients):
            for tick in range(1, 71):
                frame = await self.receive(reader, "tick")
                self.assertEqual(frame, dict(type="tick", id=match, tick=tick, keys=[0]*4))
            await self.send(writer, type="checkpoint", id=match, tick=70, hash=i, cars=[[0,0,1,j+1,0] for j in range(4)], laps=[[0,0]]*4)
        for reader, _, _ in clients:
            self.assertIn("70", (await self.receive(reader, "race_error"))["message"])
            self.assertEqual((await self.receive(reader, "lobby"))["state"], "waiting")

    async def test_unready_cancels_countdown(self):
        self.service.defaults["countdown"] = 0.1
        r, w, _ = await self.connect()
        await self.send(w, type="ready", value=True)
        await self.send(w, type="start")
        await self.receive(r, "countdown")
        await self.send(w, type="ready", value=False)
        await asyncio.sleep(0.15)
        self.assertEqual(self.lobby.state, "waiting")

    async def test_oversized_message_disconnects_only_sender(self):
        r, w, _ = await self.connect()
        w.write(b"x" * 5000 + b"\n")
        await w.drain()
        self.assertEqual((await self.receive(r, "error"))["type"], "error")
        _, _, welcome = await self.connect("Next")
        self.assertEqual(welcome["type"], "welcome")


if __name__ == "__main__":
    unittest.main()
