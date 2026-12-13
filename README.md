# Death Rally Online

[Русский](README.ru.md) · [Download the latest release](https://github.com/Loremorian/death-rally-online/releases/latest) · [Quick start](docs/QUICKSTART.md) · [Credits](CREDITS.md)

## Public server is online

**Join the game at `109.69.17.59:27960`.** The address is already filled in on first launch. Download the Windows installer and race with friends and classic rivals.

**C++ · Windows lobby** &nbsp; | &nbsp; **C · racing engine** &nbsp; | &nbsp; **Python · dedicated server**

![Fan art of Susie Stock and Nasty Nick after a race](docs/images/susie-nick-poster-final.png)

Race your friends and the original Death Rally drivers on nine classic tracks plus the Adversary circuit in Arcade. Two friends can race two bots, four friends can fill the grid, and a lone driver can take on three familiar rivals.

![Career board with classic rivals and their cars](docs/images/career-signup.png)

## Choose your race

| The workshop | Race against classic rivals |
| --- | --- |
| ![Car selection and workshop upgrades](docs/images/garage.png) | ![A race with Sam Speed, Nasty Nick and Suzy Stock](docs/images/classic-race.png) |

**Arcade.** Pick the circuit, laps, car and upgrades. Mix bot models, enable mines or a spiked bumper. Unlimited boost and mines are available for unranked races.

**Random loadout.** The server draws one of ten circuits at the start of every race and rematch. The host draws one of the six standard cars. Every other driver gets the same model or one class above or below, with independent upgrades, mines and spikes revealed at the start.

**Career.** Start with a Vagabond and $100, choose a league, race for prize money and spend it on repairs, upgrades or another car. Watch the classic drivers sign up before committing. Different leagues in the same room can race at the same time.

**The paddock.** Human and classic drivers share the win leaderboard and track records by car. The lobby also has driver profiles, portraits, post-race results and a newspaper.

In Arcade, race the Adversary car on its home circuit with up to four drivers. Before a ranked finish reaches the leaderboards or a career garage, the server replays the recorded inputs with its own copy of Dree. On a headless Ubuntu server, run the Linux server command in the [server guide](docs/server.md) under `xvfb-run -a` with Wine and a writable Wine prefix.

### Your childhood rivals are back

Remember Sam Speed, Jane Honda and the other rivals from your childhood? They are back on the grid. Classic drivers gradually sign up for career races and build their own records in every completed, ranked server race. They share the win leaderboard with human players and compete for the fastest lap for each car and track. Bring friends or race three familiar faces on your own. Just race and have fun.

Have an idea or found a bug? [Open an issue](https://github.com/Loremorian/death-rally-online/issues/new/choose). English and Russian are welcome.

Join the [community discussions](https://github.com/Loremorian/death-rally-online/discussions). To report a security issue privately, use [GitHub's private reporting](https://github.com/Loremorian/death-rally-online/security/advisories/new).

## Play

Install the Windows client or extract the portable ZIP, then launch `DreeClient.exe`. Both downloads include the game files. Join the public server or enter the address of your own. [Downloads](https://github.com/Loremorian/death-rally-online/releases) · [Setup and controls](docs/QUICKSTART.md) · [Original game](https://store.steampowered.com/app/358270/Death_Rally_Classic/)

**Want to watch the old rivals race?** Choose **DEMO (Bots Play)** outside a room. Four drivers race across ten shuffled circuits, with random upgrades and a chance of seeing the Adversary. The standings show their portraits between races. Press **Esc** to return to the lobby.

In **Graphics**, choose **4:3, 16:9 or 21:9**. A fresh Windows installation starts in 4:3 with **×2 rendering, smooth motion and DirectX 11 with VSync**. Portable starts in classic mode with GDI. Both keep your saved choices. The FPS counter and debug logs start off.

## Build and fork

On Windows, install Git and Python 3.11+, place the original Windows game files in `Drally-OfWin`, then run `.\scripts\Bootstrap.ps1` in PowerShell. The script builds the C++ lobby and the Dree race engine. Install `pyinstaller` and `cryptography` to build the Windows server and prepare public release archives with `python scripts/build_public_release.py`. The visual tests use Pillow.

The Python server owns rooms, registration, career balances and results. Each Windows client runs the same simulation at 70 ticks per second and draws its own camera. [Network protocol](docs/network-protocol.md) · [Gameplay rules](docs/gameplay.md) · [Server guide](docs/server.md)

## Credits and projects

- **Remedy Entertainment and 3D Realms** created and published [Death Rally (Classic)](https://store.steampowered.com/app/358270/Death_Rally_Classic/). Jari Komppa brought the game to Windows.
- **Enrique Somolinos and contributors** created [DreeRally](https://github.com/enriquesomolinos/DreeRally), the basis of our racing engine.
- **victortrnka** investigated original game behaviour in [DreeRally 0.4.x](https://github.com/victortrnka/DreeRally/tree/0.4.x), including road surface sampling and mine effects.
- **urxp and contributors** reconstructed the DOS game in [dRally](https://github.com/urxp/dRally), a reference for camera behaviour, collisions, headlights and pickups.

Thank you to everyone who has kept this game alive. [Full credits, licences and individual changes](CREDITS.md)
