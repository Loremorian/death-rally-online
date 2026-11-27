"""Exercise real Tk clients, their lobby actions, key handler, and displayed images."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def driver(port, count, index, folder):
    import tkinter as tk
    from drmp.client import Client
    from drmp.settings import PAINTS
    root = tk.Tk()
    root.withdraw()
    client = Client(root, ROOT / "Client")
    first_music = client.music
    for model, button in enumerate(client.car_buttons):
        button.invoke()
        assert client.selected_settings()["car"] == model
        assert client.car_images[0][model].width() < client.track_images[0].width()
    assert len(client.track_buttons) == len(client.track_images) == 9
    for i, button in enumerate(client.track_buttons, 1):
        button.invoke()
        assert client.selected_settings()["track"] == i and button.cget("image")
    assert client.selected_settings()["mines"] == client.selected_settings()["spikes"] == 0
    client.name.set(f"Test{index}")
    client.address.set(f"127.0.0.1:{port}")
    from drmp import preferences, client_auth
    from track_previews import menu_entries
    rival_colors=dict(menu_entries((client.runtime/"MENU.BPA").read_bytes()))["CARCOL.PAL"]
    preferences.write(client_auth.pref_key("127.0.0.1",port),os.environ["TEST_SERVER_PIN"])
    client.password.set("Test password")
    joined=False
    handle = client.message
    sent_ready = started = configured = colored = False

    def message(msg):
        nonlocal sent_ready, started, configured, colored, joined
        handle(msg)
        if msg["type"]=="rooms" and not joined:
            if index==0 or msg["rooms"]:
                joined=True
                client.send(dict(type="create",title="Test") if index==0 else dict(type="join",room=msg["rooms"][0]["id"]))
        if msg["type"] == "match":
            assert client.music is None and first_music.poll() == 0
            assert len({s["color"] for s in msg["slots"]}) == 4
            assert next(s["color"] for s in msg["slots"] if s.get("id") == client.player_id) == 4 + index
            assert "Downtown" in client.view.window.title()
            assert msg["settings"]["mines"] == 1 and msg["settings"]["spikes"] == int(count == 4)
            assert msg["settings"]["bot_mode"] == ("dree" if count == 2 else "original")
            client.view.window.withdraw()
        if msg["type"] == "lobby" and msg["state"] == "waiting" and len(msg["players"]) == count:
            admin = msg["host"] == client.player_id
            assert all((str(b.cget("state")) == "normal") == admin for b in client.car_buttons)
            assert all((str(b.cget("state")) == "normal") == admin for b in client.track_buttons)
            assert all(("disabled" in b.state()) != admin for b in client.equipment_buttons.values())
            if not colored:
                colored = True
                client.color_buttons[4+index].invoke()
            if admin and not configured:
                configured = True
                client.car_buttons[3].invoke()
                client.choices["bot_mode"].current(1 if count == 2 else 0)
                for key in ("engine", "tire", "armour"):
                    client.choices[key].current(3)
                client.track_buttons[1].invoke()
                client.equipment_buttons["mines", 1].invoke()
                if count == 4:
                    client.equipment_buttons["spikes", 1].invoke()
            if (msg["settings"]["armour"] != 3 or not msg["settings"]["mines"]
                    or msg["settings"]["spikes"] != int(count == 4)
                    or any(p["color"] < 4 for p in msg["players"])):
                return
            assert client.track.get() == 2 and client.track_buttons[1].cget("text") == "Downtown"
            assert client.car.get() == 3 and client.car_buttons[3].cget("text") == "Shrieker"
            assert str(client.car_buttons[3].cget("image")) == str(client.car_images[4+index][3])
            assert client.equipment["mines"].get() == 1 and client.equipment["spikes"].get() == int(count == 4)
            assert client.choices["bot_mode"].get() == ("Dree" if count == 2 else "Like original")
            assert ("disabled" in client.choices["bot_mode"].state()) != admin
            if not sent_ready:
                sent_ready = True
                client.toggle_ready()
            if not started and count<4 and msg["host"] == client.player_id and all(p["ready"] for p in msg["players"]):
                started = True
                client.send({"type":"start"})
    client.message = message
    def check():
        if (Path(folder) / "stop").exists() and client.view is None and client.music and client.music.poll() is None:
            resumed = client.music
            client.close()
            assert resumed.poll() == 0
            return
        if client.view and client.view.surface is not None:
            view = client.view
            assert view.surface.size == (640, 480)
            view.key("Up", True)
            marker = Path(folder)/str(index)
            if not marker.exists() and client.engine.shown >= 280:
                copper = (client.runtime / "previews/copper.pal").read_bytes()
                for slot in client.match["slots"]:
                    source = PAINTS[slot["color"]][1] * 3
                    offset = (20 + 10*slot["slot"]) * 4
                    bgr = view.surface.frame[offset:offset+3]
                    palette = copper
                    if slot["kind"]=="bot":
                        palette,source=rival_colors,3*slot["rival"]
                    assert bgr[::-1] == bytes(v * 4 for v in palette[source:source+3])
                marker.write_text(str(view.slot))
        root.after(80,check)
    root.after(80,check)
    root.after(0,client.connect)
    root.mainloop()


async def run(count):
    from check_service import Service
    hub = Service(countdown=.1)
    port = await hub.listen(port=0)
    children = []
    try:
        with (tempfile.TemporaryDirectory(dir=ROOT/"build") as folder,
              tempfile.TemporaryDirectory(dir=ROOT/"build") as profiles):
            for i in range(count):
                children.append(await asyncio.create_subprocess_exec(sys.executable, __file__, str(port),
                                str(count),str(i),folder, env={**os.environ,"TEST_SERVER_PIN":hub.fingerprint, "LOCALAPPDATA": str(Path(profiles)/str(i))}))
            async with asyncio.timeout(35):
                while not (len(list(Path(folder).iterdir())) == count and
                           (lobby := next(iter(hub.rooms.values()),None)) and lobby.race and all(key==1 for key in lobby.race.keys[:count]) and
                           lobby.race.last and any(car[0]>400 for car in lobby.race.last)):
                    if any(p.returncode is not None for p in children):
                        raise RuntimeError("Window closed early")
                    await asyncio.sleep(.05)
            slots = sorted(int(p.read_text()) for p in Path(folder).iterdir())
            assert slots == list(range(count))
            print(f"PASS {count} Windows client processes displayed 640x480 and controlled slots {slots}", flush=True)
            (Path(folder) / "stop").touch()
            lobby.action(next(iter(lobby.players.values())), {"type": "reset"})
            await asyncio.wait_for(asyncio.gather(*(p.wait() for p in children)), 8)
            assert all(p.returncode == 0 for p in children)
    finally:
        for p in children:
            if p.returncode is None:
                p.terminate()
        await asyncio.gather(*(p.wait() for p in children))
        await hub.close()


if __name__ == "__main__":
    if len(sys.argv)>1:
        driver(*(int(v) for v in sys.argv[1:4]),sys.argv[4])
    else:
        for count in (2,4):
            asyncio.run(run(count))
