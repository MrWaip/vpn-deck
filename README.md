> **Disclaimer. The author does not recommend using VPN Deck, any VPN service or any other tool mentioned here, and does not encourage breaking the law.**
>
> VPN Deck is a technical tool for managing network configurations. Descriptions, instructions and demos are provided for informational purposes only. You use the plugin at your own risk and are responsible for complying with the laws of your country or region. The author assumes no responsibility for how or why you use the plugin.

<div align="center">
  <a href="https://mrwaip.github.io/vpn-deck/"><img src="docs/media/mark.svg" alt="VPN Deck — Steam Deck VPN plugin" width="88" height="88"></a>
  <h1>VPN Deck</h1>
  <p>Control your VPN from the Steam menu on Steam Deck and Steam Machine. Scan a QR code to add profiles from your phone.</p>
  <p>
    <a href="https://github.com/MrWaip/vpn-deck/releases/latest"><img src="https://img.shields.io/github/v/release/MrWaip/vpn-deck?style=flat-square&color=1a9fff" alt="Latest release"></a>
    <a href="https://github.com/MrWaip/vpn-deck/releases"><img src="https://img.shields.io/github/downloads/MrWaip/vpn-deck/total?style=flat-square&color=4ade80" alt="Downloads"></a>
  </p>
  <p><a href="https://mrwaip.github.io/vpn-deck/#install"><strong>Install VPN Deck →</strong></a> · <a href="README.ru.md">Русский</a></p>
  <img src="docs/media/demo.gif" alt="VPN Deck demo: QR code config import, VLESS subscription latency ping, and Gaming Mode toggle" width="760">
  <br><sub>The phone screen is shown in an emulator.</sub>
</div>

## Install

You’ll need [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader#installation) and your own VPN profile or subscription.

[Install in Gaming Mode](https://mrwaip.github.io/vpn-deck/#decky) · [Download ZIP](https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip)

In Desktop Mode, paste this command into **Konsole** on your device. The [installer](https://github.com/MrWaip/vpn-deck/blob/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh) downloads the latest release and restarts Decky.

```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh | bash
```

## Features

- Check server latency, pick the fastest server in a subscription and pin favorites.
- See your exit IP and transfer speeds in Steam.
- Update the plugin manually or enable automatic updates.

VPN Deck supports AmneziaWG, WireGuard, VLESS (including REALITY and subscriptions), Hysteria2 and sing-box JSON configurations.

<details>
<summary><strong>FAQ</strong></summary>

**How do I send a profile from my phone?**

Connect both devices to the same trusted Wi-Fi network and turn off your VPN. Open **Decky → VPN Deck → Import via QR**. Scan the code with your phone, paste a link or select a file, then tap **Send to device**. The temporary page uses HTTP.

**How do I find the fastest server?**

Under your subscription, select **Server → Ping servers → Pick fastest**, then switch on the profile.

**Will I keep my profiles after an update?**

Yes. VPN Deck stores profiles and settings separately from the plugin.

</details>

[Report a bug](https://github.com/MrWaip/vpn-deck/issues) · [BSD-3-Clause](LICENSE) · AmneziaWG and sing-box retain their own licenses.
