# Quick start · Первый запуск

## English

1. Download the Windows setup or portable client archive from [Releases](https://github.com/Loremorian/death-rally-online/releases). Both include the game files. Run setup or extract the Client folder from the ZIP.
2. Launch `DreeClient.exe`. Setup defaults to ×2, smooth motion and DirectX 11 with VSync. Portable starts with classic graphics. Open **Graphics** to change the defaults or turn on the FPS counter.
3. The public server `109.69.17.59:27960` is prefilled on first launch. To host your own, run `Server/Dree-Server.exe` and share its address. On that PC, use `127.0.0.1:27960`. For Internet play, allow inbound TCP 27960. Place the matching Client folder beside Server. A Linux host also needs Python 3.11+, OpenSSL, Wine (32/64-bit support), and the extracted Windows server of the same version.
4. Enter a nickname and a password of at least eight characters. First login registers your nickname. Pick or create an Arcade room. Everyone clicks **Ready** and the host can start with empty seats filled by bots. Four ready drivers start automatically.
5. For Career, enter the workshop or sign up for a league on the race board. Your first car is a Vagabond with $100 for expenses. Race damage carries over to the workshop.

## Русский

1. Скачайте установщик или переносной архив клиента для Windows со [страницы выпусков](https://github.com/Loremorian/death-rally-online/releases). Игровые файлы входят в оба варианта. Запустите установщик или распакуйте папку Client из ZIP.
2. Запустите `DreeClient.exe`. После установки включены ×2, плавное движение и DirectX 11 с VSync. В переносной версии по умолчанию выбрана классическая графика. Изменить настройки или включить счётчик FPS можно в разделе **«Графика»**.
3. При первом запуске уже указан публичный сервер `109.69.17.59:27960`. Для своего сервера откройте `Server/Dree-Server.exe` и передайте друзьям адрес из окна. На том же ПК подойдёт `127.0.0.1:27960`. Для игры через интернет откройте входящий TCP 27960. На Linux выполните команду ниже. Рядом с Server положите папку Client этой сборки. Для Linux также нужны Python 3.11+, OpenSSL, Wine с поддержкой 32/64 бит и распакованный Windows-сервер той же версии.
4. Введите ник и пароль от восьми символов. Первый вход регистрирует ник. Выберите или создайте аркадную комнату. Когда все нажали **Готов**, хозяин может начать гонку, а свободные места займут боты. Четверо готовых игроков стартуют автоматически.
5. В карьерной комнате можно зайти в мастерскую или записаться на заезд одной из трёх лиг. На старте у вас Vagabond и $100. Повреждения после гонки переходят в гараж.

```sh
PYTHONPATH=src python3 -m drmp.server --bind 0.0.0.0 --port 27960 --race-runtime ./Client --windows-verifier ./Server/Dree-Server.exe
```

| Action / Действие | Key / Клавиша |
| --- | --- |
| Steer, accelerate, brake / Руль, газ, тормоз | ← ↑ → ↓ |
| Turbo / Нитро | Shift |
| Fire / Стрельба | Ctrl |
| Mine / Мина | Alt |
| Horn / Гудок | Space |
| Full screen / Полный экран | Alt + Enter |

[Credits · Авторы](https://github.com/Loremorian/death-rally-online/blob/main/CREDITS.md)
