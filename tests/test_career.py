import asyncio
import random
import unittest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from check_service import Service
from drmp.accounts import Accounts
from drmp.career import TRACK_POOLS
from drmp.race import Race
from drmp.settings import RIVALS, RIVAL_MODELS


class CareerTests(unittest.IsolatedAsyncioTestCase):
    async def test_forfeit_applies_verified_wreck_without_prizes_or_records(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("FIRST","password123")
        with db.db:
            db.db.execute("UPDATE garage SET engine=1 WHERE name='FIRST'")
            db.db.execute("UPDATE wallets SET money=5000 WHERE name='FIRST'")
            db.db.execute("INSERT INTO career_streaks VALUES('FIRST',2)")
            db.db.execute("INSERT INTO race_supplies VALUES('one','FIRST',0,'mines')")
        slots=[dict(name="FIRST",kind="human",loadout=dict(car=0)),
               *(dict(name=n,kind="bot") for n in RIVALS[:3])]
        match=dict(id="one",slots=slots,mode="career",tier=0,settings=dict(track=1,car=0,laps=1))
        cars=[[0,0,1,4,0]]+[[0,0,1,i+1,1] for i in range(3)]
        for _ in range(2):
            db.finish(match,cars,[[1,500]]*4,[100,0,0,0],[10,0,0,0],forfeited={"FIRST"})
        self.assertEqual(db.career.view("FIRST")["money"],100)
        self.assertEqual(db.career.active("FIRST")["engine"],0)
        self.assertEqual(db.profile("FIRST")["races"],0)
        self.assertEqual(db.db.execute("SELECT wins FROM career_streaks").fetchone()[0],0)
        self.assertEqual(db.db.execute("SELECT count(*) FROM race_supplies").fetchone()[0],0)
        self.assertEqual(db.db.execute("SELECT races,wrecks FROM career_history").fetchone(),(1,1))
        match["id"]="two"
        for _ in range(2):
            db.abandon(match,[35,0,0,0])
        self.assertEqual(db.career.active("FIRST")["damage"],35)
        self.assertEqual(db.career.stats(0)["races"],1)
        self.assertEqual(db.db.execute("SELECT races,wrecks FROM career_history").fetchone(),(2,1))

    def test_canceled_race_returns_reserved_item_once_across_restart(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            path = Path(folder)/"garage.sqlite3"
            db = Accounts(path)
            with db.db:
                db.db.execute("INSERT INTO race_supplies VALUES('race','DRIVER',0,'rocket')")
            db.db.close()
            db = Accounts(path)
            try:
                db.career.return_supplies("race")
                self.assertEqual(db.career.equipped("DRIVER",0), ["rocket"])
                self.assertEqual(db.db.execute("SELECT count(*) FROM race_supplies").fetchone()[0],0)
            finally:
                db.db.close()

    async def test_arcade_rematch_still_starts(self):
        hub=Service(countdown=0,assets="a"*64)
        port=await hub.listen(port=0)
        writers=[]
        try:
            for name in ("FIRST", "FRIEND"):
                _,writer,_=await hub.client(port,name,"a"*64,enter=False)
                writers.append(writer)
            first,friend=hub.online.values()
            hub.action(first,dict(type="create",mode="arcade"))
            room=hub.members[first.id]
            hub.action(friend,dict(type="join",room=room.id))
            for player in (first,friend): hub.action(player,dict(type="ready",value=True))
            hub.action(first,dict(type="start"))
            async with asyncio.timeout(2):
                while room.race is None: await asyncio.sleep(.01)
            original=room.race.match
            hub.action(first,dict(type="reset"))
            room.previous=original
            self.assertTrue(room.roster()["rematch"])
            hub.action(first,dict(type="rematch"))
            self.assertIsNone(room.race)
            hub.action(friend,dict(type="rematch"))
            async with asyncio.timeout(2):
                while room.race is None: await asyncio.sleep(.01)
            self.assertNotEqual(room.race.match["id"],original["id"])
            self.assertEqual(room.race.match["slots"],original["slots"])
        finally:
            for writer in writers: writer.close()
            await asyncio.gather(*(writer.wait_closed() for writer in writers),return_exceptions=True)
            await hub.close()

    async def test_market_uses_active_car_prices_and_persistent_wallet(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("DRIVER","password123")
        with db.db:
            db.db.execute("UPDATE wallets SET money=10000 WHERE name='DRIVER'")
        def buy(item,car=0):
            with db.db:
                db.career.purchase("DRIVER",dict(item=item,car=car,revision=db.career.view("DRIVER")["revision"]))
        buy("mines")
        self.assertEqual(db.career.view("DRIVER")["money"],9850)
        with self.assertRaises(ValueError): buy("mines")
        buy("buy",1)
        buy("drive",1)
        self.assertEqual(db.career.view("DRIVER")["supplies"],[])
        with self.assertRaises(ValueError): buy("rocket",0)
        buy("rocket",1)
        self.assertEqual(db.career.view("DRIVER")["money"],7000)
        buy("drive",0)
        self.assertEqual(db.career.view("DRIVER")["supplies"],["mines"])

    async def test_fourth_place_forfeits_collected_cash(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("DRIVER","password123")
        slots=[dict(kind="human",name="DRIVER",loadout=db.career.active("DRIVER"))]
        slots += [dict(kind="bot",name=RIVALS[i]) for i in range(3)]
        cars=[[0,0,1,4,1], [0,0,1,1,1], [0,0,1,2,1], [0,0,1,3,1]]
        for tier,value in enumerate((50,60,80)):
            match=dict(id=f"fourth-{tier}",mode="career",tier=tier,slots=slots,
                       settings=dict(track=1,car=0,laps=1))
            before=db.career.view("DRIVER")["money"]
            receipt=db.finish(match,cars,[[1,500]]*4,[0]*4,[11,0,0,0])["DRIVER"]
            self.assertEqual(receipt["earned"],0)
            self.assertEqual(receipt["pickups"],0)
            self.assertEqual(receipt["money"],before)
            self.assertEqual(db.career.view("DRIVER")["money"],before)
            self.assertEqual(db.finish(match,cars,[[1,500]]*4,[0]*4,[11,0,0,0]),{})
            cars[0][3],cars[3][3]=3,4
            match["id"] += "-third"
            receipt=db.finish(match,cars,[[1,500]]*4,[0]*4,[11,0,0,0])["DRIVER"]
            self.assertEqual(receipt["pickups"],11*value)
            self.assertEqual(receipt["money"],before+receipt["earned"]+11*value+350)
            cars[0][3],cars[3][3]=4,3

    async def test_garage_events_pay_once_and_reset_the_streak(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        await db.login("DRIVER","password123")
        slots=[dict(kind="human",name="DRIVER")]
        slots += [dict(kind="bot",name=RIVALS[i]) for i in range(3)]

        def finish(race,place=1,damage=(2,20,20,20),lapped=False):
            order=[place]+[i for i in range(1,5) if i!=place]
            match=dict(id=race,mode="career",tier=0,slots=slots,settings=dict(track=1,car=0,laps=2))
            cars=[[0,0,2,p,int(d<100)] for p,d in zip(order,damage)]
            laps=[[2,500] if d<100 else [0,0] for d in damage]
            progress=[75000]*4
            if lapped:
                cars[0][2]=1
                cars[0][4]=0
                laps[0]=[0,0]
                progress[0]=3000
            return db.finish(match,cars,laps,damage,[1,0,0,0],progress)

        self.assertEqual(finish("first")["DRIVER"]["bonus"],350)
        self.assertEqual(finish("second")["DRIVER"]["bonus"],350)
        third=finish("third",damage=(2,100,100,100))["DRIVER"]
        self.assertEqual(third["bonus"],1550)
        self.assertEqual(finish("third"),{})
        notice=db.career.view("DRIVER")["notice"]
        self.assertEqual(notice,{"id":"third","events":[
            {"kind":"streak","amount":600},{"kind":"clean","amount":350},{"kind":"reaper","amount":600}]})
        with db.db:
            db.career.acknowledge_notice("DRIVER","second")
        self.assertEqual(db.career.view("DRIVER")["notice"],notice)
        with db.db:
            db.career.acknowledge_notice("DRIVER","third")
        self.assertIsNone(db.career.view("DRIVER")["notice"])
        lapped=finish("lapped",place=3,lapped=True)["DRIVER"]
        self.assertEqual((lapped["earned"], lapped["pickups"], lapped["bonus"]),(0,0,0))
        self.assertEqual(db.career.view("DRIVER")["notice"]["events"],[{"kind":"lapped","amount":0}])
        self.assertEqual(finish("next",damage=(3,20,20,20))["DRIVER"]["bonus"],0)

    async def test_garage_payout_damage_duels_and_reset(self):
        db=Accounts(":memory:")
        self.addCleanup(db.db.close)
        for name in ("ACE","PAL"):
            await db.login(name,"password123")
        career=db.career
        def shop(car,item,rev=None):
            with db.db:
                career.purchase("ACE",dict(car=car,item=item,revision=career.view("ACE")["revision"] if rev is None else rev))
        with self.assertRaises(ValueError): shop(1,"buy")
        self.assertEqual(career.view("ACE")["money"],100)
        self.assertFalse(career.view("ACE")["cars"][1]["owned"])
        ids=["ACE","PAL",RIVALS[0],RIVALS[1]]
        def race(ident,tier,damage,cash=None):
            slots=[dict(name=n,kind="human",loadout=career.active(n)) if i<2 else dict(name=n,kind="bot")
                   for i,n in enumerate(ids)]
            match=dict(id=ident,settings=dict(track=2,car=0,laps=1,bot_cars=[5,5,-1]),mode="career",tier=tier,slots=slots)
            return db.finish(match,[[0,0,1,i+1,int(d!=100)] for i,d in enumerate(damage)],
                             [[1,1500+i] if d<100 else [0,0] for i,d in enumerate(damage)],damage,cash)
        receipt=race("first",0,[24,0,0,0],[11,1,10,0])
        self.assertEqual(receipt["ACE"]["pickups"],550)
        self.assertEqual(receipt["PAL"]["pickups"],50)
        self.assertEqual(career.view("ACE")["money"],1400)
        self.assertEqual(race("first",0,[24,0,0,0],[11,1,10,0]),{})
        self.assertEqual(db.career.duel("PAL","ACE"),[0,1])
        self.assertEqual(db.career.duel("ACE",RIVALS[0]),[1,0])
        self.assertEqual(career.news()["stories"][0]["winner"],"ACE")
        shop(0,"repair")
        self.assertEqual(career.active("ACE")["damage"],14)
        self.assertEqual(career.view("ACE")["money"],1378)
        rev=career.view("ACE")["revision"]
        shop(0,"armour",rev)
        with self.assertRaises(ValueError): shop(0,"repair",rev)
        race("second",1,[14,0,0,0])
        shop(1,"buy"); shop(1,"drive")
        self.assertEqual(career.active("ACE")["armour"],0)
        race("third",0,[100,0,0,0])
        self.assertEqual(career.active("ACE"),dict(car=0,engine=0,tire=0,armour=1,damage=14))
        reset=race("last",0,[100,0,0,0],[10,0,0,0])
        self.assertTrue(reset["ACE"]["game_over"])
        self.assertEqual(career.view("ACE")["money"],100)
        self.assertEqual(career.active("ACE"),dict(car=0,engine=0,tire=0,armour=0,damage=0))
        self.assertEqual(race("last",0,[100,0,0,0]),{})
        self.assertEqual(db.profile("ACE")["races"],4)
        self.assertEqual(career.stats(0)["wreck"],("ACE",2))
        self.assertEqual(career.stats(0)["races"],4)

    async def test_players_first_leagues_start_independently(self):
        hub = Service(countdown=0, assets="a"*64)
        port = await hub.listen(port=0)
        writers = []
        try:
            for name in ("HOST1", "RACER2", "RACER3", "RACER4"):
                _, writer, _ = await hub.client(port, name, "a"*64, enter=False)
                writers.append(writer)
            host, guest, other, fourth = hub.online.values()
            hub.action(host, dict(type="create", mode="career"))
            meet = hub.visitors[host.id]
            for p in (guest, other, fourth):
                hub.action(p, dict(type="join", room=meet.id))
            meet.recruit(1, target=meet.heats[0])
            with self.assertRaises(ValueError):
                hub.action(guest, dict(type="players_first", value=True))
            hub.action(host, dict(type="players_first", value=True))
            self.assertFalse(any(heat.signups for heat in meet.heats))
            self.assertFalse(meet.recruit(1))
            with self.assertRaises(ValueError):
                hub.action(host, dict(type="start_round", tier=0))
            for p,tier in ((host,0),(guest,0),(other,1),(fourth,1)):
                hub.action(p, dict(type="heat",tier=tier))
            hub.action(host, dict(type="ready",value=True))
            hub.action(host, dict(type="ready",value=False))
            hub.action(other, dict(type="ready",value=True))
            self.assertEqual([h.state for h in meet.heats],["boarding","boarding","waiting"])
            hub.action(fourth, dict(type="ready",value=True))
            async with asyncio.timeout(2):
                while not meet.heats[1].race: await asyncio.sleep(.01)
            self.assertEqual(len(meet.heats[1].signups),2)
            self.assertIsNone(meet.heats[0].race)
            hub.action(guest, dict(type="ready",value=True))
            self.assertFalse(host.ready)
            hub.action(host, dict(type="board"))
            async with asyncio.timeout(2):
                while not meet.heats[0].race: await asyncio.sleep(.01)
            self.assertEqual(len(meet.heats[0].signups),3)
            self.assertIsNone(meet.heats[2].race)
        finally:
            for writer in writers: writer.close()
            await asyncio.gather(*(writer.wait_closed() for writer in writers),return_exceptions=True)
            await hub.close()

    async def test_signup_deadline_and_single_driver_departure(self):
        hub=Service(countdown=20,assets="a"*64)
        port=await hub.listen(port=0)
        writers=[]
        try:
            for name in ("FIRST","FRIEND"):
                _,writer,_=await hub.client(port,name,"a"*64,enter=False)
                writers.append(writer)
            first,friend=hub.online.values()
            hub.action(first,dict(type="create",mode="career"))
            meet=hub.visitors[first.id]
            lane=meet.heats[0]
            hub.action(friend,dict(type="join",room=meet.id))
            meet.recruit(1,target=lane)
            meet.recruit(1,target=meet.heats[1])
            with self.assertRaises(ValueError):
                hub.action(friend,dict(type="clear_bots",tier=0))
            self.assertEqual(meet.packet()["host"],first.id)
            hub.action(first,dict(type="clear_bots",tier=0))
            self.assertEqual(lane.signups,[])
            self.assertTrue(meet.heats[1].signups)
            meet.recruit(1,target=lane)
            hub.action(first,dict(type="heat",tier=0))
            self.assertEqual(lane.state,"boarding")
            hub.action(first,dict(type="clear_bots",tier=0))
            self.assertEqual(list(lane.players),[first.id])
            self.assertTrue(meet.packet()["heats"][0]["open"])
            with self.assertRaises(ValueError): hub.action(friend,dict(type="start_round",tier=0))
            self.assertIsNone(lane.race)
            hub.action(first,dict(type="start_round"))
            async with asyncio.timeout(4):
                while not lane.race: await asyncio.sleep(.02)
            self.assertEqual(sum(s["kind"]=="bot" for s in lane.race.match["slots"]),3)
            with self.assertRaises(ValueError):
                hub.action(first,dict(type="clear_bots",tier=0))
            hub.action(first,dict(type="reset"))
            hub.action(first,dict(type="board"))
            hub.action(friend,dict(type="leave"))
            hub.action(first,dict(type="start_round",tier=1))
            async with asyncio.timeout(.7):
                while not meet.heats[1].race: await asyncio.sleep(.01)
            self.assertEqual(meet.heats[1].race.match["settings"]["laps"],5)
        finally:
            for w in writers: w.close()
            await asyncio.gather(*(w.wait_closed() for w in writers),return_exceptions=True)
            await hub.close()

    def test_cash_reports_agree_at_finish(self):
        def finish(second):
            race=Race(dict(id="R",mode="career",settings=dict(laps=1)),["A","B"],None)
            race.tick=351
            for who in race.players:
                race.report(who,dict(type="loaded",id="R"))
            cars=[[0,0,1,i+1,0] for i in range(4)]
            base=dict(id="R",hash=99,cars=cars,laps=[[0,0] for _ in cars])
            for t in range(70,351,70):
                for who in race.players:
                    race.report(who,dict(base,type="checkpoint",tick=t))
            msg=dict(base,type="done",tick=351,damage=[0]*4,progress=[0]*4)
            race.report("A",dict(msg,cash_units=[11,1,0,0]))
            race.report("B",dict(msg,cash_units=second))
            return race
        self.assertEqual(finish([11,1,0,0]).cash_units,[11,1,0,0])
        self.assertTrue(finish([0,1,0,0]).error)
        for bad in ([11,True,0,0],[-1,0,0,0],[0]*3,[2**30]*4):
            with self.assertRaises(ValueError): finish(bad)

    async def test_three_parallel_heats_and_two_boards(self):
        hub=Service(countdown=0,assets="a"*64)
        port=await hub.listen(port=0)
        writers=[]
        try:
            peers=[]
            for i in range(5):
                r,w,hello=await hub.client(port,f"TEST{i}","a"*64,enter=False)
                writers.append(w)
                peers.append(hub.online[f"TEST{i}"])
            def act(p,kind,**more): hub.action(p,dict(type=kind,**more))
            act(peers[0],"create",mode="career",title="A")
            a=hub.visitors[peers[0].id]
            act(peers[4],"create",mode="career",title="B")
            self.assertEqual(len(hub.meets),2)
            for p in peers[1:4]: act(p,"join",room=a.id)
            a.random=random.Random(14)
            for _ in range(20): a.recruit(1)
            before=[h.signups[:] for h in a.heats]
            ranks=[i for row in before for i in row]
            self.assertEqual(len(ranks),9)
            self.assertEqual(len(set(ranks)),9)
            for tier,h in enumerate(a.heats):
                self.assertIn(h.settings["track"],TRACK_POOLS[tier])
                self.assertTrue(all((0,1,3)[tier]<=RIVAL_MODELS[i]<=(2,3,5)[tier] for i in h.signups))
            for tier,h in enumerate(a.heats):
                self.assertEqual(h.settings["laps"],4+tier)
            with self.assertRaises(ValueError): act(peers[0],"heat",tier=0,track=0)
            for p,t in zip(peers,(0,1,2,0)):
                act(p,"heat",tier=t,track=a.heats[t].settings["track"])
            for command in ("settings","ready","start"):
                with self.assertRaises(ValueError): act(peers[0],command)
            act(peers[0],"start_round")
            await asyncio.sleep(.05)
            self.assertEqual(hub.presence(),dict(online=5,racing=4,registered=5))
            for tier,h in enumerate(a.heats):
                match=h.race.match
                humans=2 if tier==0 else 1
                self.assertEqual([s["rival"] for s in match["slots"][humans:]],before[tier][:4-humans])
                self.assertTrue(all(s["loadout"]["car"]==0 for s in match["slots"][:humans]))
            # Career never advertises or accepts a rematch, even for an old client.
            lane=a.heats[0]
            original=lane.race.match
            act(peers[0],"reset")
            lane.previous=original
            self.assertFalse(lane.roster()["rematch"])
            with self.assertRaises(ValueError): act(peers[0],"rematch")
            with self.assertRaises(ValueError): act(peers[3],"rematch")
            self.assertIsNone(lane.race)
            self.assertFalse(any(p.ready for p in lane.players.values()))
            self.assertTrue(all(h.race is None for h in hub.visitors[peers[4].id].heats))
            self.assertEqual(hub.db.career.stats(5)["races"],0)
            with self.assertRaises(ValueError): act(peers[0],"shop",item="repair",car=0,revision=0)
        finally:
            for w in writers: w.close()
            await asyncio.gather(*(w.wait_closed() for w in writers),return_exceptions=True)
            await hub.close()
