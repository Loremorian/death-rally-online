"""Install offline notices and localized links alongside the Windows client."""
from html import escape
from pathlib import Path
from shutil import copyfile

PROJECTS = (
    ("DreeRally", "enriquesomolinos/DreeRally", ("DreeRally.txt", "DreeRally-README.txt")),
    ("dRally", "urxp/dRally", ("dRally-MIT.txt",)),
    ("json11", "dropbox/json11", ("json11-MIT.txt",)),
    ("SDL 1.2", "libsdl-org/SDL-1.2", ("SDL-notice.txt",)),
    ("Zig", "ziglang/zig", ()),
)
PAGE = {
    "en": ("Licenses and projects", "Game assets", "Modified race engine", "Race camera, collisions and driver roster", "Build tool"),
    "ru": ("Лицензии и проекты", "Файлы оригинальной игры", "Доработанный движок гонки", "Камера гонки, столкновения и имена соперников", "Компилятор"),
    "es": ("Licencias y proyectos", "Archivos del juego", "Motor de carreras modificado", "Cámara de carrera, colisiones y pilotos", "Compilador"),
    "zh": ("许可证与项目", "原版游戏资源", "修改后的赛车引擎", "比赛镜头、碰撞和车手名单", "编译工具"),
}


def install(root: Path, runtime: Path):
    folder = runtime / "licenses"
    folder.mkdir(exist_ok=True)
    notices = {
        "Death-Rally-Online-MIT.txt": "LICENSE",
        "Death-Rally-EULA.txt": "Drally-OfWin/license.txt",
        "DreeRally.txt": "upstream/DreeRally/LICENSE-CC-BY-4.0.md",
        "DreeRally-README.txt": "upstream/DreeRally/README.md",
        "dRally-MIT.txt": "licenses/dRally-MIT.txt",
        "json11-MIT.txt": "src/native/json11/LICENSE.txt",
        "SDL-notice.txt": "upstream/DreeRally/libincludes/SDL_copying.h",
    }
    for name, source in notices.items():
        copyfile(root / source, folder / name)
    for code, (title, assets, engine, reference, compiler) in PAGE.items():
        rows = [f'<h2>Death Rally · Remedy Entertainment</h2><p>{assets} · <a href="Death-Rally-EULA.txt">EULA</a></p>']
        for (name, repo, files), role in zip(PROJECTS, (engine, reference, "JSON", "SDL", compiler)):
            links = [f'<a href="https://github.com/{repo}">GitHub · {repo}</a>']
            if name == "DreeRally":
                links.append('<a href="https://github.com/victortrnka/DreeRally/tree/0.4.x">GitHub · victortrnka/DreeRally 0.4.x</a>')
            links.extend(f'<a href="{file}">{escape(file)}</a>' for file in files)
            rows.append(f'<h2>{name}</h2><p>{role} · ' + ' · '.join(links) + '</p>')
        rows.append('<p><a href="https://store.steampowered.com/app/358270/Death_Rally_Classic/">Death Rally (Classic) · Remedy / 3D Realms</a></p>')
        rows.append('<p>Death Rally Online · <a href="Death-Rally-Online-MIT.txt">MIT</a> · <a href="https://github.com/Loremorian/death-rally-online/blob/main/CREDITS.md">Credits / Авторы и источники</a></p>')
        page = f'''<!doctype html><html lang="{code}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Death Rally · {title}</title><style>body{{background:#170e0b;color:#efe5d2;font:17px/1.6 system-ui;max-width:54rem;margin:auto;padding:2rem}}a{{color:#ffbb71}}h2{{margin-bottom:0}}p{{margin-top:.25rem}}</style>
<h1>{title}</h1>{''.join(rows)}</html>'''
        (folder / f"{code}.html").write_text(page, encoding="utf-8")
    return [folder / name for name in [*notices, *(f"{code}.html" for code in PAGE)]]

