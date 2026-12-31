<div align="center">
  <img src="assets/logo.png" alt="VPN Deck — Steam Deck VPN plugin" width="88" height="88">
  <h1>VPN Deck</h1>
  <p><strong>Scan QR. Pick fastest server. Flip the toggle.</strong></p>
  <p>
    Decky Loader VPN plugin for <strong>Steam Deck</strong>, <strong>SteamOS</strong>, <strong>Steam Machine</strong> &amp; <strong>Bazzite</strong>.<br>
    <strong>VLESS (REALITY)</strong>, <strong>v2ray / Xray subscriptions</strong> with real speed ping, <strong>AmneziaWG</strong>, <strong>WireGuard</strong> &amp; <strong>sing-box</strong> — right inside Gaming Mode.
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
  <img src="assets/demo.gif" alt="VPN Deck demo: QR code config import, VLESS subscription speed ping and Gaming Mode toggle" width="760">
</div>

## Features

- **QR Code & Short LAN Link Import** — scan a QR code from your phone (iOS / Android) or open a short local URL on your PC to send `vless://`, `vpn://`, v2ray subscription URLs, `.conf`, or sing-box `.json` directly to Steam Deck / Steam Machine over local Wi-Fi. No typing long links on a gamepad.
- **VLESS Subscription Speed Ping & Sorting** — tests real end-to-end VLESS / REALITY tunnel latency (not just TCP port open), filters out broken nodes, sorts fastest servers to the top with clear speed labels, supports **⚡ Pick fastest**, **★ Favorites**, and remembers results across reboots.
- **Built-in Updates & Auto-Update** — 1-click in-app updates directly from GitHub Releases (downloads before disconnecting VPN, preserves all configs & settings) plus an optional startup auto-update toggle.
- **Full & Split Tunneling** — AmneziaWG (`vpn://` & `.conf`), WireGuard (`.conf`), VLESS (REALITY / TLS / WS / gRPC / HTTPUpgrade), v2ray / Xray subscriptions (3x-ui, Marzban, Remnawave, Hiddify, v2rayN), and custom `sing-box` JSON configs.
- **Resilient on SteamOS** — automatic reconnection after sleep, Wi-Fi/hotspot switching, router changes, and SteamOS updates (auto-repairs `/etc` symlinks).
- **Live Status & Connectivity Diagnostics** — exit country & IP, live RX/TX speed, and instant reachability checks for Steam, YouTube, Discord, Twitch, and Cloudflare.

## Install

Requires [Decky Loader](https://decky.xyz/). Pick whichever method is easiest:

### Option 1: One-line command (Desktop Mode Konsole / SSH — fastest)
```bash
curl -fsSL https://mrwaip.github.io/vpn-deck/install.sh | bash
```
*(Or via raw GitHub: `curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/main/install.sh | bash`)*

### Option 2: Directly in Gaming Mode (Decky Developer Mode)
1. Decky Loader → Settings → **General** → enable **Developer mode**.
2. **Developer** → **Install Plugin from URL** → enter:
```
https://github.com/mrwaip/vpn-deck/releases/latest/download/vpn-deck.zip
```

### Option 3: Desktop shortcut (2 clicks)
Download **[VPN-Deck-Installer.desktop](https://github.com/MrWaip/vpn-deck/releases/latest/download/VPN-Deck-Installer.desktop)** in Desktop Mode and double-click it (runs the same `install.sh` script in Konsole).

Once installed, future updates happen in **1 click inside the plugin** (or automatically on boot if enabled in Settings).

## Quick start

1. Open Quick Access Menu (`···`) → Decky → **VPN Deck**.
2. Click **Import via QR** (works on the same local Wi-Fi network without VPN enabled):
   - Scan the QR code with your phone or open the short link on your PC.
   - Paste a link (`vless://`, subscription `https://...`, AmneziaVPN `vpn://`) or pick a file (`.conf`, `.txt`, `.json`).
   - Click **Send** — the config appears immediately on your device.
3. For a **VLESS subscription**, open **Server** → **Ping** → click **⚡ Pick fastest** (or pin favorite servers with ★).
4. Flip the toggle next to your config.

> **Tip (AmneziaWG):** If the tunnel connects but pages don't load, keep **MTU 1280** enabled during import.

## Supported Protocols & Devices

- **Protocols:** VLESS (REALITY, TLS, TCP, WebSocket, gRPC, HTTPUpgrade), v2ray / Xray subscriptions, AmneziaWG (AWG), AmneziaVPN `vpn://`, WireGuard `.conf`, custom `sing-box` JSON.
- **Compatible panels & apps:** AmneziaVPN, 3x-ui, Marzban, Remnawave, Hiddify, v2rayN, Nekoray, standard WireGuard servers.
- **Devices & OS:** Steam Deck (LCD & OLED), SteamOS, Steam Machine, Bazzite, ChimeraOS (any x86_64 Linux running Decky Loader).

## FAQ

**Does QR import send my VPN keys through any external server?**
No. The plugin starts a temporary local HTTP server on your Steam Deck / Steam Machine only while the QR screen is open, protected by a random token. Traffic never leaves your local Wi-Fi network.

**Why does QR import say "local Wi-Fi without VPN"?**
If a full-tunnel VPN is active on your phone or Steam Deck, local LAN addresses (`192.168.x.x`) may be routed into the tunnel instead of your router. The QR screen detects an active VPN and offers a 1-click **Turn off VPN** button.

**Will my configs disappear after a SteamOS update or plugin update?**
No. Configs and settings are stored outside the plugin directory and outside `/etc`, and AWG symlinks are automatically repaired on startup.

**How does VLESS subscription pinging work?**
It spins up a temporary local `sing-box` instance (no TUN / no routing changes) and measures real end-to-end HTTP 204 round-trip latency through each VLESS server in parallel, catching both dead ports and broken UUID / REALITY configs.

## Disclaimer

**Limitation of liability:** this plugin is a technical tool for managing network configurations (AmneziaWG, WireGuard, VLESS, sing-box). Use it at your own risk. You are solely responsible for compliance with the laws of your country or region. The developer does not encourage any violation of laws and is not responsible for how or why the plugin is used.

Developed in spare time on enthusiasm. If you encounter an issue, open a detailed report on [GitHub Issues](https://github.com/MrWaip/vpn-deck/issues) with steps to reproduce, plugin version, and SteamOS version.

<sub>BSD-3-Clause · AmneziaWG and sing-box are bundled under their respective licenses.</sub>
