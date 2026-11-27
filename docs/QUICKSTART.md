# Quick start · Первый запуск

## English

1. Download the Windows client archive from [Releases](https://github.com/Loremorian/death-rally-online/releases) and extract the entire Client folder. Install [Death Rally (Classic)](https://store.steampowered.com/app/358270/Death_Rally_Classic/) for Windows.
2. Launch `DreeClient.exe`. The first time, select `MENU.BPA` in your original Windows game folder. The client prepares the files and opens the lobby. For unattended setup use `PrepareClient.exe --source "C:\Games\Death Rally"`.
3. One person runs `Server/Dree-Server.exe` from the Windows server download and shares the displayed address. On the same PC, use `127.0.0.1:27960`. For Internet play, the host must allow inbound TCP 27960. A Linux host can unpack the Linux server and run the command below with Python 3.11+ and OpenSSL.
4. Enter a nickname and a password of at least eight characters. First login registers your nickname. Pick or create an Arcade room. Everyone clicks **Ready** and the host can start with empty seats filled by bots. Four ready drivers start automatically.
5. For Career, enter the workshop or sign up for a league on the race board. Your first car is a Vagabond with $100 for expenses. Race damage carries over to the workshop.

## Русский

1. Скачайте архив клиента для Windows со [страницы выпусков](https://github.com/Loremorian/death-rally-online/releases), распакуйте папку Client целиком и установите [Death Rally (Classic)](https://store.steampowered.com/app/358270/Death_Rally_Classic/) для Windows.
2. Запустите `DreeClient.exe`. При первом запуске выберите файл `MENU.BPA` в папке оригинальной Windows-игры. После подготовки откроется лобби. Для автоматической установки можно вызвать `PrepareClient.exe --source "C:\Games\Death Rally"`.
3. На одном компьютере откройте `Server/Dree-Server.exe` из архива сервера и передайте друзьям адрес из окна. На том же ПК подойдёт `127.0.0.1:27960`. Для игры через интернет откройте входящий TCP 27960. На Linux распакуйте архив сервера и выполните команду ниже. Нужны Python 3.11+ и OpenSSL.
4. Введите ник и пароль от восьми символов. Первый вход регистрирует ник. Выберите или создайте аркадную комнату. Когда все нажали **Готов**, хозяин может начать гонку, а свободные места займут боты. Четверо готовых игроков стартуют автоматически.
5. В карьерной комнате можно зайти в мастерскую или записаться на заезд одной из трёх лиг. На старте у вас Vagabond и $100. Повреждения после гонки переходят в гараж.

```sh
PYTHONPATH=src python3 -m drmp.server --bind 0.0.0.0 --port 27960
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
