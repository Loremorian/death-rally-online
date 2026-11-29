"""Original Dree circuit names, showroom models and shop upgrade limits."""
import re

RIVALS = ("SAM SPEED", "JANE HONDA", "DUKE NUKEM", "NASTY NICK", "MOTOR MARY",
          "MAD MAC", "MATT MILER", "CLINT WEST", "LEE VICE", "DARK RYDER",
          "GREG PECK", "SUZY STOCK", "IRON JOHN", "MORI SATO", "CHER STONE",
          "DIESEL JOE", "MIC DAIR", "LIZ ARDEN", "BOGUS BILL", "FARMER TED")
# Starting grid order in dRally's ___2415ch. Career names can shift one
# place when the player's portrait is skipped. The lobby has no portrait slot.
RIVAL_MODELS = (5,5,5,4,4,4,4,3,3,3,2,2,2,2,1,1,1,0,0,0)


def select_rivals(settings, names, priority):
    """Fill bot seats in order, keeping the room's tie-break order stable."""
    available = [i for i in priority if RIVALS[i] not in names]
    common = settings["bot_car"] if settings["bot_car"] >= 0 else settings["car"]
    result = []
    for override in settings["bot_cars"][:4-len(names)]:
        model = common if override < 0 else override
        rival = min(available, key=lambda i: abs(RIVAL_MODELS[i] - model))
        result.append(rival)
        available.remove(rival)
    return result


def draw_grid(settings, names, rng):
    """Resolve the room's settings once for all engines and the result database."""
    cfg = dict(settings)
    same = cfg.pop("bot_same", None)
    models = list(cfg["bot_cars"])
    player = cfg["car"]
    neighbours = [m for m in (player - 1, player + 1) if m in RIVAL_MODELS]
    for i in range(4 - len(names)):
        if same:
            models[i] = player
        elif models[i] < 0:
            common = cfg["bot_car"]
            models[i] = common if common >= 0 else rng.choice(neighbours) if same == 0 else player
    cfg["bot_cars"] = models
    priority = rng.sample(range(len(RIVALS)), len(RIVALS))
    return cfg, select_rivals(cfg, names, priority)


def draw_random_grid(settings, human_slots, rng):
    # Only the six shop models have per-part upgrades. Draw once per match.
    pool = sorted(set(RIVAL_MODELS))
    host_model = rng.choice(pool)
    nearby = [model for model in pool if abs(model - host_model) <= 1]
    models = [host_model] + [rng.choice(nearby) for _ in range(3)]
    bots = models[len(human_slots):]
    cfg = dict(settings, track=rng.randint(1, len(TRACKS)), car=host_model, engine=0, tire=0, armour=0, mines=0, spikes=0,
               bot_car=-1, bot_cars=bots + [-1] * (3 - len(bots)))
    cfg.pop("bot_same", None)
    rivals = select_rivals(cfg, {s["name"] for s in human_slots}, rng.sample(range(len(RIVALS)), len(RIVALS)))
    equipment = []
    for model in models:
        parts = {key: rng.randint(0, cap) for key, cap in zip(UPGRADES, LIMITS[model])}
        equipment.append(dict(loadout=dict(car=model, damage=0, **parts),
                              supplies=[item for item in ("mines", "spikes") if rng.randrange(2)]))
    return cfg, rivals, equipment


def nickname(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9 _-]{0,9}[A-Za-z0-9])?", value):
        raise ValueError("Ник: 1–11 знаков, латиница и цифры. Внутри можно пробел, дефис и подчёркивание.")
    return value.upper()
TRACKS = ("Suburbia", "Downtown", "Utopia", "Rock Zone", "Snake Alley", "Oasis",
          "Velodrome", "Holocaust", "Bogota", "Adversary")
CARS = ("Vagabond", "Dervish", "Sentinel", "Shrieker", "Wraith", "Deliverator", "Adversary")
# Indices in the original licence screen's COPPER.PAL.
PAINTS = (("Красный", 0), ("Синий", 160), ("Жёлтый", 40), ("Зелёный", 80),
          ("Оранжевый", 24), ("Бирюзовый", 128), ("Фиолетовый", 184), ("Розовый", 224))
UPGRADES = ("engine", "tire", "armour")
LIMITS = ((1, 2, 1), (2, 2, 2), (2, 3, 2), (3, 3, 3), (3, 4, 3), (4, 4, 4), (0, 0, 0))
BOT_MODES = ("original", "dree")
BOT_MODE_LABELS = ("Like original", "Dree")


def validate(settings):
    fields = ("track", "laps", "car", *UPGRADES)
    if not isinstance(settings, dict) or any(type(settings.get(k)) is not int for k in fields):
        raise ValueError("Некорректные настройки заезда.")
    car = settings["car"]
    if not 0 <= car < len(CARS) or not 1 <= settings["track"] <= len(TRACKS) or not 1 <= settings["laps"] <= 20:
        raise ValueError("Некорректная трасса, машина или число кругов.")
    if any(not 0 <= settings[k] <= cap for k, cap in zip(UPGRADES, LIMITS[car])):
        raise ValueError("Этот уровень недоступен для выбранной машины.")
    mode = settings.get("bot_mode", "original")
    if mode not in BOT_MODES:
        raise ValueError("Неизвестная механика ботов.")
    equipment = {key: settings.get(key, 0) for key in ("mines", "spikes")}
    if any(type(value) is not int or value not in (0, 1) for value in equipment.values()):
        raise ValueError("Для мин и шипастого бампера выберите «Вкл» или «Выкл».")
    for key in ("unlimited_mines","unlimited_turbo"):
        value=settings.get(key,0)
        if type(value) is not int or value not in (0,1):
            raise ValueError("Некорректные настройки Fun.")
        equipment[key]=value
    random_grid = settings.get("random_grid", 0)
    if type(random_grid) is not int or random_grid not in (0, 1):
        raise ValueError("Некорректная настройка Random.")
    if random_grid:
        equipment["random_grid"] = 1
        equipment["unlimited_mines"] = 0
    bot_car = settings.get("bot_car", -1)
    if type(bot_car) is not int or not -1 <= bot_car < len(CARS):
        raise ValueError("Неизвестная машина ботов.")
    bot_cars = settings.get("bot_cars", [-1]*3)
    if (not isinstance(bot_cars, list) or len(bot_cars)!=3 or
            any(type(v) is not int or not -1<=v<len(CARS) for v in bot_cars)):
        raise ValueError("Неизвестная машина соперника.")
    if "bot_same" in settings:
        same = settings["bot_same"]
        if type(same) is not int or same not in (0, 1):
            raise ValueError("Некорректный режим выбора машин ботов.")
        equipment["bot_same"] = same
    return {**{k: settings[k] for k in fields}, "bot_mode": mode, "bot_car": bot_car,
            "bot_cars": list(bot_cars), **equipment}


def race_args(settings):
    cfg = validate(settings)
    cfg.pop("bot_same", None)
    cfg.pop("random_grid", None)
    models = cfg.pop("bot_cars")
    args = [arg for key, value in cfg.items() for arg in ("--" + key.replace("_", "-"), str(value))]
    return [*args, "--bot-cars", *map(str,models)]


def grid_colors(human_colors):
    free = [i for i in range(len(PAINTS)) if i not in human_colors]
    return [*human_colors, *free][:4]


def paint_args(colors):
    return ["--paints", *(str(PAINTS[color][1]) for color in colors)]
