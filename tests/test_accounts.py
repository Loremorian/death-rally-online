import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

from drmp.accounts import Accounts
from drmp.settings import RIVALS, nickname
from drmp.race import Race
from drmp.server import Server


class ResultTests(unittest.IsolatedAsyncioTestCase):
    async def test_fun_matches_skip_all_result_writes(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("ACE","password123")
        slots=[dict(kind="human",name="ACE"),*(dict(kind="bot",name=n) for n in RIVALS[:3])]
        before=list(db.db.iterdump())
        for mines,turbo in ((1,0),(0,1),(1,1)):
            cfg=dict(track=1,car=0,laps=1,unlimited_mines=mines,unlimited_turbo=turbo)
            db.finish(dict(id=f"fun-{mines}-{turbo}",mode="arcade",slots=slots,settings=cfg),
                      [[0,0,1,i+1,1] for i in range(4)],[[1,1100+i] for i in range(4)])
            self.assertEqual(list(db.db.iterdump()),before)

    def test_profile_upgrade_progress_and_duplicate_results(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            old = sqlite3.connect(path)
            old.executescript("""
                CREATE TABLE players(name TEXT PRIMARY KEY,salt BLOB,verifier BLOB,wins INTEGER DEFAULT 0);
                CREATE TABLE records(track INTEGER,car INTEGER,name TEXT,ticks INTEGER,PRIMARY KEY(track,car,name));
                CREATE TABLE finishes(id TEXT PRIMARY KEY);
                INSERT INTO players VALUES('ACE',X'01',X'02',7),('ROOKIE',X'03',X'04',0);
                INSERT INTO records VALUES(1,1,'ACE',1500);
                INSERT INTO finishes VALUES('old');
            """)
            old.close()
            db = Accounts(path)
            slots = [dict(kind="human",name="ACE"),dict(kind="human",name="ROOKIE"),
                     dict(kind="bot",name="SAM SPEED"),dict(kind="bot",name="JANE HONDA")]
            match = dict(id="old",slots=slots,settings=dict(track=2,car=2,laps=2))
            cars = [[0,0,2,1,1],[0,0,1,4,0],[0,0,2,2,1],[0,0,2,3,1]]
            laps = [[2,1000],[0,0],[2,1100],[2,1200]]
            db.finish(match,cars,laps)
            self.assertEqual(db.profile("ACE")["races"],0)
            match["id"] = "new"
            db.finish(match,cars,laps)
            db.finish(match,cars,laps)
            db.db.close()
            db = Accounts(path)
            try:
                self.assertEqual(db.profile("ACE"),dict(type="profile",name="ACE",found=True,wins=8,avatar=0,
                    races=1,finished=1,podiums=1,laps=2,multiplayer=1,tracks=2,models=2))
                self.assertEqual(db.profile("ROOKIE"),dict(type="profile",name="ROOKIE",found=True,wins=0,avatar=0,
                    races=1,finished=0,podiums=0,laps=0,multiplayer=1,tracks=0,models=0))
                self.assertEqual(db.profile("SAM SPEED"),dict(type="profile",name="SAM SPEED",found=True,
                    kind="bot",wins=0,races=1,finished=1,podiums=1,laps=2,multiplayer=1,tracks=1,models=1))
            finally:
                db.db.close()

    async def test_account_identity_and_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"players.db"
            db = Accounts(path)
            self.assertTrue(await db.login(nickname("Matt Miller"), "private pass"))
            self.assertFalse(await db.login(nickname("MATT MILLER"), "private pass"))
            with self.assertRaises(ValueError):
                await db.login("MATT MILLER","different pass")
            attempts = await asyncio.gather(*(db.login("OTHER",pw) for pw in ("test number 1","test number 2")),
                                            return_exceptions=True)
            self.assertEqual(attempts.count(True),1)
            self.assertTrue(all(nickname(n)==n for n in RIVALS))
            for invalid in ("Лев", "LONGERTHAN11", "a\nb"):
                with self.assertRaises(ValueError):
                    nickname(invalid)
            db.db.close()
            reopened=Accounts(path)
            self.assertFalse(await reopened.login("MATT MILLER","private pass"))
            reopened.db.close()

    def test_leaderboard_limits_filters_and_idempotence(self):
        db=Accounts(":memory:")
        def finish(name,track,car,ticks,ident):
            slots=[dict(name=name,kind="human"),dict(name="SAM SPEED",kind="bot")]
            match=dict(id=ident,slots=slots,settings=dict(track=track,car=car,laps=1))
            db.finish(match,[[0,0,1,1,1],[0,0,1,2,1]],[[1,ticks],[1,1000]])
        for i in range(105):
            name=f"P{i:03}"
            db.db.execute("INSERT INTO players(name,salt,verifier) VALUES(?,?,?)",(name,b"",b""))
            finish(name,2,1,4000+i,str(i))
        finish("P000",2,1,2900,"again")
        finish("P000",2,1,2000,"again")
        finish("P001",3,1,3123,"track")
        finish("P002",2,3,3333,"car")
        result=db.leaders(2,1)
        self.assertEqual((len(result["wins"]),len(result["laps"])),(100,15))
        self.assertEqual(result["wins"][0],("P000",2))
        self.assertEqual(result["laps"][:2],[("SAM SPEED",1000),("P000",2900)])
        self.assertEqual(db.leaders(3,1)["laps"],[("SAM SPEED",1000),("P001",3123)])
        self.assertEqual(db.leaders(2,3)["laps"],[("SAM SPEED",1000),("P002",3333)])
        db.db.close()

    async def test_reserved_account_and_server_wide_rival(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
            path = Path(folder)/"players.sqlite"
            db = Accounts(path)
            await db.login("PAST","existing password")
            await db.login("DUKE NUK-P1","already taken")
            with db.db:
                db.db.execute("UPDATE players SET name='DUKE NUKEM',wins=9 WHERE name='PAST'")
                db.db.execute("UPDATE wallets SET name='DUKE NUKEM',money=4321 WHERE name='PAST'")
                db.db.execute("UPDATE garage SET name='DUKE NUKEM',engine=1 WHERE name='PAST'")
                db.db.execute("INSERT INTO duels VALUES('DUKE NUKEM','PAST',3,2)")
                db.db.execute("INSERT INTO records VALUES(1,5,'DUKE NUKEM',1400)")
                db.db.execute("INSERT INTO driver_stats VALUES('DUKE NUKEM',10,10,10,10,10)")
            db.db.close()
            db = Accounts(path)
            cleanup.callback(db.db.close)
            with self.assertRaisesRegex(ValueError,"DUKE NUK-P2"):
                await db.login("Duke Nukem","existing password")
            self.assertFalse(await db.login("DUKE NUK-P2","existing password"))
            self.assertEqual(db.career.view("DUKE NUK-P2")["money"],4321)
            self.assertEqual(db.career.active("DUKE NUK-P2")["engine"],1)
            self.assertEqual(db.career.duel("DUKE NUK-P2","PAST"),[3,2])
            self.assertEqual(db.profile("DUKE NUK-P2")["races"],10)
            self.assertEqual(db.profile("DUKE NUKEM")["wins"],0)
            for n in RIVALS:
                with self.assertRaises(ValueError):
                    await db.login(n.lower(),"try to register")
            for room in ("first","second"):
                slots = [dict(name="DUKE NUK-P2",kind="human"),dict(name="DUKE NUKEM",kind="bot")]
                match = dict(id=room,slots=slots,settings=dict(track=1,car=0,laps=1,bot_cars=[5,0,0]))
                db.finish(match,[[0,0,1,2,1],[0,0,1,1,1]],[[1,2000],[1,1500]])
            self.assertEqual(db.profile("DUKE NUKEM")["wins"],2)
            self.assertEqual(db.leaders(1,5)["laps"],[("DUKE NUK-P2",1400),("DUKE NUKEM",1500)])

    async def test_one_human_with_bots_counts_exact_crossing_tick(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("RACER","Another test pass")
        hub=Server(db,None)
        slots=[dict(kind="human",name="RACER"),*(dict(kind="bot",name=n) for n in RIVALS[:3])]
        match=dict(id="season-test",slots=slots,settings=dict(track=1,car=0,laps=2))
        race=Race(match,["RACER"],lambda *_:None)
        race.report("RACER",dict(type="loaded",id=match["id"]))
        cars=[[10,10,1,i+1,0] for i in range(4)]
        crossings=[[0,0] for _ in range(4)]
        for tick in range(70,3711,70):
            race.tick=tick
            if tick>=1750:
                crossings[0]=[1,1723]
                cars[0][2]=2
            if tick>=3430:
                crossings[0]=[2,3399]
                cars[0][4]=1
            # Separate snapshots, as received through the wire codec.
            import json
            report=json.loads(json.dumps(dict(type="checkpoint",id=match["id"],hash=0,cars=cars,laps=crossings,tick=tick)))
            race.report("RACER",report)
        race.report("RACER",{**report,"type":"done"})
        result=await race.run()
        room=type("TestRoom",(),{"id":"test"})()
        from unittest.mock import AsyncMock
        with self.assertRaises(RuntimeError):
            await hub.record(room,race,result)
        self.assertEqual(db.profile("RACER")["races"],0)
        hub.verifier = AsyncMock()
        from drmp.replay import summary
        hub.verifier.check.side_effect = ValueError("Result mismatch")
        with self.assertRaises(RuntimeError):
            await hub.record(room,race,result)
        self.assertEqual(db.profile("RACER")["races"],0)
        hub.verifier.check.side_effect = None
        hub.verifier.check.reset_mock()
        hub.verifier.check.return_value = summary(race)
        await hub.record(room,race,result)
        hub.verifier.check.assert_awaited_once_with(race)
        board=db.leaders(1,0)
        self.assertEqual(board["wins"],[("RACER",1)])
        self.assertEqual(board["laps"],[("RACER",1723-190)])
