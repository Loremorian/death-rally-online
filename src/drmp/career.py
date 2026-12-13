"""Persistent garages. All mutations run inside the caller's SQLite transaction."""
import json

from .settings import UPGRADES

# Dree cars.c, selectRaceScreen.c, circuit.c and prevRaceScreen.c.
PRICES = (500,2500,6500,11500,25000,45000)
PARTS = (
    ((1000,), (500,1000), (200,)),
    ((1250,2500), (1000,2000), (200,600)),
    ((2500,3750), (2500,3000,4000), (1000,1200)),
    ((2500,3750,5000), (2500,3000,4000), (2025,3925,5950)),
    ((5000,7500,10000), (4000,5500,6000,7500), (3200,4550,6950)),
    ((7550,11750,15800,22450), (6000,8500,9750,12500), (5525,7250,12525,15505)))
REPAIR = (45,125,375,575,825,1625)
# Post-race garage events in Dree's ui/util/popup.c.
STREAK_BONUS = (600,1000,2000,3000,4000,5000)
CLEAN_BONUS = (350,750,1500,3000,4500,6000)
PICKUP_VALUE = (50,60,80)  # Original values for a starting driver in each league.
PRIZES = ((750,375,187,0),(3000,1500,375,0),(12000,6000,1500,0))
SUPPLIES = ("mines","spikes","rocket","sabotage")
# setUndergroundMarketPrices, in car model order.
MARKET = ((150,200,275,250),(200,225,350,325),(450,500,675,550),
          (500,550,625,570),(1250,1750,2250,2125),(2525,2750,3275,2625))
TRACK_POOLS = ((1,8,6,4,5),(6,4,5,3,9,2),(3,9,2,7))


def repair_price(car, damage):
    return (REPAIR[car] if damage >= 10 else damage*(REPAIR[car]//10))//2


class Career:
    def __init__(self, db):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS wallets(name TEXT PRIMARY KEY,money INTEGER NOT NULL DEFAULT 100,
                active INTEGER NOT NULL DEFAULT 0,revision INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS career_streaks(name TEXT PRIMARY KEY, wins INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS garage_notices(name TEXT PRIMARY KEY, race TEXT NOT NULL, events TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS supplies(name TEXT, car INTEGER, item TEXT, PRIMARY KEY(name,car,item));
            CREATE TABLE IF NOT EXISTS race_supplies(match_id TEXT, name TEXT, car INTEGER, item TEXT,
                PRIMARY KEY(match_id,name,car,item));
            CREATE TABLE IF NOT EXISTS garage(name TEXT,car INTEGER,engine INTEGER NOT NULL DEFAULT 0,
                tire INTEGER NOT NULL DEFAULT 0,armour INTEGER NOT NULL DEFAULT 0,damage INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(name,car));
            CREATE TABLE IF NOT EXISTS duels(a TEXT,b TEXT,ahead INTEGER NOT NULL,behind INTEGER NOT NULL,
                PRIMARY KEY(a,b));
            CREATE TABLE IF NOT EXISTS editions(id INTEGER PRIMARY KEY,match TEXT UNIQUE,track INTEGER NOT NULL,
                winner TEXT NOT NULL,runner TEXT NOT NULL,mode TEXT NOT NULL,printed TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS server_counts(id INTEGER PRIMARY KEY,peak INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS lap_news(match TEXT,car INTEGER,name TEXT,ticks INTEGER,previous TEXT,
                PRIMARY KEY(match,car));
            CREATE TABLE IF NOT EXISTS career_history(name TEXT PRIMARY KEY, races INTEGER NOT NULL DEFAULT 0,
                wrecks INTEGER NOT NULL DEFAULT 0);
        """)
        # A server restart abandons every in-memory race. A completed race
        # removes its reservation in the same transaction as its payouts.
        with db:
            db.execute("INSERT OR IGNORE INTO supplies SELECT name,car,item FROM race_supplies")
            db.execute("DELETE FROM race_supplies")

    def return_supplies(self, match_id):
        with self.db:
            self.db.execute("""INSERT OR IGNORE INTO supplies
                SELECT name,car,item FROM race_supplies WHERE match_id=?""",(match_id,))
            self.db.execute("DELETE FROM race_supplies WHERE match_id=?",(match_id,))

    def ensure(self, name):
        if self.db.execute("INSERT OR IGNORE INTO wallets(name) VALUES(?)",(name,)).rowcount:
            self.db.execute("INSERT INTO garage(name,car) VALUES(?,0)",(name,))

    def active(self,name):
        row = self.db.execute("""SELECT g.car,g.engine,g.tire,g.armour,g.damage FROM garage g
            JOIN wallets w ON w.name=g.name AND w.active=g.car WHERE g.name=?""",(name,)).fetchone()
        return dict(zip(("car",*UPGRADES,"damage"),row))

    def view(self,name):
        money, active, revision = self.db.execute("SELECT money,active,revision FROM wallets WHERE name=?",(name,)).fetchone()
        owned = {}
        for car,*details in self.db.execute("SELECT car,engine,tire,armour,damage FROM garage WHERE name=?",(name,)):
            owned[car] = details
        offers = []
        for car,price in enumerate(PRICES):
            details = owned.get(car,[0]*4)
            next_prices = [costs[level] if level<len(costs) else 0 for costs,level in zip(PARTS[car],details)]
            offers.append(dict(owned=car in owned,price=price,levels=details[:3],damage=details[3],
                               parts=next_prices,repair=repair_price(car,details[3])))
        pending = self.db.execute("SELECT race,events FROM garage_notices WHERE name=?", (name,)).fetchone()
        notice = dict(id=pending[0], events=json.loads(pending[1])) if pending else None
        return dict(type="garage",money=money,active=active,revision=revision,cars=offers,
                    market=dict(zip(SUPPLIES,MARKET[active])),supplies=self.equipped(name,active),notice=notice)

    def equipped(self,name,car):
        return [r[0] for r in self.db.execute("SELECT item FROM supplies WHERE name=? AND car=? ORDER BY item",(name,car))]

    def purchase(self,name,msg):
        car,kind,rev = msg.get("car"),msg.get("item"),msg.get("revision")
        state = self.view(name)
        if type(car) is not int or not 0 <= car < 6 or type(rev) is not int or rev != state["revision"]:
            raise ValueError("Обновите гараж.")
        offer = state["cars"][car]
        if kind in SUPPLIES and car==state["active"] and kind not in state["supplies"]:
            cost=state["market"][kind]
            self.db.execute("INSERT INTO supplies VALUES(?,?,?)",(name,car,kind))
        elif kind == "buy" and not offer["owned"]:
            cost = offer["price"]
            self.db.execute("INSERT INTO garage(name,car) VALUES(?,?)",(name,car))
        elif kind == "drive" and offer["owned"]:
            cost = 0
            self.db.execute("UPDATE wallets SET active=? WHERE name=?",(car,name))
        elif kind in UPGRADES and offer["owned"] and (cost := offer["parts"][UPGRADES.index(kind)]):
            self.db.execute(f"UPDATE garage SET {kind}={kind}+1 WHERE name=? AND car=?",(name,car))
        elif kind == "repair" and offer["owned"] and offer["damage"]:
            cost = offer["repair"]
            self.db.execute("UPDATE garage SET damage=max(0,damage-10) WHERE name=? AND car=?",(name,car))
        else:
            raise ValueError("Покупка недоступна.")
        if cost > state["money"]:
            raise ValueError("Недостаточно денег.")
        self.db.execute("UPDATE wallets SET money=money-?, revision=revision+1 WHERE name=?",(cost,name))

    def acknowledge_notice(self, name, race):
        if not isinstance(race, str) or len(race) > 64:
            raise ValueError("Некорректное уведомление.")
        self.db.execute("DELETE FROM garage_notices WHERE name=? AND race=?", (name,race))

    def garage_events(self, name, car, *, won, clean, alone, lapped):
        row = self.db.execute("SELECT wins FROM career_streaks WHERE name=?", (name,)).fetchone()
        streak = (row[0] if row else 0) + 1 if won else 0
        events = []
        if lapped:
            events.append(dict(kind="lapped", amount=0))
        if streak == 3:
            events.append(dict(kind="streak", amount=STREAK_BONUS[car]))
            streak = 0
        if clean:
            events.append(dict(kind="clean", amount=CLEAN_BONUS[car]))
        if alone:
            events.append(dict(kind="reaper", amount=STREAK_BONUS[car]))
        self.db.execute("""INSERT INTO career_streaks VALUES(?,?) ON CONFLICT(name)
            DO UPDATE SET wins=excluded.wins""", (name,streak))
        return events

    def settle(self,name,car,damage,payout,pickups=0,*,race=None,won=False,clean=False,alone=False,lapped=False):
        self.db.execute("""INSERT INTO career_history VALUES(?,1,?) ON CONFLICT(name) DO UPDATE SET
            races=races+1,wrecks=wrecks+excluded.wrecks""",(name,damage==100))
        reset = False
        if damage == 100:
            self.db.execute("DELETE FROM garage WHERE name=? AND car=?",(name,car))
            other = self.db.execute("SELECT min(car) FROM garage WHERE name=?",(name,)).fetchone()[0]
            if other is None:
                reset = True
                other = 0
                self.db.execute("INSERT INTO garage(name,car) VALUES(?,0)",(name,))
                self.db.execute("UPDATE wallets SET money=100 WHERE name=?",(name,))
            self.db.execute("UPDATE wallets SET active=? WHERE name=?",(other,name))
        else:
            self.db.execute("UPDATE garage SET damage=? WHERE name=? AND car=?",(damage,name,car))
        events = self.garage_events(name,car,won=won,clean=clean,alone=alone,lapped=lapped)
        bonus = sum(event["amount"] for event in events)
        if events and race is not None:
            self.db.execute("""INSERT INTO garage_notices VALUES(?,?,?) ON CONFLICT(name)
                DO UPDATE SET race=excluded.race,events=excluded.events""", (name,race,json.dumps(events)))
        self.db.execute("UPDATE wallets SET money=money+?,revision=revision+1 WHERE name=?",
                        (payout+(0 if reset else pickups)+bonus,name))
        money, = self.db.execute("SELECT money FROM wallets WHERE name=?",(name,)).fetchone()
        return dict(earned=payout,pickups=0 if reset else pickups,damage=damage,game_over=reset,money=money,bonus=bonus)

    def society(self,match,cars,forfeited=()):
        ordered = sorted(((car,slot) for car,slot in zip(cars,match["slots"]) if slot["name"] not in forfeited),
                         key=lambda pair:pair[0][3])
        names = [slot["name"] for _,slot in ordered]
        for i,name in enumerate(names):
            for other in names[i+1:]:
                a,b = sorted((name,other))
                self.db.execute("""INSERT INTO duels VALUES(?,?,?,?) ON CONFLICT(a,b) DO UPDATE SET
                    ahead=ahead+excluded.ahead,behind=behind+excluded.behind""",(a,b,a==name,b==name))
        if len(names)>1 and ordered[0][0][3] == 1 and ordered[0][0][4]:
            self.db.execute("INSERT INTO editions(match,track,winner,runner,mode) VALUES(?,?,?,?,?)",
                            (match["id"],match["settings"]["track"],names[0],names[1],match.get("mode","arcade")))

    def duel(self,me,other):
        a,b = sorted((me,other))
        row = self.db.execute("SELECT ahead,behind FROM duels WHERE a=? AND b=?",(a,b)).fetchone() or (0,0)
        return list(row if a==me else reversed(row))

    def news(self):
        rows = self.db.execute("SELECT id,track,winner,runner,mode,printed,match FROM editions ORDER BY id DESC LIMIT 12")
        stories=[]
        for *values,ident in rows:
            story=dict(zip(("id","track","winner","runner","mode","date"),values))
            record=self.db.execute("SELECT name,car,ticks,previous FROM lap_news WHERE match=? ORDER BY car LIMIT 1",(ident,)).fetchone()
            if record: story["record"]=record
            stories.append(story)
        return dict(type="news",stories=stories)

    def peak(self,online):
        self.db.execute("INSERT INTO server_counts VALUES(1,?) ON CONFLICT(id) DO UPDATE SET peak=max(peak,excluded.peak)",(online,))

    def stats(self,online):
        return self.read_stats(self.db,online)

    @staticmethod
    def read_stats(con,online):
        rich=con.execute("SELECT w.name,w.money FROM wallets w JOIN career_history USING(name) ORDER BY money DESC,name LIMIT 1").fetchone()
        poor=con.execute("SELECT w.name,w.money FROM wallets w JOIN career_history USING(name) ORDER BY money,name LIMIT 1").fetchone()
        wreck=con.execute("SELECT name,wrecks FROM career_history WHERE wrecks>0 ORDER BY wrecks DESC,name LIMIT 1").fetchone()
        best=None
        for name,car,e,t,a in con.execute("SELECT name,car,engine,tire,armour FROM garage ORDER BY name,car"):
            worth=PRICES[car]+sum(sum(costs[:level]) for costs,level in zip(PARTS[car],(e,t,a)))
            if best is None or worth>best[2]: best=[name,car,worth]
        return dict(type="server_stats",online=online,peak=con.execute("SELECT coalesce(max(peak),0) FROM server_counts").fetchone()[0],
                    races=con.execute("SELECT count(*) FROM finishes").fetchone()[0],rich=rich,poor=poor,wreck=wreck,best=best)
