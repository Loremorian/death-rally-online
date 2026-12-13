"""Temporary authenticated server shared by multiplayer regression checks."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"build/server-deps"))
from drmp.accounts import Accounts
from drmp.race import PROTOCOL
from drmp.replay import Verifier
from drmp.server import Server
from drmp.server_tls import server_context


class Service(Server):
    def __init__(self, *, runtime=None, **settings):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/"build")
        path=Path(self.temp.name)
        tls,self.fingerprint=server_context(path)
        runtime = Path(runtime or os.environ.get("DRMP_TEST_RUNTIME",ROOT/"Client")).resolve()
        if "verifier" not in settings and sys.platform == "win32" and (runtime/"DreeRally.exe").is_file():
            settings["verifier"] = Verifier(runtime)
        super().__init__(Accounts(path/"test.sqlite3"),tls,client_version=(ROOT/"VERSION").read_text().strip(),**settings)

    async def client(self,port,name,assets,version=PROTOCOL,password="Test password",room=None,enter=True,presence=False,client_version=None,compact_ticks=False):
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname=False
        tls.verify_mode=ssl.CERT_NONE
        r,w=await asyncio.open_connection("127.0.0.1",port,ssl=tls)
        assert hashlib.sha256(w.get_extra_info("ssl_object").getpeercert(True)).hexdigest()==self.fingerprint
        def send(packet):
            w.write(json.dumps(packet).encode()+b"\n")
        send(dict(type="hello",version=version,client_version=client_version or (ROOT/"VERSION").read_text().strip(),name=name,password=password,assets=assets,
                  **({"compact_ticks": True} if compact_ticks else {}), **({"presence": True} if presence else {})))
        first=json.loads(await asyncio.wait_for(r.readline(),6))
        if first["type"]=="welcome" and enter:
            assert json.loads(await r.readline())["type"]=="rooms"
            send(dict(type="join",room=room) if room else dict(type="create",title=name))
            while True:
                state=json.loads(await asyncio.wait_for(r.readline(),4))
                if state["type"]=="error":
                    first=state
                    break
                if state["type"]=="lobby":
                    break
        return r,w,first

    async def close(self):
        await super().close()
        self.temp.cleanup()
