<div align="center">
  <img src="assets/logo.png" alt="VPN Deck — VPN для Steam Deck и SteamOS" width="88" height="88">
  <h1>VPN Deck</h1>
  <p><strong>Отсканировал QR. Выбрал быстрый сервер. Включил VPN.</strong></p>
  <p>
    Плагин Decky Loader для <strong>Steam Deck</strong>, <strong>Steam Machine</strong> и любой <strong>SteamOS</strong>.<br>
    <strong>AmneziaWG</strong>, <strong>VLESS (REALITY)</strong>, <strong>Hysteria2</strong>, <strong>подписки</strong> с пингом серверов, <strong>WireGuard</strong> и <strong>sing-box</strong> — импорт по QR с телефона и установка в одну команду.
  </p>
  <p>
    <a href="https://github.com/MrWaip/vpn-deck/releases/latest"><img src="https://img.shields.io/github/v/release/MrWaip/vpn-deck?style=flat-square&color=1a9fff" alt="Последний релиз"></a>
    <a href="https://github.com/MrWaip/vpn-deck/releases"><img src="https://img.shields.io/github/downloads/MrWaip/vpn-deck/total?style=flat-square&color=4ade80" alt="Скачивания"></a>
    <a href="https://github.com/MrWaip/vpn-deck/stargazers"><img src="https://img.shields.io/github/stars/MrWaip/vpn-deck?style=flat-square&color=fbbf24" alt="Звёзды GitHub"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/MrWaip/vpn-deck?style=flat-square" alt="Лицензия BSD-3-Clause"></a>
  </p>
  <p>
    <a href="#установка"><strong>Установить</strong></a>
    · <a href="#возможности">Возможности</a>
    · <a href="#быстрый-старт">Быстрый старт</a>
    · <a href="#частые-вопросы">FAQ</a>
    · <a href="README.md"><strong>English</strong></a>
  </p>
  <p>Импорт по QR и подключение на тестовом стенде · <a href="docs/media/demo.mp4">Steam Deck OLED</a> · <a href="docs/media/machine.mp4">Steam Machine</a> · <a href="docs/media/phone.mp4">Мобильная форма</a></p>
  <img src="docs/media/demo.gif" alt="Демо VPN Deck: импорт по QR-коду, замер пинга VLESS-подписки и переключение в игровом режиме" width="760">
</div>

Сканирование QR и мобильная форма показаны в эмуляторе. Записи без монтажа · [Steam Deck OLED](docs/media/deck-uncut.mp4) · [Steam Machine](docs/media/machine-uncut.mp4)

## Возможности

> Здесь описана версия из ветки разработки. Оба способа установки загружают последний публичный релиз. В 3.1.0 доступен ручной импорт. QR, замер задержки и Hysteria2 показаны в тестовой версии.

- **Импорт конфигов по QR-коду и короткой ссылке** — отсканируйте QR с телефона (iOS / Android) или откройте короткую ссылку на ПК, чтобы отправить `vless://`, AmneziaVPN `vpn://`, URL подписки, `.conf` или `.json` прямо на устройство по локальному Wi-Fi. Без ввода длинных ключей с геймпада.
- **Замер пинга VLESS-подписок и сортировка** — проверяет реальную задержку через `sing-box` по кнопке (отсеивает нерабочие узлы и битые ключи), поднимает быстрые серверы наверх с понятными подписями (`Fast / Medium / Slow / Unreachable`), умеет **⚡ Pick fastest**, закреплять избранные ★ и сохраняет последний замер между запусками.
- **Обновление в 1 клик и опциональное автообновление** — плагин проверяет новые релизы на GitHub и обновляется прямо внутри интерфейса (сначала скачивает архив, затем перезапускает Decky, не трогая ваши конфиги и настройки). В **Settings** можно включить **Auto-update on startup**.
- **Поддерживаемые протоколы** — VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), Hysteria2 (`hy2://` / `hysteria2://` с salamander obfs и port hopping), v2ray / Xray-подписки (3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN), AmneziaWG (`.conf` и AmneziaVPN `vpn://` AWG/WG), WireGuard (`.conf`) и свои конфиги `sing-box` JSON.
- **Стабильность на SteamOS** — автоподключение после перезагрузки, переживает сон, смену Wi-Fi/раздачи с телефона и обновления SteamOS (сам чинит симлинки AWG в `/etc`).
- **Статус и диагностика связи** — страна и IP выхода, текущая скорость и быстрая проверка доступности Steam, YouTube, Discord, Twitch и Cloudflare.

## Установка

Откройте быстрый доступ (**···** на Deck). Если значка вилки нет, [сначала установите Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader#installation).

### Рабочий стол

1. Откройте меню **Steam** на Deck или контроллере. Выберите **Выключение → Перейти к рабочему столу**.
2. В браузере **на самой консоли** откройте [страницу установки](https://mrwaip.github.io/vpn-deck/ru/#install) и нажмите **Скопировать команду**. Если уже читаете этот README на консоли, нажмите значок копирования справа от команды ниже. Набирать её с геймпада не нужно. [Скрипт установки](https://github.com/MrWaip/vpn-deck/blob/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh) скачает последний релиз и перезапустит Decky.

```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh | bash
```

3. В меню внизу слева найдите **Konsole**. Для экранной клавиатуры на Deck дождитесь запуска Steam, нажмите на строку поиска и зажмите **Steam + X**.
4. В Konsole нажмите правую кнопку мыши (левый курок на Deck) → **Вставить** или **Ctrl + Shift + V**, затем **Enter**.
5. Если потребуется, введите **локальный пароль SteamOS**. Символы при вводе скрыты. Если пароля ещё нет, выполните `passwd`, введите новый пароль дважды и повторите установку. Пароль аккаунта Steam здесь не нужен.
6. После **Done!** дважды нажмите ярлык **Return to Gaming Mode**. Откройте быстрый доступ → Decky → **vpn-deck**. Если Decky не перезапустился, перезагрузите SteamOS.

[От копирования команды до установки на Steam Machine](docs/media/install-demo-ru.mp4) · Установка из локальной копии ZIP во временную папку без перезапуска Decky.

![Открытие Konsole, вставка команды и результат установки](docs/media/install-demo-ru.gif)

### Игровой режим

1. Откройте быстрый доступ → **Decky → ⚙ → Общее**. Прокрутите вниз и включите **Режим разработчика** в Decky.
2. На вкладке **Разработчик** вставьте адрес в поле «Ссылка» под строкой **Установить плагин из URL**.


```
https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

3. Нажмите **Установить** и прочитайте предупреждение о стороннем плагине. Если доверяете источнику, нажмите **Continue** и подтвердите установку. Откройте Decky → **vpn-deck**.

[Запись на Steam Deck OLED до экрана подтверждения](docs/media/decky.mp4).

Если неудобно вставлять ссылку, [скачайте ZIP](https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip) в «Загрузки» в режиме рабочего стола. Вернитесь во вкладку «Разработчик», нажмите **Обзор** у пункта ZIP и выберите архив целиком.

## Быстрый старт

В **3.1.0** выберите **Импортировать конфиг**, вставьте ссылку или выберите файл, затем включите профиль. Ниже показан сценарий для тестовой версии. Форма на телефоне работает по HTTP, используйте только доверенную сеть.

1. Откройте меню быстрого доступа (`···`) → Decky → **VPN Deck**.
2. Нажмите **Import via QR** *(работает в одной локальной сети Wi-Fi и без включённого VPN)*:
   - Отсканируйте QR-код с телефона или откройте короткую ссылку на компьютере.
   - Вставьте ссылку (`vless://`, URL подписки `https://...`, AmneziaVPN `vpn://`) или выберите файл (`.conf`, `.txt`, `.json`).
   - Нажмите **Send to device** — конфиг мгновенно появится в списке.
3. Для **VLESS-подписки** нажмите **Server** → **Ping servers** → **⚡ Pick fastest** (понравившиеся серверы можно закрепить звёздочкой ★).
4. Включите переключатель напротив нужного конфига.

> **Совет (AmneziaWG):** если туннель поднялся, но сайты и игры не открываются — оставьте галочку **Set MTU 1280** при импорте.

## Совместимость

- **Панели и клиенты:** 3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN, Nekoray, AmneziaVPN (AWG/WG), любые серверы WireGuard / AmneziaWG.
- **Устройства и ОС:** Steam Deck (LCD и OLED) и SteamOS; также совместимо со Steam Machine, Bazzite, ChimeraOS и другими x86_64 Linux с Decky Loader.

## Частые вопросы

**Передаются ли мои ключи через сторонние серверы при импорте по QR?**
Нет. Плагин поднимает временную локальную страницу только на вашем LAN IP пока открыто окно QR, с временным токеном в ссылке. Данные не выходят за пределы домашнего Wi-Fi.

**Почему импорт по QR работает только без включённого VPN?**
Если на телефоне или на Steam Deck включён VPN, локальный IP (`192.168.x.x`) может не дойти до устройства. Если VPN включён на Deck, окно QR само предупредит и даст кнопку **Turn off VPN** в 1 клик.

**Слетит ли VPN после обновления SteamOS или плагина?**
Нет. Ваши конфиги и настройки хранятся отдельно от папки плагина, а симлинки AmneziaWG в `/etc` плагин восстанавливает автоматически при старте.

**Как работает замер пинга VLESS-подписок?**
Плагин запускает временный `sing-box` без изменения маршрутов и параллельно замеряет реальный отклик через каждый VLESS-сервер — это сразу отсеивает мёртвые узлы и показывает настоящую задержку.

## Дисклеймер

**Ограничение ответственности:** плагин — технический инструмент для управления сетевыми конфигурациями (AmneziaWG, WireGuard, VLESS, sing-box). Использование — на ваш страх и риск. Вы самостоятельно отвечаете за соблюдение законодательства вашей страны или региона. Разработчик не призывает к нарушению законов и не несёт ответственности за способ и цели использования плагина.

Плагин разрабатывается в свободное время. При проблемах заводите детальный issue на [GitHub](https://github.com/MrWaip/vpn-deck/issues): опишите шаги воспроизведения, версию плагина и SteamOS.

<sub>BSD-3-Clause · AmneziaWG и sing-box включены в релиз под своими лицензиями.</sub>
