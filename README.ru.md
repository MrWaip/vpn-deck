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
  <img src="assets/demo.gif" alt="Демо VPN Deck: импорт по QR-коду, замер пинга VLESS-подписки и переключение в игровом режиме" width="760">
</div>

## Возможности

- **Импорт конфигов по QR-коду и короткой ссылке** — отсканируйте QR с телефона (iOS / Android) или откройте короткую ссылку на ПК, чтобы отправить `vless://`, AmneziaVPN `vpn://`, URL подписки, `.conf` или `.json` прямо на устройство по локальному Wi-Fi. Без ввода длинных ключей с геймпада.
- **Замер пинга VLESS-подписок и сортировка** — проверяет реальную задержку через `sing-box` по кнопке (отсеивает нерабочие узлы и битые ключи), поднимает быстрые серверы наверх с понятными подписями (`Fast / Medium / Slow / Unreachable`), умеет **⚡ Pick fastest**, закреплять избранные ★ и сохраняет последний замер между запусками.
- **Обновление в 1 клик и опциональное автообновление** — плагин проверяет новые релизы на GitHub и обновляется прямо внутри интерфейса (сначала скачивает архив, затем перезапускает Decky, не трогая ваши конфиги и настройки). В **Settings** можно включить **Auto-update on startup**.
- **Поддерживаемые протоколы** — VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), Hysteria2 (`hy2://` / `hysteria2://` с salamander obfs и port hopping), v2ray / Xray-подписки (3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN), AmneziaWG (`.conf` и AmneziaVPN `vpn://` AWG/WG), WireGuard (`.conf`) и свои конфиги `sing-box` JSON.
- **Стабильность на SteamOS** — автоподключение после перезагрузки, переживает сон, смену Wi-Fi/раздачи с телефона и обновления SteamOS (сам чинит симлинки AWG в `/etc`).
- **Статус и диагностика связи** — страна и IP выхода, текущая скорость и быстрая проверка доступности Steam, YouTube, Discord, Twitch и Cloudflare.

## Установка

> **Если ещё нет Decky Loader** (магазин плагинов для Steam Deck): установите его с [GitHub](https://github.com/SteamDeckHomebrew/decky-loader#installation) — он нужен для запуска VPN Deck в игровом режиме.

### Способ 1: Одна команда в режиме рабочего стола (проще и быстрее всего)
1. Нажмите кнопку **STEAM** → **Питание (Power)** → **Перейти к рабочему столу (Switch to Desktop)**.
2. Нажмите значок в левом нижнем углу → **System** → **Konsole** (терминал).
3. Скопируйте, вставьте команду и нажмите **Enter**:
```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/main/install.sh | bash
```
4. Если спросит пароль — введите пароль от Steam Deck *(если пароль ещё не задавался, сначала выполните `passwd`)*.
5. Нажмите **Return to Gaming Mode** на рабочем столе. Плагин появится в меню `···` → **Decky (вилка)** → **VPN Deck**.

<p align="center">
  <img src="assets/install-demo.gif" alt="Пошаговая видео-инструкция установки VPN Deck в одну команду на Steam Deck" width="760">
</p>

### Способ 2: Без терминала — прямо в игровом режиме
1. Нажмите кнопку **`···`** справа на Steam Deck → значок **вилки (Decky)** → **шестерёнка (Settings)**.
2. Вкладка **General** → включите **Developer mode**.
3. Откройте вкладку **Developer** → **Install Plugin from URL**.
4. Вставьте ссылку и нажмите **Install**:
```
https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

После установки обновлять вручную больше не нужно — кнопка **Update** появится прямо внутри VPN Deck (или включите автообновление в **Settings**).

## Быстрый старт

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
Нет. Плагин поднимает временную локальную страницу только на вашем LAN IP пока открыто окно QR, с одноразовым токеном в ссылке. Данные не выходят за пределы домашнего Wi-Fi.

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
