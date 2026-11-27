"""One career signup board with three independently scheduled heats."""
import asyncio
import secrets
from .career import TRACK_POOLS, PRIZES
from .room import Room
from .settings import RIVALS, RIVAL_MODELS, PAINTS


class Meet:
    mode = "career"
    def __init__(self,hub,rid,title,reference):
        self.hub,self.id,self.title,self.reference=hub,rid,title,reference
        self.players={}
        self.random=secrets.SystemRandom()
        self.heats=[]
        self.departures={}
        chosen=set()
        for tier,pool in enumerate(TRACK_POOLS):
            track=self.random.choice([t for t in pool if t not in chosen])
            chosen.add(track)
            heat=Room(hub,f"{rid}-{tier}",title,mode="career",**hub.defaults)
            heat.tier,heat.meet=tier,self
            heat.settings["track"]=track
            heat.settings["laps"]=4+tier
            heat.signups=[]
            self.heats.append(heat)
        self.timer=None

    def recruit(self, divisor=150, *, target=None):
        # DOS ___3079ch / Dree addParticipantToRace: roll, choose a heat,
        # then sample a class-eligible, globally unused career rival.
        if self.random.randrange(divisor): return False
        available=[h for h in self.heats if h.state=="waiting" and not h.votes and len(h.signups)<3]
        if target is not None: available=[target]
        if not available: return False
        heat=self.random.choice(available)
        low=(0,1 if self.reference<3 else 2,3)[heat.tier]
        used={i for lane in self.heats for i in lane.signups}
        pool=[i for i,model in enumerate(RIVAL_MODELS) if low<=model<=low+2 and i not in used]
        if not pool: return False
        heat.signups.append(self.random.choice(pool))
        return heat

    def grid(self, heat):
        seats=4-len(heat.players)
        while len(heat.signups)<seats:
            if not self.recruit(1,target=heat):
                raise RuntimeError("Нет свободного классического соперника.")
        return list(heat.signups[:seats])

    def next_board(self,heat):
        used={h.settings["track"] for h in self.heats}
        pool=[t for t in TRACK_POOLS[heat.tier] if t not in used]
        if pool: heat.settings["track"]=self.random.choice(pool)
        heat.signups=[]

    def accepts(self,heat):
        return (heat.state=="waiting" and not heat.votes) or (heat.state=="boarding" and len(heat.players)<4)

    def clear_bots(self,player,tier):
        if player.id!=next(iter(self.players),None):
            raise ValueError("Только админ комнаты может сбросить заезд.")
        if type(tier) is not int or not 0<=tier<len(self.heats):
            raise ValueError("Неизвестная лига.")
        heat=self.heats[tier]
        if not self.accepts(heat):
            raise ValueError("Заезд уже стартует.")
        heat.signups.clear()
        heat.broadcast(heat.roster())

    def cancel_departure(self,heat):
        timer=self.departures.pop(heat,None)
        if timer: timer.cancel()

    def launch(self,heat):
        self.cancel_departure(heat)
        if heat.state=="boarding" and heat.players:
            heat.state="waiting"
            heat.begin(delay=0)
            self.notify()

    def check_departures(self):
        pending_players=any(pid not in self.hub.members for pid in self.players)
        for heat in list(self.departures):
            if not pending_players or len(heat.players)==4:
                self.launch(heat)

    def packet(self):
        return dict(type="meet",host=next(iter(self.players),None),id=self.id,title=self.title,heats=[
            dict(tier=h.tier,track=h.settings["track"],state=h.state,open=self.accepts(h),laps=h.settings["laps"],
                 purse=PRIZES[h.tier][0],
                 humans=[p.name for p in h.players.values()] if h.state!="waiting" else [],
                 bots=[RIVALS[i] for i in h.signups],models=[RIVAL_MODELS[i] for i in h.signups])
            for h in self.heats])

    def notify(self):
        packet=self.packet()
        for p in self.players.values():
            if p.id not in self.hub.members: Room.send(p.writer,packet)
        self.hub.directory_changed()

    def tick(self):
        self.timer=None
        if not self.players: return
        # Seven menu rolls per 100 ms at the DOS 70 Hz time base.
        for _ in range(7):
            if heat := self.recruit():
                heat.broadcast(heat.roster())
                break
        self.timer=asyncio.get_running_loop().call_later(.1,self.tick)

    def enter(self,p):
        if len(self.players)>=12 or not any(self.accepts(h) for h in self.heats):
            raise ValueError("Комната недоступна.")
        self.players[p.id]=p
        self.hub.visitors[p.id]=self
        self.notify()
        if self.timer is None: self.tick()

    def signup(self,p,tier,track=None,paint=None):
        if type(tier) is not int or not 0<=tier<3: raise ValueError("Неизвестная лига.")
        heat=self.heats[tier]
        if not self.accepts(heat): raise ValueError("Комната недоступна.")
        if track is not None and (type(track) is not int or track!=heat.settings["track"]):
            raise ValueError("Список заездов обновился. Выберите заезд ещё раз.")
        if paint is not None and (type(paint) is not int or not 0<=paint<=255):
            raise ValueError("Этот цвет сейчас недоступен.")
        if heat.asset_hash and p.assets!=heat.asset_hash:
            raise ValueError("Версия игровых файлов отличается от комнаты.")
        # Readers of the last finish sheet have not signed up for this race.
        if heat.state=="waiting" and heat.players:
            for old in heat.players.values():
                self.hub.members.pop(old.id)
                old.ready=False
            heat.players.clear()
        heat.clear_rematch()
        used={other.color for other in heat.players.values()}
        if p.color in used: p.color=next(i for i in range(len(PAINTS)) if i not in used)
        heat.players[p.id]=p
        p.ready=True
        if paint is not None: p.paint=paint
        heat.asset_hash=p.assets
        self.hub.members[p.id]=heat
        del heat.signups[4-len(heat.players):]
        if heat.state!="boarding":
            heat.state="boarding"
            self.departures[heat]=asyncio.get_running_loop().call_later(3,self.launch,heat)
        heat.broadcast(heat.roster())
        self.check_departures()

    def close(self):
        if self.timer: self.timer.cancel()
        for heat in list(self.departures): self.cancel_departure(heat)
