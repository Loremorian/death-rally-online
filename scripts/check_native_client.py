"""Drive the actual C++ controls and Dree processes against an isolated v8 server."""
import asyncio
import base64
import configparser
import ctypes as c
from ctypes import wintypes as w
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from check_service import Service
from check_network import Driver
from drmp import client_auth
from drmp.settings import RIVAL_MODELS

user = c.WinDLL("user32", use_last_error=True)
user.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
user.FindWindowExW.restype = w.HWND
user.GetDlgItem.argtypes = [w.HWND, c.c_int]
user.GetDlgItem.restype = w.HWND
user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.SendMessageW.restype = w.LPARAM
user.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.SetProcessDPIAware()


def window(pid, cls):
    hwnd = None
    while hwnd := user.FindWindowExW(None, hwnd, cls, None):
        owner = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, c.byref(owner))
        if owner.value == pid:
            return hwnd


def capture(hwnd, filename=None):
    from PIL import Image
    gdi = c.WinDLL("gdi32")
    for fn in ("CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject"):
        getattr(gdi, fn).restype = w.HANDLE
    gdi.CreateCompatibleDC.argtypes = [w.HDC]
    gdi.CreateCompatibleBitmap.argtypes = [w.HDC,c.c_int,c.c_int]
    gdi.SelectObject.argtypes = [w.HDC,w.HANDLE]
    gdi.DeleteObject.argtypes = [w.HANDLE]
    gdi.DeleteDC.argtypes = [w.HDC]
    gdi.GetDIBits.argtypes = [w.HDC,w.HBITMAP,w.UINT,w.UINT,c.c_void_p,c.c_void_p,w.UINT]
    user.PrintWindow.argtypes = [w.HWND,w.HDC,w.UINT]
    user.ReleaseDC.argtypes = [w.HWND,w.HDC]
    user.GetWindowDC.restype = w.HDC
    r = w.RECT()
    user.GetWindowRect(hwnd, c.byref(r))
    width, height = r.right-r.left, r.bottom-r.top
    dc = user.GetWindowDC(hwnd)
    mem = gdi.CreateCompatibleDC(dc)
    bitmap = gdi.CreateCompatibleBitmap(dc, width, height)
    old = gdi.SelectObject(mem, bitmap)
    try:
        assert user.PrintWindow(hwnd, mem, 0)
        gdi.SelectObject(mem, old)
        import struct
        info = struct.pack("<IiiHHIIiiII",40,width,-height,1,32,0,0,0,0,0,0)
        pixels = c.create_string_buffer(width*height*4)
        assert gdi.GetDIBits(mem,bitmap,0,height,pixels,info,0) == height
        image = Image.frombytes("RGB",(width,height),pixels.raw,"raw","BGRX")
        if filename:
            image.save(filename)
        return image
    finally:
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(mem)
        user.ReleaseDC(hwnd,dc)


def paint_fps(camera):
    title=c.create_unicode_buffer(256)
    user.GetWindowTextW(camera,title,len(title))
    words=title.value.split()
    return int(words[-2]) if words and words[-1]=="FPS" else 0


async def until(predicate, label, seconds=18):
    try:
        async with asyncio.timeout(seconds):
            while not (value := predicate()):
                await asyncio.sleep(.04)
    except TimeoutError:
        raise AssertionError(label) from None
    return value


class Client:
    def __init__(self, profile, exe, port, pin, index):
        address = f"127.0.0.1:{port}"
        self.name = f"NATIVE{index}"
        self.ini = profile / "DreeRally/client.ini"
        self.ini.parent.mkdir(parents=True)
        key = client_auth.pref_key("127.0.0.1", port)
        self.ini.write_text(f"[client]\naddress={address}\nnickname={self.name}\n{key}={pin or ''}\n", encoding="utf-16")
        self.proc = subprocess.Popen([exe], env={**os.environ, "LOCALAPPDATA":str(profile)})
        self.hwnd = None

    async def open(self):
        def find_lobby():
            assert self.proc.poll() is None, f"lobby exited with code {self.proc.returncode}"
            return window(self.proc.pid,"DreeLobbyNative")
        self.hwnd = await until(find_lobby, "lobby")
        await until(lambda: user.IsWindowVisible(self.hwnd) and user.GetDlgItem(self.hwnd,32), "controls")

    def control(self, ident):
        hwnd = user.GetDlgItem(self.hwnd,ident)
        assert hwnd, ident
        return hwnd

    def text(self, ident, value):
        buffer = c.create_unicode_buffer(value)
        assert user.SendMessageW(self.control(ident), 0xC, 0, c.addressof(buffer))

    def click(self, ident):
        if user.IsIconic(self.hwnd):
            user.ShowWindow(self.hwnd,9)
        control = self.control(ident)
        assert user.IsWindowEnabled(control), f"disabled {ident}"
        user.SendMessageW(control,0xF5,0,0)

    def combo(self, ident, index):
        control = self.control(ident)
        user.SendMessageW(control,0x14E,index,0)
        user.SendMessageW(self.hwnd,0x111,ident+(1<<16),control)

    def count(self, ident):
        return user.SendMessageW(self.control(ident),0x18B,0,0)

    def caption(self, ident):
        value = c.create_unicode_buffer(100)
        user.SendMessageW(self.control(ident),0x0D,len(value),c.addressof(value))
        return value.value

    def presence(self):
        buffer = c.create_unicode_buffer(96)
        user.SendMessageW(self.control(40), 0xD, len(buffer), c.addressof(buffer))
        return buffer.value.split()

    def close(self):
        if self.proc.poll() is None:
            if self.hwnd:
                user.PostMessageW(self.hwnd,0x10,0,0)
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait()


async def check_turbo_and_mine(hwnd,race):
    assert user.GetForegroundWindow()==hwnd,"test race needs focus"
    layout=user.GetKeyboardLayout(user.GetWindowThreadProcessId(hwnd,None))
    shift,alt=0xa0,0xa4
    def key(vk,down):
        user.keybd_event(vk,user.MapVirtualKeyW(vk,0),0 if down else 2,0)
    for order in ((shift,alt),(alt,shift)):
        try:
            for vk in order:
                assert user.GetForegroundWindow()==hwnd
                key(vk,True)
                await asyncio.sleep(.08)
            await until(lambda:race.keys[0]==80,"turbo and mine pressed together")
            assert not user.GetAsyncKeyState(shift)&0x8000,"Shift leaked into Windows shortcuts"
        finally:
            for vk in reversed(order): key(vk,False)
        await until(lambda:race.keys[0]==0,"both modifiers released")
        assert user.GetKeyboardLayout(user.GetWindowThreadProcessId(hwnd,None))==layout


async def race(count, mixed, exe, screenshot=None, wan=False,fun=False,graphics=False,adversary=False,random_grid=False,finish_session=False,check_fullscreen=True):
    manifest = json.loads((exe.parent/"assets.json").read_text())
    hub = Service(countdown=.1,assets=manifest["sha256"])
    clients = []
    verification_started = asyncio.Event()
    allow_finish = asyncio.Event()
    if finish_session:
        check_result = hub.verifier.check
        async def delayed_check(race):
            verification_started.set()
            await asyncio.wait_for(allow_finish.wait(), 12)
            return await check_result(race)
        hub.verifier.check = delayed_check
    legacy = None
    port = await hub.listen(port=0)
    public_port = port
    proxy = None
    if wan:
        from check_slow_link import SlowLink
        proxy = SlowLink(port)
        public_port = await proxy.listen()
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
        try:
            for index in range(count-int(mixed)):
                client = Client(Path(folder)/str(index),exe,public_port,hub.fingerprint if count>1 else None,index)
                clients.append(client)
                await client.open()
                if graphics:
                    client.click(148)
                    assert client.caption(149).startswith("☐")
                    assert client.caption(150).startswith("☐")
                    if index == 1:
                        client.click(149)
                        client.click(150)
                        assert client.caption(149).startswith("☑")
                        assert client.caption(150).startswith("☑")
                        prefs=client.ini.read_text("utf-16")
                        assert "graphics_widescreen=1" in prefs and "graphics_enhanced=1" in prefs
                    client.click(26)
                rect = w.RECT()
                user.GetClientRect(client.hwnd, c.byref(rect))
                assert (rect.right, rect.bottom) == (900,600)
                assert not user.GetWindowLongW(client.hwnd,-16) & (0x40000 | 0x10000)
                if index == 0:
                    assert client.presence()[0] == "Online"
                    for option, online, code, license_label in (
                        (1,"Онлайн","ru","Лицензии"), (2,"En","es","Licencias"),
                        (3,"在线","zh","许可证"), (0,"Online","en","Licenses")
                    ):
                        client.combo(41,option)
                        assert client.presence()[0] == online
                        label = c.create_unicode_buffer(64)
                        user.GetWindowTextW(client.control(42),label,len(label))
                        assert label.value == license_label
                        assert f"language={code}" in client.ini.read_text("utf-16")
                        assert (exe.parent / "licenses" / f"{code}.html").is_file()
                client.text(12,"Native password 8")
                if count == 1:
                    capture(client.hwnd, ROOT/"build/native-login.png")
                client.click(13)
                if count == 1:
                    capture(client.hwnd, ROOT/"build/native-login-checked.png")
                client.click(14)
                await until(lambda: client.name in hub.online, "login")
                await until(lambda: "Registered" in client.caption(49), "registration beside nickname")
                await until(lambda: client.caption(48).endswith(" ms"), "server ping")
                if wan:
                    assert int(client.caption(48).split()[1]) >= 80, client.caption(48)
                await until(lambda: client.presence() == ["Online", str(index+1), "·", "Racing", "0"],
                            "authenticated population")
                if index == 0:
                    client.text(18,"Night Rally")
                    client.click(19)
                    room = await until(lambda: next(iter(hub.rooms.values()),None),"create")
                    await until(lambda: user.IsWindowVisible(client.control(22)), "ready button")
                    client.click(54)
                    await until(lambda:user.IsWindowVisible(client.control(61)),"portrait picker")
                    if count == 1: capture(client.hwnd, ROOT/"build/native-portraits.png")
                    client.click(61)
                    await until(lambda:hub.db.profile(client.name)["avatar"]==6,"portrait saved")
                    track = 10 if adversary else 2 if count > 1 else 1
                    client.click(100 + track - 1)
                    await until(lambda: room.settings["track"] == track, "track")
                    if adversary:
                        client.click(126)
                        await until(lambda: room.settings["car"] == 6, "Adversary car")
                    client.combo(50,3)
                    await until(lambda: room.settings["bot_cars"][0]==2,"bot car")
                    client.click(53)
                    await until(lambda:room.settings["bot_same"]==1,"same car")
                    assert not user.IsWindowEnabled(client.control(50))
                    client.click(53)
                    await until(lambda:room.settings["bot_same"]==0,"auto restored")
                    client.combo(32,0)
                    await until(lambda: room.settings["laps"]==1,"one lap")
                    if fun:
                        assert all(user.IsWindowVisible(client.control(i)) for i in (85,86,22))
                        for ident,name in ((85,"unlimited_mines"),(86,"unlimited_turbo")):
                            client.click(ident)
                            await until(lambda:room.settings[name]==1,"fun setting")
                        capture(client.hwnd,ROOT/"build/native-fun.png")
                    if random_grid:
                        client.click(87)
                        await until(lambda:room.settings.get("random_grid")==1,"Random loadout")
                        assert not user.IsWindowVisible(client.control(126))
                        assert not user.IsWindowVisible(client.control(100))
                        assert not user.IsWindowEnabled(client.control(85))
                        client.click(86)
                        await until(lambda:room.room_type=="Arcade-random-fun","combined room type")
                        client.click(86)
                        await until(lambda:room.room_type=="Arcade-random","ranked random room")
                    if screenshot:
                        await asyncio.sleep(.2)
                        capture(client.hwnd, screenshot)
                else:
                    client.text(15,"absent")
                    assert client.count(16)==0
                    if random_grid:
                        client.text(15,"arcade-random")
                        await until(lambda:client.count(16)==1,"live random room type")
                        row=c.create_unicode_buffer(256)
                        user.SendMessageW(client.control(16),0x189,0,c.addressof(row))
                        assert row.value.startswith("[Arcade-random] "),row.value
                    client.text(15,"night")
                    await until(lambda: client.count(16)==1, "matching room")
                    client.click(17)
                    await until(lambda: len(room.players)==index+1,"join")
            if mixed:
                legacy=Driver()
                await legacy.join(hub,port,len(clients),"LEGACY",room.id)
                legacy.send({"type":"ready","value":True})
                sizes = {"t":0,"tick":0}
                packets = {"t":0,"tick":0}
                forward = room.send
                def meter(writer, packet):
                    if isinstance(packet, bytes):
                        kind = json.loads(packet)["type"]
                        sizes[kind] += len(packet)
                        packets[kind] += 1
                    forward(writer, packet)
                room.send = meter
            for client in clients:
                await until(lambda: user.IsWindowVisible(client.control(22)), "roster")
                client.click(22)
            await until(room.all_ready,"ready")
            if count<4:
                await until(lambda:user.IsWindowEnabled(clients[0].control(23)),"start enabled")
                clients[0].click(23)
            current = await until(lambda:room.race,"race starts")
            cameras = [await until(lambda:window(client.proc.pid,"DreeRaceNative"),"race window") for client in clients]
            for client, camera in zip(clients, cameras):
                await until(lambda: client.presence() == ["Online", str(count), "·", "Racing", str(count)],
                            "live racing population")
                for size in (0, 1):  # WM_GETICON, small and large.
                    icon = user.SendMessageW(client.hwnd, 0x7F, size, 0)
                    assert icon and icon == user.SendMessageW(camera, 0x7F, size, 0)
            async with asyncio.timeout(18):
                while current.tick < 10:
                    if legacy: legacy.poll()
                    await asyncio.sleep(.01)
            if proxy:
                proxy.interrupt_downlink = True
            for camera in cameras:
                user.PostMessageW(camera,0x100,0x26,0)
            async with asyncio.timeout(80):
                while min(current.confirmed)<350 or any(key!=1 for key in current.keys[:len(cameras)]):
                    if legacy: legacy.poll()
                    for index,camera in enumerate(cameras):
                        if current.tick%15==0 and current.keys[index]!=1:
                            user.PostMessageW(camera,0x100,0x26,0)
                    assert room.race is current and not current.error,current.error
                    await asyncio.sleep(.006)
            assert len(current.match["slots"])==4
            assert sum(s["kind"]=="bot" for s in current.match["slots"])==4-count
            bot_grid = [s for s in current.match["slots"] if s["kind"] == "bot"]
            if random_grid:
                models = [s["loadout"]["car"] for s in current.match["slots"]]
                assert all(m in range(6) and abs(m-models[0]) <= 1 for m in models)
            elif bot_grid:
                assert [RIVAL_MODELS[s["rival"]] for s in bot_grid] == [2] + [1]*(len(bot_grid)-1), current.match
            assert current.match["slots"][0]["avatar"] == 6
            print(f"{count} drivers synchronised, all native cameras accepted input",flush=True)
            for camera in cameras:user.PostMessageW(camera,0x101,0x26,0)
            frame=capture(cameras[0])
            centre=frame.crop((frame.width//4, frame.height//4, frame.width*3//4, frame.height*3//4))
            assert len(centre.getcolors(1_000_000)) > 12, "empty race camera"
            if graphics:
                for index,camera in enumerate(cameras):
                    size=w.RECT()
                    user.GetClientRect(camera,c.byref(size))
                    ax,ay=(4,3) if index==0 else (16,9)
                    assert abs(size.right*ay-size.bottom*ax)<=ay,(size.right,size.bottom)
                    capture(camera,ROOT/"build"/f"race-{ax}x{ay}.png")
                camera=cameras[1]
                style=user.GetWindowLongW(camera,-16)
                user.SendMessageW(camera,0x104,13,1<<29)
                assert user.GetWindowLongW(camera,-16)!=style
                await asyncio.sleep(2)
                full=capture(camera,ROOT/"build/race-wide-fullscreen.png")
                print(f"Enhanced fullscreen: {paint_fps(camera)} paint FPS",flush=True)
                if full.width*9==full.height*16:
                    right=full.crop((full.width-64,100,full.width,full.height-100))
                    assert len(right.getcolors(1_000_000)) > 12,"black bar at right in fullscreen"
                user.SendMessageW(camera,0x104,13,1<<29)
                assert user.GetWindowLongW(camera,-16)==style
                print("PASS classic and enhanced cameras in one race, widescreen fullscreen and saved preferences.",flush=True)
            if count == 1 and check_fullscreen:
                style=user.GetWindowLongW(cameras[0],-16)
                print("Network window paint FPS:",paint_fps(cameras[0]),flush=True)
                user.SendMessageW(cameras[0],0x104,13,1<<29)
                assert user.GetWindowLongW(cameras[0],-16) != style
                await asyncio.sleep(2.1)
                print("Network fullscreen paint FPS:",paint_fps(cameras[0]),flush=True)
                if fun:
                    await check_turbo_and_mine(cameras[0],current)
                    class Cursor(c.Structure):
                        _fields_=[("size",w.DWORD),("flags",w.DWORD),("handle",w.HANDLE),("pos",w.POINT)]
                    assert user.SendMessageW(cameras[0],0x20,cameras[0],1)==1
                    cursor=Cursor(size=c.sizeof(Cursor))
                    assert user.GetCursorInfo(c.byref(cursor)) and not cursor.flags&1,"fullscreen cursor visible"
                user.SendMessageW(cameras[0],0x104,13,1<<29)
                assert user.GetWindowLongW(cameras[0],-16) == style
            if finish_session:
                await asyncio.wait_for(verification_started.wait(),180)
                host = next(iter(room.players.values()))
                session_id = host.id
                # Close the race window while the server is still checking the result.
                user.PostMessageW(cameras[0],0x10,0,0)
                await until(lambda:not user.IsWindowVisible(cameras[0]),"race camera closed")
                assert hub.members.get(session_id) is room
                hub.action(host,dict(type="leave",race=current.match["id"]))
                assert hub.members.get(session_id) is room
                allow_finish.set()
            if count==1:
                async with asyncio.timeout(130):
                    while room.race:
                        if legacy:legacy.poll()
                        await asyncio.sleep(.006)
                assert len(current.finished)==count and not current.error,current.error
            else:
                room.action(next(iter(room.players.values())),{"type":"reset"})
            client=clients[0]
            await until(lambda:not window(client.proc.pid,"DreeRaceNative"),"back in lobby")
            await until(lambda: client.presence() == ["Online", str(count), "·", "Racing", "0"],
                        "race population after finish/reset")
            if count == 1:
                await until(lambda: user.IsWindowVisible(client.control(43)), "post-race standings")
                assert hub.db.profile(client.name)["races"] == int(not fun)
                for bot in bot_grid:
                    assert hub.db.profile(bot["name"])["races"] == int(not fun)
                if finish_session:
                    hub.action(host,dict(type="leave",race=current.match["id"]))
                    client.click(43)
                    await until(lambda:user.IsWindowVisible(client.control(22)),"returned to original room")
                    assert hub.online[client.name].id == session_id
                    client.click(22)
                    await until(lambda:room.all_ready(),"ready for next race")
                    client.click(23)
                    next_race = await until(lambda:room.race,"next race in same room")
                    assert next_race.match["id"] != current.match["id"]
                    hub.action(host,dict(type="leave",race=current.match["id"]))
                    await until(lambda: min(next_race.confirmed)>=70,"same session drives again")
                    print("PASS finish, close while verifying, lobby and next race in the original session.",flush=True)
                    return
                if fun:
                    assert not hub.db.career.news()["stories"] and not hub.db.leaders(1,0)["laps"]
                    print("PASS inline Fun settings, finish, no human or bot stats.",flush=True)
                    return
                capture(client.hwnd, ROOT/"build/native-results.png")
                client.click(43)
            else:
                assert not user.IsWindowVisible(client.control(43))
                assert hub.db.profile(client.name)["races"] == 0
            client.click(27)
            await until(lambda:client.count(30)>0 and client.count(31)>0,"rankings")
            if count == 1:
                rival = next(s for s in bot_grid if hub.db.profile(s["name"])["laps"])
                car = RIVAL_MODELS[rival["rival"]]
                client.combo(29,car)
                rows = hub.db.leaders(1,car)["laps"]
                rival_name = rows[0][0]
                def selected_rival():
                    buf = c.create_unicode_buffer(256)
                    user.SendMessageW(client.control(31),0x189,0,c.addressof(buf))
                    return rival_name in buf.value
                await until(selected_rival,"rival in lap leaderboard")
                user.SendMessageW(client.control(31),0x186,0,0)
                user.SendMessageW(client.hwnd,0x111,31+(2<<16),client.control(31))
                await until(lambda:client.caption(45)==rival_name,"rival profile from leaderboard")
                await asyncio.sleep(.2)
                capture(client.hwnd,ROOT/"build/native-rival.png")
                client.click(27)
            client.click(44)
            await until(lambda: user.IsWindowVisible(client.control(46)), "profile search")
            label = c.create_unicode_buffer(64)
            user.GetWindowTextW(client.control(47),label,len(label))
            assert label.value == "My profile"
            target = clients[-1].name if not mixed else "LEGACY"
            client.text(45, target.lower())
            client.click(46)
            if count == 1:
                await asyncio.sleep(.2)
                capture(client.hwnd, ROOT/"build/native-profile.png")
            assert "Native password" not in client.ini.read_text("utf-16")
            assert hub.fingerprint in client.ini.read_text("utf-16")
            profile=configparser.ConfigParser(interpolation=None)
            profile.read(client.ini,encoding="utf-16")
            key=client_auth.pref_key("127.0.0.1",public_port,client.name)
            assert client_auth.protect(base64.b64decode(profile["client"][key]),True)==b"Native password 8"
            print(f"PASS {count} players ({len(clients)} C++, {int(mixed)} v8 Python) + {4-count} bots, {min(current.confirmed)} confirmed ticks, {len(current.finished)} finishes",flush=True)
            if mixed:
                assert 0 < sizes["t"] < sizes["tick"] * .25
                assert packets["t"] < packets["tick"] * .5
                print(f"Downstream race inputs, same race: compact {sizes['t']} bytes/{packets['t']} messages; legacy {sizes['tick']} bytes/{packets['tick']} messages.",flush=True)
        except Exception:
            for client in clients:
                print(f"Test failure: client={client.name}, process={client.proc.poll()}, lobby={window(client.proc.pid,'DreeLobbyNative')}, connected={client.name in hub.online}",flush=True)
                if client.hwnd and user.IsWindow(client.hwnd):
                    capture(client.hwnd, ROOT/"build/native-failure.png")
            if "current" in locals():
                print(f"tick={current.tick} confirmed={current.confirmed} reports={len(current.finished)} error={current.error}",flush=True)
            raise
        finally:
            for client in clients:client.close()
            if legacy:
                try: await legacy.close()
                except (OSError, TimeoutError): pass
            await hub.close()
            if proxy:
                await proxy.close()


async def offline_results(exe):
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
        client = Client(Path(folder), exe, 27960, None, 0)
        try:
            await client.open()
            client.combo(32, 0)
            client.click(25)
            camera=await until(lambda:window(client.proc.pid,"DreeRaceNative"),"offline camera")
            await until(lambda:paint_fps(camera),"first displayed frame rate")
            for mode in ("window","fullscreen"):
                if mode=="fullscreen": user.SendMessageW(camera,0x104,13,1<<29)
                samples=[]
                for _ in range(4):
                    await asyncio.sleep(1.1)
                    samples.append(paint_fps(camera))
                print(f"{mode} paint FPS: {samples}",flush=True)
                assert min(samples)>0
            user.SendMessageW(camera,0x104,13,1<<29)
            await until(lambda: user.IsWindowVisible(client.control(43)), "offline finish table", 150)
            capture(client.hwnd, ROOT/"build/native-offline-results.png")
            client.click(43)
            await until(lambda: user.IsWindowVisible(client.control(25)), "offline lobby after results")
            print("PASS offline one-lap race + three bots, standings and return to lobby", flush=True)
        finally:
            client.close()


async def career_ui(exe):
    manifest=json.loads((exe.parent/"assets.json").read_text())
    hub=Service(countdown=.08,assets=manifest["sha256"],laps=1)
    port=await hub.listen(port=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
        clients=[]
        try:
            for i in range(2):
                cl=Client(Path(folder)/str(i),exe,port,hub.fingerprint,i)
                clients.append(cl)
                await cl.open(); cl.text(12,"Native password 8"); cl.click(14)
                await until(lambda:cl.name in hub.online,"career login")
            first,friend=clients
            first.click(54); await until(lambda:user.IsWindowVisible(first.control(61)),"choose portrait")
            capture(first.hwnd,ROOT/"build/native-portraits.png")
            first.click(61)
            await until(lambda:hub.db.avatar(first.name)==6,"portrait sync")
            first.click(65)
            await until(lambda:user.IsWindowVisible(first.control(70)),"starting garage")
            data=hub.db.career.view(first.name)
            assert data["money"]==100 and data["active"]==0
            capture(first.hwnd,ROOT/"build/native-garage.png")
            # Give only the guest test funds, then buy, upgrade, and equip a different car via the UI.
            with hub.db.db:
                hub.db.db.execute("UPDATE wallets SET money=5000 WHERE name=?",(friend.name,))
                hub.db.db.execute("UPDATE garage SET damage=14 WHERE name=?",(friend.name,))
            friend.click(65)
            await until(lambda:user.IsWindowVisible(friend.control(70)),"guest garage")
            friend.click(71)
            await until(lambda:friend.caption(71).startswith("−4%"),"partial repair quote")
            friend.click(71)
            await until(lambda:not user.IsWindowEnabled(friend.control(71)),"fully repaired")
            assert hub.db.career.view(friend.name)["money"]==4970
            friend.click(121); friend.click(69)
            await until(lambda:hub.db.career.view(friend.name)["cars"][1]["owned"],"bought Dervish")
            await until(lambda:user.IsWindowEnabled(friend.control(70)) and user.IsWindowVisible(friend.control(70)),"drive purchase")
            friend.click(70)
            await until(lambda:hub.db.career.active(friend.name)["car"]==1,"equipped Dervish")
            await asyncio.sleep(.15)
            friend.click(72)
            await until(lambda:hub.db.career.active(friend.name)["engine"]==1,"upgrade applied")
            first.click(26); first.text(18,"Career Night"); first.click(68)
            meet=await until(lambda:next(iter(hub.meets.values()),None),"created career board")
            friend.click(26)
            await until(lambda:friend.count(16)==1,"public career room"); friend.click(17)
            for cl in clients:
                await until(lambda:user.IsWindowVisible(cl.control(94)) and user.IsWindowVisible(cl.control(70)),
                            "workshop on entering career")
                user.PostMessageW(cl.hwnd,0x100,13,0)
                await until(lambda:user.IsWindowVisible(cl.control(95)),"black market")
                if cl is friend:
                    capture(cl.hwnd,ROOT/"build/native-market.png")
                    user.PostMessageW(cl.hwnd,0x100,0x27,0)
                    user.PostMessageW(cl.hwnd,0x100,13,0)
                    await until(lambda:"mines" in hub.db.career.view(friend.name)["supplies"],"keyboard mine purchase")
                    await until(lambda:not user.IsWindowEnabled(cl.control(95)),"keyboard purchase confirmed")
                    for item,control in (("spikes",96),("rocket",97),("sabotage",98)):
                        cl.click(control)
                        await until(lambda:item in hub.db.career.view(friend.name)["supplies"],"market purchase "+item)
                        await until(lambda:not user.IsWindowEnabled(cl.control(control)),"purchase confirmed")
                    cl.click(75)
                else:
                    user.PostMessageW(cl.hwnd,0x100,13,0)
                await until(lambda:user.IsWindowVisible(cl.control(76)),"career board after market")
            await until(lambda:sum(len(h.signups) for h in meet.heats)>=1,"gradual signups",30)
            tier=next(i for i,h in enumerate(meet.heats) if h.signups)
            await until(lambda:user.IsWindowVisible(first.control(90+tier)),"host clear bots")
            assert not user.IsWindowVisible(friend.control(90+tier))
            first.click(90+tier)
            await until(lambda:not meet.heats[tier].signups,"cleared selected heat")
            players_first = "--players-first" in sys.argv
            if players_first:
                first.click(88)
                await until(lambda:meet.players_first and not any(h.signups for h in meet.heats),"reserved human places")
                assert not user.IsWindowEnabled(friend.control(88))
            capture(first.hwnd,ROOT/"build/native-career-board.png")
            for key in (0x27,0x25,13): user.PostMessageW(friend.hwnd,0x100,key,0)
            await until(lambda:friend.name in [p.name for p in meet.heats[0].players.values()],"guest signed up")
            user.PostMessageW(first.hwnd,0x100,13,0)
            lane=meet.heats[0]
            if players_first:
                await until(lambda:len(lane.players)==2 and user.IsWindowVisible(first.control(22)),"both people signed up")
                friend.click(22)
                await until(lambda:hub.online[friend.name].ready,"guest ready")
                assert lane.race is None and not lane.signups
                first.click(22)
            race=await until(lambda:lane.race,"career engine start")
            assert race.match["settings"]["laps"]==4
            assert not user.IsWindowVisible(first.control(22)) and not user.IsWindowVisible(first.control(23))
            await until(lambda:min(race.confirmed)>=350,"two different cars stay in sync",45)
            drivers = {s["name"]:s for s in race.match["slots"] if s["kind"]=="human"}
            assert drivers[first.name]["loadout"]["car"]==0
            assert drivers[friend.name]["loadout"]["car"]==1
            assert drivers[friend.name]["loadout"]["engine"]==1
            assert set(drivers[friend.name]["supplies"])=={"mines","spikes","rocket","sabotage"}
            assert not hub.db.career.view(friend.name)["supplies"]
            assert any(25<=s.get("sabotage_damage",0)<=49 for s in race.match["slots"])
            assert drivers[first.name]["avatar"]==6
            assert not race.error
            print("PASS two native career clients: purchased and upgraded Dervish vs stock Vagabond, matching checkpoints.",flush=True)
            hub.action(lane.players[lane.host_id],{"type":"reset"})
            await until(lambda:not window(first.proc.pid,"DreeRaceNative"),"first heat ended")
            for cl in clients:
                if user.IsIconic(cl.hwnd): user.ShowWindow(cl.hwnd,9)
            await until(lambda:not window(friend.proc.pid,"DreeRaceNative") and user.IsWindowEnabled(friend.control(75)),
                        "guest back in waiting heat")
            friend.click(21)
            await until(lambda:len(meet.players)==1,"friend leaves hall")
            first.click(75)
            await until(lambda:user.IsWindowVisible(first.control(76)),"next signup board")
            first.click(76)
            if players_first:
                await until(lambda:lane.state=="boarding" and user.IsWindowVisible(first.control(22)),"solo signup")
                first.click(22)
            current=await until(lambda:lane.race,"next race")
            await until(lambda:lane.race is None,"natural career finish",360)
            if current.error or current.damage is None:
                capture(first.hwnd,ROOT/"build/native-career-failure.png")
                raise AssertionError((current.match,current.tick,current.confirmed,current.error,list(hub.online)))
            assert hub.db.profile(first.name)["races"]==1
            await until(lambda:user.IsWindowVisible(first.control(43)),"finish receipt")
            capture(first.hwnd,ROOT/"build/native-results.png")
            assert first.caption(43)=="To workshop"
            user.PostMessageW(first.hwnd,0x100,13,0)
            await until(lambda:user.IsWindowVisible(first.control(110)) or user.IsWindowVisible(first.control(70)),
                        "garage or post-race notice")
            if user.IsWindowVisible(first.control(110)):
                capture(first.hwnd,ROOT/"build/native-garage-notice.png")
                user.PostMessageW(first.hwnd,0x100,13,0)
            await until(lambda:user.IsWindowVisible(first.control(70)),"workshop after race")
            assert user.IsWindowVisible(first.control(94))
            first.click(66)
            await until(lambda:user.IsWindowVisible(first.control(81)),"newspaper")
            await asyncio.sleep(.2)
            capture(first.hwnd,ROOT/"build/native-newspaper.png")
            assert hub.db.career.news()["stories"]
            first.click(27); first.click(67)
            await asyncio.sleep(.2)
            capture(first.hwnd,ROOT/"build/native-server-stats.png")
            assert hub.db.career.stats(2)["peak"]==2
            print("PASS native career finish, damage settlement, scoreboard, newspaper and server records.",flush=True)
        finally:
            for cl in clients: cl.close()
            await hub.close()


async def directory(exe, screenshot=None):
    assets = json.loads((exe.parent / "assets.json").read_text())["sha256"]
    hub = Service(countdown=.1, assets=assets)
    port = await hub.listen(port=0)
    peers = []
    with tempfile.TemporaryDirectory(dir=ROOT/"build") as temp:
        client = Client(Path(temp), exe, port, hub.fingerprint, 0)
        try:
            await client.open()
            for i in range(22):
                name = f"ROOM {i+1:02}"
                await hub.db.login(name, "Test password")
                peer = await hub.client(port, name, assets)
                peers.append(peer)
            client.text(12, "Native password 8")
            client.click(14)
            await until(lambda: client.count(16)==22, "all rooms visible")
            await until(lambda:client.caption(93)=="Registered players 23", "registered player count")
            table = client.control(16)
            def check_rows():
                rect = w.RECT()
                user.GetClientRect(table, c.byref(rect))
                row_height = user.SendMessageW(table, 0x1A1, 0, 0)  # LB_GETITEMHEIGHT
                assert row_height > 0 and rect.bottom // row_height >= 20, (rect.bottom, row_height)
            check_rows()
            if screenshot:
                capture(client.hwnd, screenshot)
            user.SendMessageW(table, 0x197, 2, 0)  # LB_SETTOPINDEX
            user.SendMessageW(table, 0x186, 21, 0)  # LB_SETCURSEL
            client.click(17)
            await until(lambda: user.IsWindowVisible(client.control(22)), "joined last room")
            check_rows()
            other = next(iter(hub.rooms.values()))
            owner = next(iter(other.players.values()))
            def action(kind, **kwargs):
                hub.action(owner, {"type":kind, **kwargs})
            action("ready", value=True)
            action("start")
            await until(lambda:client.count(16)==21, "started room hidden from another room")
            await until(lambda:client.presence()==["Online","23","·","Racing","1"], "one racing")
            client.text(15, other.title)
            assert client.count(16)==0
            action("reset")
            await until(lambda:client.count(16)==1, "room reappears under active search")
            assert user.IsWindowVisible(client.control(22))
            print("PASS 22 rooms, >=20 complete rows, joined last room, live directory, search and return after reset",flush=True)
        finally:
            client.close()
            for _,writer,_ in peers:
                writer.close()
            await asyncio.gather(*(w.wait_closed() for _,w,_ in peers),return_exceptions=True)
            await hub.close()


if __name__=="__main__":
    exe = Path(os.environ.get("DRMP_TEST_CLIENT_EXE", ROOT/"Client/DreeClient.exe"))
    if "--finish-session" in sys.argv:
        asyncio.run(race(1,False,exe,random_grid=True,finish_session=True,check_fullscreen=False))
        sys.exit(0)
    if "--random-grid" in sys.argv:
        asyncio.run(race(2,False,exe,random_grid=True))
        sys.exit(0)
    if "--adversary" in sys.argv:
        asyncio.run(race(4,False,exe,adversary=True))
        sys.exit(0)
    if "--offline-results" in sys.argv:
        asyncio.run(offline_results(exe))
        sys.exit(0)
    if "--one" in sys.argv:
        asyncio.run(race(1,False,exe))
        sys.exit(0)
    if "--graphics" in sys.argv:
        asyncio.run(race(2,False,exe,graphics=True))
        sys.exit(0)
    if "--career" in sys.argv:
        logging.basicConfig(filename=ROOT/"build/native-career-session.log",level=logging.INFO,filemode="w",encoding="utf-8")
        asyncio.run(career_ui(exe))
        sys.exit(0)
    if "--fun" in sys.argv or "--fun-panel" in sys.argv:
        asyncio.run(race(1,False,exe,fun=True,check_fullscreen="--fun" in sys.argv))
        sys.exit(0)
    if "--wan" in sys.argv:
        asyncio.run(race(2,True,exe,wan=True))
        sys.exit(0)
    if "--directory" in sys.argv:
        asyncio.run(directory(exe, ROOT/"build/native-rooms.png"))
        sys.exit(0)
    for count,mixed in ((2,True),(4,False),(1,False)):
        asyncio.run(race(count,mixed,exe,sys.argv[1] if len(sys.argv)>1 and count==2 else None))

