# Death Rally Online

[Русский](README.ru.md) · [Download v0.0.1](https://github.com/Loremorian/death-rally-online/releases/tag/v0.0.1) · [Quick start](docs/QUICKSTART.md) · [Credits](CREDITS.md)

Race your friends and the original Death Rally drivers on nine classic tracks. Two friends can race two bots, four friends can fill the grid, and a lone driver can take on three familiar rivals.

![Four cars on the starting grid in Death Rally Online](docs/images/race.png)

| The workshop | Career race board |
| --- | --- |
| ![Car selection and workshop upgrades](docs/images/garage.png) | ![Three career leagues accepting drivers](docs/images/signup.png) |

**Arcade.** Pick the circuit, laps, car and upgrades. Mix bot models, enable mines or a spiked bumper. Unlimited boost and mines are available for unranked races.

**Career.** Start with a Vagabond and $100, choose a league, race for prize money and spend it on repairs, upgrades or another car. Watch the classic drivers sign up before committing. Different leagues in the same room can race at the same time.

**The paddock.** Human and classic drivers share the win leaderboard and track records by car. The lobby also has driver profiles, portraits, post-race results and a newspaper.

## Play

Extract the Windows client, launch `DreeClient.exe` and select `MENU.BPA` from your installed Windows edition of Death Rally (Classic) on first launch. One player hosts the Windows or Linux server and shares its address. [Downloads](https://github.com/Loremorian/death-rally-online/releases) · [Setup and controls](docs/QUICKSTART.md) · [Original game](https://store.steampowered.com/app/358270/Death_Rally_Classic/)

## Build and fork

On Windows, install Git and Python 3.11+, place the original Windows game files in `Drally-OfWin`, then run `.\scripts\Bootstrap.ps1` in PowerShell. The script builds the C++ lobby and the Dree race engine. Install `pyinstaller` and `cryptography` to build the Windows server and prepare public release archives with `python scripts/build_public_release.py`. The visual tests use Pillow.

The Python server owns rooms, registration, career balances and results. Each Windows client runs the same simulation at 70 ticks per second and draws its own camera. [Network protocol](docs/network-protocol.md) · [Gameplay rules](docs/gameplay.md) · [Server guide](docs/server.md)

Thanks to Remedy Entertainment and 3D Realms for Death Rally, Jari Komppa for its Windows port, Enrique Somolinos and contributors for DreeRally, victortrnka for investigating the fork, and urxp and contributors for reconstructing the DOS game. [Sources, licences and individual changes](CREDITS.md)
