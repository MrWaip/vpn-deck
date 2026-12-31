<div align="center">
  <img src="assets/logo.png" alt="VPN Deck — Steam Deck VPN plugin" width="88" height="88">
  <h1>VPN Deck</h1>
  <p><strong>Scan QR. Pick the fastest server. Flip the toggle.</strong></p>
  <p>
    Decky Loader VPN plugin for <strong>Steam Deck</strong>, <strong>Steam Machine</strong>, and any <strong>SteamOS</strong>.<br>
    <strong>AmneziaWG</strong>, <strong>VLESS (REALITY)</strong>, <strong>Hysteria2</strong>, <strong>subscriptions</strong> with server ping, <strong>WireGuard</strong>, and <strong>sing-box</strong> — QR import from phone and one-command install.
  </p>
  <p>
    <a href="https://github.com/MrWaip/vpn-deck/releases/latest"><img src="https://img.shields.io/github/v/release/MrWaip/vpn-deck?style=flat-square&color=1a9fff" alt="Latest release"></a>
    <a href="https://github.com/MrWaip/vpn-deck/releases"><img src="https://img.shields.io/github/downloads/MrWaip/vpn-deck/total?style=flat-square&color=4ade80" alt="Downloads"></a>
    <a href="https://github.com/MrWaip/vpn-deck/stargazers"><img src="https://img.shields.io/github/stars/MrWaip/vpn-deck?style=flat-square&color=fbbf24" alt="GitHub stars"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/MrWaip/vpn-deck?style=flat-square" alt="BSD-3-Clause License"></a>
  </p>
  <p>
    <a href="#install"><strong>Install</strong></a>
    · <a href="#features">Features</a>
    · <a href="#quick-start">Quick start</a>
    · <a href="#faq">FAQ</a>
    · <a href="README.ru.md"><strong>Русский</strong></a>
  </p>
  <p>QR import and connection on a test network · <a href="docs/media/demo.mp4">Steam Deck OLED</a> · <a href="docs/media/machine.mp4">Steam Machine</a> · <a href="docs/media/phone.mp4">Mobile form</a></p>
  <img src="docs/media/demo.gif" alt="VPN Deck demo: QR code config import, VLESS subscription latency ping, and Gaming Mode toggle" width="760">
</div>

QR scanning and the mobile form are shown in an emulator. Uncut recordings · [Steam Deck OLED](docs/media/deck-uncut.mp4) · [Steam Machine](docs/media/machine-uncut.mp4)

## Features

> This page describes the development branch. Both installers fetch the latest public release. Version 3.1.0 uses manual import. QR import, latency tests and Hysteria2 are shown in preview.

- **QR Code & Short LAN Link Import** — scan a QR code from your phone (iOS / Android) or open a short local URL on your PC to send `vless://`, AmneziaVPN `vpn://`, v2ray subscription URLs, `.conf`, or sing-box `.json` over local Wi-Fi. No typing long keys on a gamepad.
- **VLESS Subscription Latency Ping & Sorting** — measures real end-to-end VLESS / REALITY tunnel latency on demand (not just TCP port open), marks unreachable nodes at the bottom, sorts fastest servers to the top with clear labels, supports **⚡ Pick fastest**, **★ Favorites**, and remembers your last check across reboots.
- **1-Click & Optional Auto-Updates** — checks GitHub Releases inside Gaming Mode, downloads before disconnecting VPN, preserves all configs & settings, and supports optional startup auto-update in Settings.
- **Supported Protocols** — VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), Hysteria2 (`hy2://` / `hysteria2://` with salamander obfs & port hopping), v2ray / Xray subscriptions (3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN), AmneziaWG (`.conf` & AmneziaVPN `vpn://` AWG/WG), WireGuard (`.conf`), and custom `sing-box` JSON configs.
- **Resilient on SteamOS** — automatic reconnection after sleep, Wi-Fi/hotspot switching, router changes, and SteamOS updates (auto-repairs `/etc` AWG symlinks).
- **Live Status & Connectivity Diagnostics** — exit country & IP, live RX/TX speed, and quick reachability checks for Steam, YouTube, Discord, Twitch, and Cloudflare.

## Install

Open Quick Access (**···** on Deck) and look for the plug icon. If it’s missing, [install Decky Loader first](https://github.com/SteamDeckHomebrew/decky-loader#installation).

### Desktop Mode

1. Open the **Steam** menu on the Deck or controller. Choose **Power → Switch to Desktop**.
2. On the console, open [the installation page](https://mrwaip.github.io/vpn-deck/#install) in a browser and click **Copy command**. If you already have this README open on the console, use the copy icon on the code block below instead. No typing required. The [installer](https://github.com/MrWaip/vpn-deck/blob/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh) downloads the latest release and restarts Decky.

```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/85967655034a901837fc01ae2d529a6e4d7193a1/install.sh | bash
```

3. In the bottom-left menu, search for **Konsole**. On Deck, wait for Steam to start, focus the search field and press **Steam + X** for the keyboard.
4. Right-click inside Konsole (left trigger on Deck) → **Paste**, or press **Ctrl + Shift + V**, then **Enter**.
5. If asked, enter your **local SteamOS password**. Typing is hidden. To set a password first, run `passwd`, enter the new password twice and repeat the install command. Keep your Steam account password private.
6. After **Done!**, double-click **Return to Gaming Mode**. Open Quick Access → Decky → **vpn-deck**. If Decky failed to restart, reboot SteamOS.

[Watch the installation from copying the command to completion on Steam Machine](docs/media/install-demo.mp4) · Isolated install from a local copy of the release ZIP with Decky restart disabled.

![Open Konsole, paste the command and wait for Done](docs/media/install-demo.gif)

### Gaming Mode

1. Go to Quick Access → **Decky → ⚙ → General**. Scroll down and enable **Developer mode** in Decky.
2. Under **Developer → Install Plugin from URL**, paste the following address.


```
https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

3. Press **Install** and read the third-party warning. If you trust the source, press **Continue** and confirm the installation. Open Decky → **vpn-deck**.

[Watch the steps through the confirmation screen on Steam Deck OLED](docs/media/decky.mp4).

If you cannot paste a link, [download the ZIP](https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip) to Downloads in Desktop Mode. Back in the Developer tab, choose **Browse** next to ZIP and select the archive without extracting it.

## Quick start

In **3.1.0** choose **Импортировать конфиг**, paste a link or select a file, then turn on the profile. For the preview build, use these steps on a trusted network. The mobile form uses local HTTP.

1. Open Quick Access Menu (`···`) → Decky → **VPN Deck**.
2. Click **Import via QR** *(works on the same local Wi-Fi network without VPN enabled)*:
   - Scan the QR code with your phone or open the short link on your PC.
   - Paste a link (`vless://`, subscription `https://...`, AmneziaVPN `vpn://`) or pick a file (`.conf`, `.txt`, `.json`).
   - Click **Send to device** — the config appears immediately on your device.
3. For a **VLESS subscription**, open **Server** → **Ping servers** → click **⚡ Pick fastest** (or pin favorite servers with ★).
4. Flip the toggle next to your config.

> **Tip (AmneziaWG):** If the tunnel connects but pages don't load, keep **MTU 1280** enabled during import.

## Compatibility

- **Compatible panels & clients:** 3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN, Nekoray, AmneziaVPN (AWG/WG), standard WireGuard servers.
- **Devices & OS:** Steam Deck (LCD & OLED) and SteamOS; also compatible with Steam Machine, Bazzite, ChimeraOS, and other x86_64 Linux setups running Decky Loader.

## FAQ

**Does QR import send my VPN keys through any external server?**
No. The plugin starts a temporary local HTTP server bound to your LAN IP only while the QR screen is open, protected by a random token. Traffic never leaves your local Wi-Fi network.

**Why does QR import say "local Wi-Fi without VPN"?**
If a full-tunnel VPN is active on your phone or Steam Deck, local LAN addresses (`192.168.x.x`) may be routed into the tunnel instead of your router. The QR screen detects an active VPN and offers a 1-click button to turn it off.

**Will my configs disappear after a SteamOS update or plugin update?**
No. Configs and settings are stored outside the plugin directory and outside `/etc`, and AWG symlinks are automatically repaired on startup.

**How does VLESS subscription pinging work?**
It spins up a temporary local `sing-box` instance (no TUN / no routing changes) and measures real end-to-end HTTP 204 round-trip latency through each VLESS server in parallel, catching both dead ports and broken UUID / REALITY configs.

## Disclaimer

**Limitation of liability:** this plugin is a technical tool for managing network configurations (AmneziaWG, WireGuard, VLESS, sing-box). Use it at your own risk. You are solely responsible for compliance with the laws of your country or region. The developer does not encourage any violation of laws and is not responsible for how or why the plugin is used.

Built as a hobby project in spare time. If you encounter an issue, open a detailed report on [GitHub Issues](https://github.com/MrWaip/vpn-deck/issues) with steps to reproduce, plugin version, and SteamOS version.

<sub>BSD-3-Clause · AmneziaWG and sing-box are bundled under their respective licenses.</sub>
