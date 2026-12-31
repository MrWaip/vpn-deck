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
  <img src="assets/demo.gif" alt="VPN Deck demo: QR code config import, VLESS subscription latency ping, and Gaming Mode toggle" width="760">
</div>

## Features

- **QR Code & Short LAN Link Import** — scan a QR code from your phone (iOS / Android) or open a short local URL on your PC to send `vless://`, AmneziaVPN `vpn://`, v2ray subscription URLs, `.conf`, or sing-box `.json` over local Wi-Fi. No typing long keys on a gamepad.
- **VLESS Subscription Latency Ping & Sorting** — measures real end-to-end VLESS / REALITY tunnel latency on demand (not just TCP port open), marks unreachable nodes at the bottom, sorts fastest servers to the top with clear labels, supports **⚡ Pick fastest**, **★ Favorites**, and remembers your last check across reboots.
- **1-Click & Optional Auto-Updates** — checks GitHub Releases inside Gaming Mode, downloads before disconnecting VPN, preserves all configs & settings, and supports optional startup auto-update in Settings.
- **Supported Protocols** — VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), Hysteria2 (`hy2://` / `hysteria2://` with salamander obfs & port hopping), v2ray / Xray subscriptions (3x-ui, Marzban, Marzneshin, Remnawave, Hiddify, v2rayN), AmneziaWG (`.conf` & AmneziaVPN `vpn://` AWG/WG), WireGuard (`.conf`), and custom `sing-box` JSON configs.
- **Resilient on SteamOS** — automatic reconnection after sleep, Wi-Fi/hotspot switching, router changes, and SteamOS updates (auto-repairs `/etc` AWG symlinks).
- **Live Status & Connectivity Diagnostics** — exit country & IP, live RX/TX speed, and quick reachability checks for Steam, YouTube, Discord, Twitch, and Cloudflare.

## Install

> **Don't have Decky Loader yet?** Install it first from [GitHub](https://github.com/SteamDeckHomebrew/decky-loader#installation) — it lets plugins run inside Steam Gaming Mode.

### Option 1: One command in Desktop Mode (fastest)
1. Press the **STEAM** button → **Power** → **Switch to Desktop**.
2. Open the bottom-left menu → **System** → **Konsole** (terminal).
3. Paste this command and press **Enter**:
```bash
curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/main/install.sh | bash
```
4. Enter your Steam Deck password if asked *(if you never set one, run `passwd` first)*.
5. Double-click **Return to Gaming Mode** on the desktop. Find **VPN Deck** under `···` → **Decky (plug icon)**.

<p align="center">
  <img src="assets/install-demo.gif" alt="VPN Deck 1-command installation walkthrough on Steam Deck" width="760">
</p>

### Option 2: No terminal — directly in Gaming Mode
1. Press the **`···`** button on your Steam Deck → **Decky (plug icon)** → **Settings (gear icon)**.
2. Open **General** → enable **Developer mode**.
3. Open **Developer** → **Install Plugin from URL**.
4. Paste this URL and click **Install**:
```
https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

Once installed, future updates work in **1 click inside the plugin** (or automatically on boot if enabled in Settings).

## Quick start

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
