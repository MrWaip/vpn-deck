<div align="center">
  <img src="assets/logo.png" alt="VPN Deck — VPN для Steam Deck и SteamOS" width="88" height="88">
  <h1>VPN Deck</h1>
  <p><strong>Отсканировал QR. Выбрал быстрый сервер. Включил VPN.</strong></p>
  <p>
    Плагин Decky Loader для <strong>Steam Deck</strong>, <strong>SteamOS</strong>, <strong>Steam Machine</strong> и <strong>Bazzite</strong>.<br>
    <strong>VLESS (REALITY)</strong>, <strong>v2ray / Xray-подписки</strong> с пропинговкой скорости, <strong>AmneziaWG</strong>, <strong>WireGuard</strong> и <strong>sing-box</strong> прямо в игровом режиме.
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
  <img src="assets/demo.gif" alt="Демо VPN Deck: импорт по QR-коду, пропинговка VLESS-подписки и переключение в Gaming Mode" width="760">
</div>

## Возможности

- **Импорт конфигов по QR-коду и короткой ссылке** — отсканируйте QR с телефона (iOS / Android) или откройте короткую ссылку на ПК, чтобы отправить `vless://`, `vpn://`, URL подписки, `.conf` или `.json` прямо на Steam Deck / Steam Machine по локальному Wi-Fi. Больше никакого ввода длинных ссылок с геймпада и LocalSend.
- **Пропинговка VLESS-подписок, сортировка и память** — проверяет реальную скорость работы каждого сервера через `sing-box` (отсеивает нерабочие узлы и битые ключи), сортирует быстрые серверы наверх с понятными подписями («Быстрый / Средний / Медленный / Недоступен»), умеет **⚡ Выбрать быстрый**, закреплять избранные ★ и запоминает результаты между запусками.
- **Обновление в 1 клик и автообновление** — плагин сам проверяет новые релизы на GitHub и обновляется внутри интерфейса (сначала скачивает архив, затем аккуратно перезапускает Decky, не трогая ваши конфиги и настройки). В Настройках можно включить **Автообновление при запуске**.
- **Все популярные протоколы** — AmneziaVPN (`vpn://`), AmneziaWG (`.conf`), WireGuard (`.conf`), VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), v2ray / Xray-подписки (3x-ui, Marzban, Remnawave, Hiddify, v2rayN) и свои конфиги `sing-box` JSON.
- **Стабильность на SteamOS** — автоподключение после перезагрузки, переживает сон, смену Wi-Fi/раздачи с телефона и обновления SteamOS (сам чинит симлинки AWG).
- **Статус и диагностика связи** — страна и IP выхода, текущая скорость и быстрая проверка доступности Steam, YouTube, Discord, Twitch и Cloudflare.

## Установка

Нужен установленный [Decky Loader](https://decky.xyz/). Выберите любой удобный способ:

### Способ 1: Одна команда в Konsole (Desktop Mode / SSH — быстрее всего)
```bash
curl -fsSL https://mrwaip.github.io/vpn-deck/install.sh | bash
```
*(Либо напрямую с GitHub: `curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/main/install.sh | bash`)*

### Способ 2: По ссылке прямо в Gaming Mode (Decky Developer Mode)
1. Decky Loader → настройки → **General** → включите **Developer mode**.
2. **Developer** → **Install Plugin from URL** → введите:
```
https://github.com/mrwaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

### Способ 3: Ярлык для Desktop Mode (в 2 клика)
Скачайте **[VPN-Deck-Installer.desktop](https://github.com/MrWaip/vpn-deck/releases/latest/download/VPN-Deck-Installer.desktop)** в режиме рабочего стола и дважды кликните по нему (запустит тот же `install.sh` в Konsole).

После установки обновлять плагин вручную больше не нужно — кнопка обновления появится прямо внутри VPN Deck (или включите автообновление в Настройках).

## Быстрый старт

1. Откройте меню быстрого доступа (`···`) → Decky → **VPN Deck**.
2. Нажмите **Импорт по QR** *(работает в одной локальной сети Wi-Fi и без включённого VPN)*:
   - Отсканируйте QR-код с телефона или откройте короткую ссылку на компьютере.
   - Вставьте ссылку (`vless://`, URL подписки `https://...`, AmneziaVPN `vpn://`) или выберите файл (`.conf`, `.txt`, `.json`).
   - Нажмите **Отправить на устройство** — конфиг мгновенно появится в списке.
3. Для **VLESS-подписки** нажмите **Сервер** → **Пропинговать** → **⚡ Выбрать быстрый** (понравившиеся серверы можно закрепить звёздочкой ★).
4. Включите переключатель напротив нужного конфига.

> **Совет (AmneziaWG):** если туннель поднялся, но сайты и игры не открываются — оставьте галочку **Установить MTU 1280** при импорте.

## Поддерживаемые протоколы и устройства

- **Протоколы:** VLESS (REALITY, TLS, TCP, WebSocket, gRPC, HTTPUpgrade), подписки v2ray / Xray, AmneziaWG (AWG), AmneziaVPN `vpn://`, WireGuard `.conf`, JSON-конфиги `sing-box`.
- **Совместимые панели и клиенты:** AmneziaVPN, 3x-ui, Marzban, Remnawave, Hiddify, v2rayN, Nekoray, любые серверы WireGuard / AmneziaWG.
- **Устройства и ОС:** Steam Deck (LCD и OLED), SteamOS, Steam Machine, Bazzite, ChimeraOS (любой x86_64 Linux с Decky Loader).

## Частые вопросы

**Передаются ли мои ключи через сторонние серверы при импорте по QR?**
Нет. Плагин поднимает временную локальную страницу прямо на вашем Steam Deck / Steam Machine только пока открыто окно QR, с одноразовым токеном в ссылке. Данные не выходят за пределы домашнего Wi-Fi.

**Почему импорт по QR работает только без включённого VPN?**
Если на телефоне или на Steam Deck включён VPN, локальный IP (`192.168.x.x`) может не дойти до устройства. Если VPN включён на Deck, окно QR само предупредит и даст кнопку **Выключить VPN** в 1 клик.

**Слетит ли VPN после обновления SteamOS или плагина?**
Нет. Ваши конфиги и настройки хранятся отдельно от папки плагина, а симлинки AmneziaWG в `/etc` плагин восстанавливает автоматически при старте.

**Как работает пропинговка VLESS-подписок?**
Плагин запускает временный `sing-box` без изменения маршрутов и параллельно замеряет реальный отклик через каждый VLESS-сервер — это сразу отсеивает мёртвые узлы и показывает настоящую скорость.

## Дисклеймер

**Ограничение ответственности:** плагин — технический инструмент для управления сетевыми конфигурациями (AmneziaWG, WireGuard, VLESS, sing-box). Использование — на ваш страх и риск. Вы самостоятельно отвечаете за соблюдение законодательства вашей страны или региона. Разработчик не призывает к нарушению законов и не несёт ответственности за способ и цели использования плагина.

Плагин разрабатывался на энтузиазме в свободное время. При проблемах заводите детальный issue на [GitHub](https://github.com/MrWaip/vpn-deck/issues): опишите шаги воспроизведения, версию плагина и SteamOS.

<sub>BSD-3-Clause · AmneziaWG и sing-box включены в релиз под своими лицензиями.</sub>
