#!/usr/bin/env bash
# One-line installer / updater for VPN Deck (Decky Loader plugin).
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/MrWaip/vpn-deck/main/install.sh | bash
set -euo pipefail

ZIP_URL="${VPN_DECK_ZIP_URL:-https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip}"

find_plugins_dir() {
    if [[ -n "${VPN_DECK_PLUGINS_DIR:-}" ]]; then
        echo "$VPN_DECK_PLUGINS_DIR"
        return
    fi
    for candidate in "$HOME/homebrew/plugins" "/home/deck/homebrew/plugins"; do
        if [[ -d "$candidate" ]]; then
            echo "$candidate"
            return
        fi
    done
    echo "$HOME/homebrew/plugins"
}

PLUGINS_DIR="$(find_plugins_dir)"
TARGET_DIR="${PLUGINS_DIR}/vpn-deck"

if [[ ! -d "$PLUGINS_DIR" ]]; then
    if [[ -z "${VPN_DECK_PLUGINS_DIR:-}" ]]; then
        echo "Error: Decky Loader does not appear to be installed (${PLUGINS_DIR} not found)." >&2
        echo "VPN Deck is a Decky Loader plugin. Install Decky Loader first:" >&2
        echo "  https://github.com/SteamDeckHomebrew/decky-loader#installation" >&2
        echo "Then re-run this command." >&2
        exit 1
    fi
fi

INSTALL_SUDO=""
RESTART_SUDO=""
if [[ "$(id -u)" -ne 0 ]] && command -v sudo >/dev/null 2>&1; then
    PARENT_DIR="$(dirname "$PLUGINS_DIR")"
    NEED_INSTALL_SUDO=0
    if [[ -d "$PLUGINS_DIR" ]]; then
        if [[ ! -w "$PLUGINS_DIR" ]]; then
            NEED_INSTALL_SUDO=1
        fi
    elif [[ ! -w "$PARENT_DIR" ]]; then
        NEED_INSTALL_SUDO=1
    fi
    if [[ -e "$TARGET_DIR" ]]; then
        if [[ ! -w "$TARGET_DIR" ]] || [[ -n "$(find "$TARGET_DIR" ! -writable -print -quit 2>/dev/null || true)" ]]; then
            NEED_INSTALL_SUDO=1
        fi
    fi

    NEED_RESTART_SUDO=0
    if [[ -z "${VPN_DECK_SKIP_RESTART:-}" ]] && command -v systemctl >/dev/null 2>&1; then
        NEED_RESTART_SUDO=1
    fi

    if [[ "$NEED_INSTALL_SUDO" -eq 1 ]]; then
        INSTALL_SUDO="sudo"
    fi
    if [[ "$NEED_RESTART_SUDO" -eq 1 ]]; then
        RESTART_SUDO="sudo"
    fi

    if [[ -n "$INSTALL_SUDO" || -n "$RESTART_SUDO" ]]; then
        if ! sudo -n true 2>/dev/null; then
            echo "==> Administrator password (sudo) is required to install and restart Decky Loader."
            echo "    If no password is set on Steam Deck yet, run 'passwd' first."
            # Read password from /dev/tty so `curl ... | bash` does not consume script stdin.
            if [[ -r /dev/tty ]]; then
                sudo -v </dev/tty
            else
                sudo -v
            fi
        fi
    fi
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "==> Downloading VPN Deck..."
curl -fsSL --max-time 120 -o "$WORK_DIR/vpn-deck.zip" -- "$ZIP_URL"

echo "==> Extracting and validating archive..."
mkdir -p "$WORK_DIR/extracted"
if command -v unzip >/dev/null 2>&1; then
    unzip -q "$WORK_DIR/vpn-deck.zip" -d "$WORK_DIR/extracted"
else
    python3 -m zipfile -e "$WORK_DIR/vpn-deck.zip" "$WORK_DIR/extracted"
fi

SRC_DIR="$WORK_DIR/extracted"
if [[ -f "$WORK_DIR/extracted/vpn-deck/plugin.json" ]]; then
    SRC_DIR="$WORK_DIR/extracted/vpn-deck"
fi

if [[ ! -f "$SRC_DIR/plugin.json" || ! -f "$SRC_DIR/main.py" ]]; then
    echo "Error: plugin.json or main.py missing from archive" >&2
    exit 1
fi

echo "==> Installing to ${TARGET_DIR}..."
$INSTALL_SUDO mkdir -p "$PLUGINS_DIR"

NEW_DIR="${TARGET_DIR}.new.$$"
BAK_DIR="${TARGET_DIR}.bak.$$"
$INSTALL_SUDO rm -rf "$NEW_DIR" "$BAK_DIR"
$INSTALL_SUDO cp -r "$SRC_DIR" "$NEW_DIR"
if [[ -d "$NEW_DIR/bin" ]]; then
    $INSTALL_SUDO chmod +x "$NEW_DIR"/bin/*
fi

if [[ -e "$TARGET_DIR" ]]; then
    $INSTALL_SUDO mv "$TARGET_DIR" "$BAK_DIR"
fi
if ! $INSTALL_SUDO mv "$NEW_DIR" "$TARGET_DIR"; then
    if [[ -e "$BAK_DIR" && ! -e "$TARGET_DIR" ]]; then
        $INSTALL_SUDO mv "$BAK_DIR" "$TARGET_DIR" || true
    fi
    $INSTALL_SUDO rm -rf "$NEW_DIR" || true
    echo "Error: failed to install plugin into ${TARGET_DIR}" >&2
    exit 1
fi
$INSTALL_SUDO rm -rf "$BAK_DIR"

if [[ -z "${VPN_DECK_SKIP_RESTART:-}" ]] && command -v systemctl >/dev/null 2>&1; then
    echo "==> Restarting Decky Loader..."
    if ! $RESTART_SUDO systemctl restart plugin_loader; then
        echo "Warning: could not restart plugin_loader automatically. Please restart Decky Loader or reboot." >&2
    fi
fi

echo "==> Done! Open Decky Loader -> VPN Deck."
