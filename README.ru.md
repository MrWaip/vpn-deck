> **Дисклеймер. Автор не рекомендует использовать VPN Deck, VPN-сервисы или какие-либо другие упомянутые инструменты и не призывает к нарушению закона.**
>
> VPN Deck — технический инструмент для управления сетевыми конфигурациями. Описания, инструкции и демонстрации приведены только для ознакомления. Вы используете плагин на свой страх и риск и самостоятельно отвечаете за соблюдение законодательства своей страны или региона. Автор не несёт ответственности за способы и цели использования плагина.

<div align="center">
  <a href="https://mrwaip.github.io/vpn-deck/ru/"><img src="docs/media/mark.svg" alt="VPN Deck — VPN для Steam Deck и SteamOS" width="88" height="88"></a>
  <h1>VPN Deck</h1>
  <p>Включайте VPN в игровом режиме на Steam Deck и Steam Machine. Добавляйте профили с телефона по QR-коду.</p>
  <p>
    <a href="https://github.com/MrWaip/vpn-deck/releases/latest"><img src="https://img.shields.io/github/v/release/MrWaip/vpn-deck?style=flat-square&color=1a9fff" alt="Последний релиз"></a>
    <a href="https://github.com/MrWaip/vpn-deck/releases"><img src="https://img.shields.io/github/downloads/MrWaip/vpn-deck/total?style=flat-square&color=4ade80" alt="Скачивания"></a>
  </p>
  <p><a href="https://mrwaip.github.io/vpn-deck/ru/#install"><strong>Установить VPN Deck →</strong></a> · <a href="README.md">English</a></p>
  <img src="docs/media/demo.gif" alt="Демо VPN Deck: импорт по QR-коду, замер пинга VLESS-подписки и переключение в игровом режиме" width="760">
  <br><sub>Экран телефона показан в эмуляторе.</sub>
</div>

## Установка

Понадобятся [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader#installation) и свой VPN-профиль или подписка.

[Установка в игровом режиме](https://mrwaip.github.io/vpn-deck/ru/#decky) · [Скачать ZIP](https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip)

В режиме рабочего стола вставьте команду в **Konsole**. [Скрипт](https://github.com/MrWaip/vpn-deck/blob/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh) скачает последний релиз и перезапустит Decky.

```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh | bash
```

## Возможности

- Сравнивайте пинг серверов подписки и добавляйте быстрые серверы в избранное.
- Следите за внешним IP и скоростью соединения в меню Steam.
- Обновляйте плагин вручную или включите автообновление.

Поддерживаются AmneziaWG, WireGuard, VLESS (включая REALITY и подписки), Hysteria2 и конфигурации sing-box в формате JSON.

<details>
<summary><strong>Частые вопросы</strong></summary>

**Как передать профиль с телефона?**

Подключите оба устройства к одной доверенной сети Wi-Fi и отключите VPN. В **Decky → VPN Deck → Import via QR** откройте QR-код. Отсканируйте его телефоном, вставьте ссылку или выберите файл и нажмите **Send to device**. Временная страница работает по HTTP.

**Как выбрать быстрый сервер?**

Под названием подписки нажмите **Server → Ping servers → Pick fastest**, затем включите профиль.

**Сохранятся ли профили при обновлении?**

Да. Профили и настройки хранятся отдельно от плагина.

</details>

[Сообщить об ошибке](https://github.com/MrWaip/vpn-deck/issues) · [BSD-3-Clause](LICENSE) · У AmneziaWG и sing-box свои лицензии.
