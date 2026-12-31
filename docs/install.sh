#!/usr/bin/env bash
# One-line installer / updater for VPN Deck (Decky Loader plugin).
# Usage:
#   curl -fsSL https://mrwaip.github.io/vpn-deck/install.sh | bash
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

SUDO=""
if [[ "$(id -u)" -ne 0 ]] && [[ ! -w "$PLUGINS_DIR" || ( -e "$TARGET_DIR" && ! -w "$TARGET_DIR" ) ]]; then
    if command -v sudo >/dev/null 2>&1; then
        SUDO="sudo"
        if ! sudo -n true 2>/dev/null; then
            echo "==> Для установки в ${PLUGINS_DIR} нужен пароль администратора (sudo)."
            echo "    Если пароль ещё не задан на Steam Deck — выполните сначала: passwd"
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

echo "==> Скачивание VPN Deck..."
curl -fsSL --max-time 120 -o "$WORK_DIR/vpn-deck.zip" "$ZIP_URL"

echo "==> Распаковка и проверка архива..."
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
    echo "Ошибка: в архиве не найдены plugin.json / main.py" >&2
    exit 1
fi

echo "==> Установка в ${TARGET_DIR}..."
$SUDO mkdir -p "$PLUGINS_DIR"
$SUDO rm -rf "$TARGET_DIR"
$SUDO cp -r "$SRC_DIR" "$TARGET_DIR"
if [[ -d "$TARGET_DIR/bin" ]]; then
    $SUDO chmod +x "$TARGET_DIR"/bin/*
fi

if [[ -z "${VPN_DECK_SKIP_RESTART:-}" ]] && command -v systemctl >/dev/null 2>&1; then
    echo "==> Перезапуск Decky Loader..."
    $SUDO systemctl restart plugin_loader || true
fi

echo "==> Готово! Откройте Decky Loader -> VPN Deck."
