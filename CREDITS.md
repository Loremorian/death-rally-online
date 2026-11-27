# Credits · Авторы и источники

Death Rally Online is a fan project. Our thanks go to the people who made the game, brought it to Windows and documented how it works. Спасибо всем, кто создал Death Rally, перенёс её на Windows и восстановил работу движка.

The original lobby and server code written for Death Rally Online is available under the [MIT License](LICENSE). The modified Dree engine follows upstream CC BY-SA 4.0. Third-party code and original game assets retain their respective terms.

Собственный код лобби и сервера распространяется по [лицензии MIT](LICENSE). Доработанный движок Dree сохраняет CC BY-SA 4.0. Сторонние компоненты и материалы оригинальной игры сохраняют условия своих авторов.

| Source / Источник | Contribution | Что использовано |
| --- | --- | --- |
| [Death Rally (Classic)](https://store.steampowered.com/app/358270/Death_Rally_Classic/) | Remedy Entertainment created the original game, published by 3D Realms (Apogee Software). The tracks, cars, opponents, portraits, art, music and sounds come from the original Windows game. | Remedy создала оригинал, 3D Realms (Apogee Software) издала игру. Трассы, машины, соперники, портреты, графика, музыка и звуки взяты из оригинальной Windows-версии. |
| [Jari Komppa, account of the Windows port](https://media.gdcvault.com/GD_Mag_Archives/GDM_April_2010.pdf) | Jari Komppa programmed the Windows port, with production support by Markus Mäki and installer by Jonathan Hallier. Its executable and documentation are references for game behaviour. | Яри Компа с командой перенёс игру на Windows. С официальной версией мы сверяли поведение игры. Полные титры порта есть в readme установленной игры. |
| [Enrique Somolinos and DreeRally contributors](https://github.com/enriquesomolinos/DreeRally/tree/ea22c42338c87df7e1a26ba51f4dc2384113b0d8) · [contributors](https://github.com/enriquesomolinos/DreeRally/graphs/contributors) | The Windows race engine, including upstream campaign fixes. Our patches add quick races, network input, per-driver cameras and presentation fixes. [Upstream licence](licenses/DreeRally-CC-BY-SA-4.0.md) | Основа гоночного движка. Наши изменения добавляют быстрые и сетевые гонки, камеры игроков и исправления отрисовки. Лицензия основы и её адаптаций — CC BY-SA 4.0. |
| [victortrnka/DreeRally 0.4.x](https://github.com/victortrnka/DreeRally/tree/0.4.x) · [road contact](https://github.com/victortrnka/DreeRally/commit/b6b2285) · [mines](https://github.com/victortrnka/DreeRally/commit/0adff23) | Comparison with the original executable informed road sampling and mine animations. | Из сверки с оригиналом взяли порядок округления координат покрытия и восстановили анимацию взрывов мин. |
| [urxp/dRally and contributors](https://github.com/urxp/dRally/tree/920d85a7f3c3b95abb685bc26b5f6d67a2f4b982) · [pickups](https://github.com/urxp/dRally/blob/920d85a7f3c3b95abb685bc26b5f6d67a2f4b982/race___526ach.c) | Independent reconstruction of the DOS game. Reference for camera lag, collision geometry, headlights, rival names and pickups. [MIT notice](licenses/dRally-MIT.txt) | Отдельная реконструкция DOS-игры. По ней проверяли камеру, столкновения, фары, имена соперников и бонусы на трассе. |
| [Dropbox json11](https://github.com/dropbox/json11) · [licence](src/native/json11/LICENSE.txt) | JSON messages in the C++ lobby. | Обработка сообщений JSON в лобби. |
| [SDL 1.2](https://github.com/libsdl-org/SDL-1.2) · [FMOD / Firelight Technologies](https://www.fmod.com/) | Runtime libraries used by the Windows engine. | Библиотеки оконного вывода, ввода и звука. |
| [Zig](https://ziglang.org/) · [Python](https://www.python.org/) · [PyInstaller](https://pyinstaller.org/) | C/C++ toolchain, server runtime and Windows packaging. | Сборка C/C++, среда сервера и упаковка для Windows. |
| [SQLite](https://sqlite.org/) · [OpenSSL](https://openssl-library.org/) · [cryptography](https://cryptography.io/) · [CFFI](https://cffi.readthedocs.io/) | Account and career storage, TLS and certificate generation. | Хранение профилей и карьеры, защищённые соединения и выпуск сертификатов. |
| [Pillow](https://python-pillow.org/) | Image inspection and visual regression tests. | Проверки графики и подготовка снимков экрана. |
| [Inno Setup](https://jrsoftware.org/inno-setup/) · [translations](https://jrsoftware.org/inno-setup/translations) | Windows installer by Jordan Russell and Martijn Laan, with community translations including Zhenghan Yang and GoneTone. | Установщик для Windows и переводы сообщества, включая китайские переводы Zhenghan Yang и GoneTone. |

[Engineering notes with individual comparisons and other community ports](docs/Обзор%20форков%20Dree.md) · [Проверки и ссылки на конкретные участки кода](docs/Обзор%20форков%20Dree.md)

Screenshots show the fan client running Death Rally content. Original game materials remain subject to the terms supplied with Death Rally. На снимках показана работа клиента с ресурсами Death Rally. Условия использования оригинальных материалов приведены в лицензии игры.

The Susie Stock and Nasty Nick poster is AI-generated fan art, created with OpenAI ImageGen using the original in-game portraits and car images as visual references. Постер со Сьюзи Сток и Nasty Nick создан с помощью OpenAI ImageGen по оригинальным игровым портретам и изображениям машин.
