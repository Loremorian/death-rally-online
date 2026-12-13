"""Account verifiers and durable, transactionally committed race results."""
import asyncio
import hashlib
import hmac
import secrets
import sqlite3
from .settings import CARS, TRACKS, RIVALS, nickname
from .career import Career, PRIZES, PICKUP_VALUE


class Accounts:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS players(name TEXT PRIMARY KEY, salt BLOB NOT NULL,
                verifier BLOB NOT NULL, wins INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS finishes(id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS abandoned_races(id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS portraits(name TEXT PRIMARY KEY, avatar INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS classic_rivals(name TEXT PRIMARY KEY,
                wins INTEGER NOT NULL DEFAULT 0, former_player_alias TEXT);
            CREATE TABLE IF NOT EXISTS records(track INTEGER, car INTEGER, name TEXT, ticks INTEGER NOT NULL,
                PRIMARY KEY(track,car,name));
            CREATE INDEX IF NOT EXISTS win_order ON players(wins DESC,name);
            CREATE INDEX IF NOT EXISTS lap_order ON records(track,car,ticks,name);
            CREATE INDEX IF NOT EXISTS driver_records ON records(name,track,car);
            CREATE TABLE IF NOT EXISTS driver_stats(name TEXT PRIMARY KEY, races INTEGER NOT NULL,
                finished INTEGER NOT NULL, podiums INTEGER NOT NULL, laps INTEGER NOT NULL,
                multiplayer INTEGER NOT NULL);
        """)
        # Reserve the classic names and preserve any pre-update human account
        # under an available nickname before a bot can earn its first result.
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO classic_rivals(name) VALUES(?)", ((n,) for n in RIVALS))
            conflicts = self.db.execute("SELECT name FROM players INNER JOIN classic_rivals USING(name)").fetchall()
            for (name,) in conflicts:
                number = 1
                while True:
                    suffix = f"-P{number}"
                    alias = name[:11-len(suffix)].rstrip() + suffix
                    if not self.db.execute("SELECT 1 FROM players WHERE name=?", (alias,)).fetchone():
                        break
                    number += 1
                for table in ("players","driver_stats","records","portraits"):
                    self.db.execute(f"UPDATE {table} SET name=? WHERE name=?", (alias,name))
                existing = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table in ("wallets","garage","career_history","lap_news","supplies","career_streaks","garage_notices"):
                    if table in existing:
                        self.db.execute(f"UPDATE {table} SET name=? WHERE name=?", (alias,name))
                if "editions" in existing:
                    for column in ("winner","runner"):
                        self.db.execute(f"UPDATE editions SET {column}=? WHERE {column}=?", (alias,name))
                if "duels" in existing:
                    rows = self.db.execute("SELECT a,b,ahead,behind FROM duels WHERE a=? OR b=?", (name,name)).fetchall()
                    self.db.execute("DELETE FROM duels WHERE a=? OR b=?", (name,name))
                    for a,b,ahead,behind in rows:
                        a = alias if a == name else a
                        b = alias if b == name else b
                        if a > b:
                            a,b,ahead,behind = b,a,behind,ahead
                        self.db.execute("""INSERT INTO duels VALUES(?,?,?,?) ON CONFLICT(a,b)
                            DO UPDATE SET ahead=ahead+excluded.ahead,behind=behind+excluded.behind""",
                            (a,b,ahead,behind))
                self.db.execute("UPDATE classic_rivals SET former_player_alias=? WHERE name=?", (alias,name))
        self.busy = 0
        self.career = Career(self.db)

    def check_player_name(self, name):
        if name in RIVALS:
            alias, = self.db.execute("SELECT former_player_alias FROM classic_rivals WHERE name=?", (name,)).fetchone()
            if alias:
                raise ValueError(f"Имя закреплено за соперником. Прежний аккаунт теперь называется {alias}.")
            raise ValueError("Это имя классического соперника. Выберите другой ник.")

    async def login(self, name, password):
        name = nickname(name)
        self.check_player_name(name)
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            raise ValueError("Пароль должен содержать от 8 до 128 символов.")
        if self.busy >= 4:
            raise ValueError("Сервер занят входом игроков. Попробуйте ещё раз.")
        row = self.db.execute("SELECT salt,verifier FROM players WHERE name=?", (name,)).fetchone()
        salt = row[0] if row else secrets.token_bytes(16)
        self.busy += 1
        try:
            verifier = await asyncio.to_thread(hashlib.scrypt, password.encode(), salt=salt,
                                               n=32768, r=8, p=3, maxmem=64*1024*1024, dklen=32)
        finally:
            self.busy -= 1
        if row:
            if not hmac.compare_digest(verifier, row[1]):
                raise ValueError("Ник или пароль не подошёл.")
            with self.db:
                self.career.ensure(name)
            return False
        try:
            with self.db:
                self.db.execute("INSERT INTO players(name,salt,verifier) VALUES(?,?,?)", (name,salt,verifier))
                self.career.ensure(name)
        except sqlite3.IntegrityError:
            raise ValueError("Ник уже зарегистрирован. Войдите ещё раз.") from None
        return True

    def avatar(self, name):
        row = self.db.execute("SELECT avatar FROM portraits WHERE name=?", (name,)).fetchone()
        return row[0] if row else 0

    def save_avatar(self, name, avatar):
        if type(avatar) is not int or not 0 <= avatar < 7:
            raise ValueError("Неизвестный портрет.")
        with self.db:
            self.db.execute("INSERT INTO portraits VALUES(?,?) ON CONFLICT(name) DO UPDATE SET avatar=excluded.avatar",
                            (name, avatar))

    def abandon(self, match, damage):
        """All humans left after the lights. Charge damage once without a ranked finish."""
        with self.db:
            if self.db.execute("SELECT 1 FROM finishes WHERE id=?", (match["id"],)).fetchone():
                return
            if not self.db.execute("INSERT OR IGNORE INTO abandoned_races VALUES(?)", (match["id"],)).rowcount:
                return
            self.db.execute("DELETE FROM race_supplies WHERE match_id=?", (match["id"],))
            for i, slot in enumerate(match["slots"]):
                if slot["kind"] == "human":
                    self.career.settle(slot["name"], slot["loadout"]["car"], damage[i], 0)

    def finish(self, match, cars, laps, damage=None, cash_units=None, progress=None, *, forfeited=()):
        cfg = match["settings"]
        if cfg.get("unlimited_mines") or cfg.get("unlimited_turbo"):
            return {}
        humans = sum(slot["kind"] == "human" for slot in match["slots"])
        bot_index = 0
        receipts = {}
        previous_bests = {}
        with self.db:
            if self.db.execute("SELECT 1 FROM abandoned_races WHERE id=?", (match["id"],)).fetchone():
                return receipts
            if not self.db.execute("INSERT OR IGNORE INTO finishes VALUES(?)", (match["id"],)).rowcount:
                return receipts
            self.db.execute("DELETE FROM race_supplies WHERE match_id=?", (match["id"],))
            self.career.society(match,cars,forfeited)
            for index, (slot, car, (count, best)) in enumerate(zip(match["slots"], cars, laps)):
                model = slot.get("loadout",cfg)["car"]
                bot = slot["kind"] == "bot"
                if not bot and slot["name"] in forfeited:
                    if match.get("mode") == "career":
                        self.career.settle(slot["name"], model, damage[index], 0)
                    continue
                if bot:
                    individual = cfg.get("bot_cars", [-1]*3)[bot_index]
                    common = cfg.get("bot_car", -1)
                    model = individual if individual >= 0 else common if common >= 0 else model
                    bot_index += 1
                finished = bool(car[4] and count == cfg["laps"])
                if match.get("mode")=="career" and not bot:
                    place = car[3]
                    survived = damage[index] < 100
                    lapped = progress is not None and max(progress) - progress[index] > 65536 and survived and not finished
                    payout = PRIZES[match["tier"]][place-1] if finished and survived and not lapped else 0
                    pickups = cash_units[index]*PICKUP_VALUE[match["tier"]] if cash_units and place != 4 and not lapped else 0
                    receipts[slot["name"]] = self.career.settle(
                        slot["name"],model,damage[index],payout,pickups,race=match["id"],
                        won=finished and survived and place == 1,
                        clean=place != 4 and damage[index] < 3 and not lapped and cfg.get("weapons",True),
                        alone=survived and sum(d == 100 for d in damage) == 3,
                        lapped=lapped)
                self.db.execute("""INSERT INTO driver_stats(name,races,finished,podiums,laps,multiplayer)
                    VALUES(?,1,?,?,?,?) ON CONFLICT(name) DO UPDATE SET races=races+1,
                    finished=finished+excluded.finished, podiums=podiums+excluded.podiums,
                    laps=laps+excluded.laps, multiplayer=multiplayer+excluded.multiplayer""",
                    (slot["name"], finished, finished and car[3] <= 3, count, humans > 1))
                if finished and car[3] == 1:
                    table = "classic_rivals" if bot else "players"
                    self.db.execute(f"UPDATE {table} SET wins=wins+1 WHERE name=?", (slot["name"],))
                if not count:
                    continue
                if model not in previous_bests:
                    previous_bests[model] = self.db.execute("SELECT name,ticks FROM records WHERE track=? AND car=? ORDER BY ticks,name LIMIT 1",
                                                            (cfg["track"],model)).fetchone()
                self.db.execute("""INSERT INTO records VALUES(?,?,?,?) ON CONFLICT(track,car,name)
                    DO UPDATE SET ticks=min(ticks,excluded.ticks)""", (cfg["track"],model,slot["name"],best))
            for model,old in previous_bests.items():
                if not old: continue
                name,ticks = self.db.execute("SELECT name,ticks FROM records WHERE track=? AND car=? ORDER BY ticks,name LIMIT 1",
                                             (cfg["track"],model)).fetchone()
                if ticks < old[1]:
                    self.db.execute("INSERT INTO lap_news VALUES(?,?,?,?,?)",(match["id"],model,name,ticks,old[0]))
        return receipts

    def profile(self, name):
        bot = name in RIVALS
        table = "classic_rivals" if bot else "players"
        row = self.db.execute(f"""SELECT p.wins, coalesce(s.races,0), coalesce(s.finished,0),
                coalesce(s.podiums,0), coalesce(s.laps,0), coalesce(s.multiplayer,0)
            FROM {table} p LEFT JOIN driver_stats s ON p.name=s.name WHERE p.name=?""", (name,)).fetchone()
        if row is None:
            return dict(type="profile", name=name, found=False)
        tracks, models = self.db.execute("""SELECT count(DISTINCT track), count(DISTINCT car)
            FROM records WHERE name=?""", (name,)).fetchone()
        return dict(type="profile", name=name, found=True, tracks=tracks, models=models,
                    **({"kind":"bot"} if bot else {"avatar":self.avatar(name)}),
                    **dict(zip(("wins","races","finished","podiums","laps","multiplayer"), row)))

    def leaders(self, track, car):
        if type(track) is not int or type(car) is not int or not 1 <= track <= len(TRACKS) or not 0 <= car < len(CARS):
            raise ValueError("Неизвестная трасса или машина.")
        return dict(type="leaders", track=track, car=car, classic_rivals=True,
                    wins=self.db.execute("""SELECT name,wins FROM players WHERE wins>0 UNION ALL
                        SELECT name,wins FROM classic_rivals WHERE wins>0 ORDER BY wins DESC,name LIMIT 100""").fetchall(),
                    laps=self.db.execute("SELECT name,ticks FROM records WHERE track=? AND car=? ORDER BY ticks,name LIMIT 15",
                                         (track,car)).fetchall())
