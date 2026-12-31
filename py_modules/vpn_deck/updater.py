"""In-app plugin updater: checks GitHub Releases, validates zip, swaps atomically.

Downloads the release archive *before* stopping any active VPN tunnel so users
whose GitHub access relies on the VPN don't lose connectivity mid-update.
User configs (~/.local/share/vpn-deck) and Decky settings live outside
DECKY_PLUGIN_DIR and are never touched.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import zipfile
from typing import Callable, List, Optional, Tuple

import decky

from . import defaults
from .models import Json
from .runner import CommandRunner

REQUIRED_FILES = ("plugin.json", "main.py", "dist/index.js", "bin/awg-quick")
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")


def parse_version(raw: str) -> Optional[Tuple[int, int, int]]:
    match = VERSION_RE.match(raw.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_newer(latest: str, current: str) -> bool:
    lat = parse_version(latest)
    cur = parse_version(current)
    if lat is None or cur is None:
        return False
    return lat > cur


def read_current_version(plugin_dir: str) -> str:
    pkg_path = os.path.join(plugin_dir, "package.json")
    try:
        with open(pkg_path) as f:
            data = json.load(f)
        ver = data.get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    except (OSError, ValueError):
        pass
    return "0.0.0"


def _common_root_prefix(names: List[str]) -> str:
    """If every archive entry lives under one top-level folder (e.g. `vpn-deck/`),
    return that prefix so we unwrap directly into the target plugin dir."""
    top_dirs = set()
    for name in names:
        clean = name.lstrip("/")
        if not clean or clean.startswith("__MACOSX/"):
            continue
        parts = clean.split("/", 1)
        if len(parts) < 2:
            return ""
        top_dirs.add(parts[0])
    if len(top_dirs) == 1:
        return next(iter(top_dirs)) + "/"
    return ""


def extract_validated_zip(zip_path: str, staging_dir: str) -> None:
    """Unpacks a plugin zip into `staging_dir` after zip-slip and structure checks."""
    os.makedirs(staging_dir, exist_ok=True)
    real_staging = os.path.realpath(staging_dir)

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as e:
        raise ValueError(f"Повреждённый ZIP-архив: {e}")

    with zf:
        infos = zf.infolist()
        if not infos:
            raise ValueError("ZIP-архив пустой")

        prefix = _common_root_prefix([i.filename for i in infos])
        extracted_rel: set[str] = set()

        for info in infos:
            raw_name = info.filename
            if not raw_name or raw_name.startswith("__MACOSX/"):
                continue
            if raw_name.startswith("/") or "\\" in raw_name:
                raise ValueError(f"Небезопасный путь в архиве: {raw_name}")
            if ".." in raw_name.split("/"):
                raise ValueError(f"Небезопасный путь в архиве: {raw_name}")

            rel = raw_name[len(prefix):] if prefix and raw_name.startswith(prefix) else raw_name
            rel = rel.lstrip("/")
            if not rel:
                continue
            if ".." in rel.split("/"):
                raise ValueError(f"Небезопасный путь в архиве: {raw_name}")

            dest = os.path.realpath(os.path.join(real_staging, rel))
            if dest != real_staging and not dest.startswith(real_staging + os.sep):
                raise ValueError(f"Небезопасный путь в архиве: {raw_name}")

            if info.is_dir() or rel.endswith("/"):
                os.makedirs(dest, exist_ok=True)
                continue

            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(info, "r") as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted_rel.add(rel)

            # Preserve executable bit from zip metadata or for bundled binaries.
            unix_mode = info.external_attr >> 16
            if rel.startswith("bin/") or (unix_mode & 0o111):
                os.chmod(dest, 0o755)
            else:
                os.chmod(dest, 0o644)

    missing = [req for req in REQUIRED_FILES if req not in extracted_rel]
    if missing:
        raise ValueError(f"В архиве отсутствуют обязательные файлы: {', '.join(missing)}")

    # Verify plugin.json and package.json parse as JSON objects.
    for meta in ("plugin.json", "package.json"):
        meta_path = os.path.join(real_staging, meta)
        if os.path.isfile(meta_path):
            try:
                with open(meta_path) as f:
                    obj = json.load(f)
                if not isinstance(obj, dict):
                    raise ValueError(f"{meta} должен быть JSON-объектом")
            except ValueError as e:
                raise ValueError(f"Некорректный {meta}: {e}")


def replace_plugin_dir(staging_dir: str, target_dir: str) -> None:
    """Replaces `target_dir` with `staging_dir`, rolling back on failure."""
    parent = os.path.dirname(os.path.abspath(target_dir))
    backup_dir = os.path.join(parent, f".{os.path.basename(target_dir)}.bak.{int(time.time())}")
    moved_old = False
    try:
        if os.path.exists(target_dir):
            os.rename(target_dir, backup_dir)
            moved_old = True
        try:
            os.rename(staging_dir, target_dir)
        except OSError:
            shutil.copytree(staging_dir, target_dir)
            shutil.rmtree(staging_dir, ignore_errors=True)
    except Exception:
        if moved_old and os.path.exists(backup_dir) and not os.path.exists(target_dir):
            try:
                os.rename(backup_dir, target_dir)
            except OSError as rollback_err:
                decky.logger.error(f"Rollback failed: {rollback_err}")
        raise
    else:
        if moved_old and os.path.exists(backup_dir):
            shutil.rmtree(backup_dir, ignore_errors=True)


def _ensure_bin_executable(plugin_dir: str) -> None:
    bin_dir = os.path.join(plugin_dir, "bin")
    if not os.path.isdir(bin_dir):
        return
    for name in os.listdir(bin_dir):
        full = os.path.join(bin_dir, name)
        if os.path.isfile(full):
            cur = os.stat(full).st_mode
            os.chmod(full, cur | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class PluginUpdater:
    def __init__(
        self,
        runner: CommandRunner,
        plugin_dir: Optional[str] = None,
        releases_api_url: str = defaults.UPDATE_RELEASES_API_URL,
        restart_fn: Optional[Callable[[], None]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.runner = runner
        self.plugin_dir = plugin_dir or getattr(decky, "DECKY_PLUGIN_DIR", os.getcwd())
        self.releases_api_url = releases_api_url
        self.restart_fn = restart_fn or self._default_restart
        self.clock = clock
        self._lock = threading.Lock()
        self._cached: Optional[Json] = None
        self._cached_at: float = 0.0

    def _default_restart(self) -> None:
        def _delayed() -> None:
            time.sleep(1.0)
            self.runner.run(["systemctl", "restart", "plugin_loader"], timeout=30)

        threading.Thread(target=_delayed, name="vpn-deck-restart", daemon=True).start()

    def current_version(self) -> str:
        return read_current_version(self.plugin_dir)

    def check(self, force: bool = False) -> Json:
        now = self.clock()
        with self._lock:
            if not force and self._cached is not None and (now - self._cached_at) < defaults.UPDATE_CHECK_TTL_SEC:
                return dict(self._cached)

        current = self.current_version()
        r = self.runner.run(
            [
                "curl",
                "-sSfL",
                "--max-time",
                "15",
                "-H",
                "Accept: application/vnd.github+json",
                "-A",
                f"vpn-deck/{current}",
                self.releases_api_url,
            ],
            timeout=20,
        )
        if not r.ok:
            return {
                "success": False,
                "error": r.stderr.strip() or f"Не удалось проверить обновления (curl rc={r.returncode})",
                "current_version": current,
                "latest_version": None,
                "update_available": False,
                "download_url": None,
                "release_url": None,
                "notes": "",
                "checked_at": now,
            }

        try:
            release = json.loads(r.stdout)
        except ValueError as e:
            return {
                "success": False,
                "error": f"Некорректный ответ GitHub API: {e}",
                "current_version": current,
                "latest_version": None,
                "update_available": False,
                "download_url": None,
                "release_url": None,
                "notes": "",
                "checked_at": now,
            }

        tag = str(release.get("tag_name") or "").strip()
        latest = tag.lstrip("v") if tag else None
        download_url: Optional[str] = None
        assets = release.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if not isinstance(asset, dict):
                    continue
                if asset.get("name") == "vpn-deck.zip" and isinstance(asset.get("browser_download_url"), str):
                    download_url = asset["browser_download_url"]
                    break

        update_available = bool(latest and download_url and is_newer(latest, current))
        notes = str(release.get("body") or "").strip()
        if len(notes) > 600:
            notes = notes[:600].rstrip() + "…"

        payload: Json = {
            "success": True,
            "error": None,
            "current_version": current,
            "latest_version": latest,
            "update_available": update_available,
            "download_url": download_url,
            "release_url": str(release.get("html_url") or "") or None,
            "notes": notes,
            "checked_at": now,
        }
        with self._lock:
            self._cached = dict(payload)
            self._cached_at = now
        return payload

    def install(
        self,
        download_url: Optional[str] = None,
        stop_vpn_fn: Optional[Callable[[], None]] = None,
    ) -> Json:
        target_version: Optional[str] = None
        url = download_url
        if not url:
            info = self.check(force=True)
            if not info["success"]:
                return {"success": False, "error": info["error"], "version": None, "restarting": False}
            if not info["update_available"] or not info["download_url"]:
                return {
                    "success": False,
                    "error": "Обновление не требуется — уже установлена последняя версия",
                    "version": info["current_version"],
                    "restarting": False,
                }
            url = str(info["download_url"])
            target_version = str(info["latest_version"]) if info["latest_version"] else None

        parent = os.path.dirname(os.path.abspath(self.plugin_dir))
        work_root = tempfile.mkdtemp(prefix=".vpn-deck-update-", dir=parent if os.access(parent, os.W_OK) else None)
        zip_path = os.path.join(work_root, "vpn-deck.zip")
        staging_dir = os.path.join(work_root, "unpacked")
        try:
            dl = self.runner.run(
                [
                    "curl",
                    "-sSfL",
                    "--max-time",
                    "120",
                    "--max-filesize",
                    str(defaults.UPDATE_MAX_ZIP_BYTES),
                    "-o",
                    zip_path,
                    url,
                ],
                timeout=130,
            )
            if not dl.ok:
                return {
                    "success": False,
                    "error": dl.stderr.strip() or f"Не удалось скачать архив (curl rc={dl.returncode})",
                    "version": target_version,
                    "restarting": False,
                }

            try:
                extract_validated_zip(zip_path, staging_dir)
            except ValueError as e:
                return {"success": False, "error": str(e), "version": target_version, "restarting": False}

            installed_version = read_current_version(staging_dir) or target_version

            # Archive is downloaded and verified; now stop active VPN cleanly before swapping binaries.
            if stop_vpn_fn is not None:
                stop_vpn_fn()

            replace_plugin_dir(staging_dir, self.plugin_dir)
            _ensure_bin_executable(self.plugin_dir)

            with self._lock:
                self._cached = None
                self._cached_at = 0.0

            decky.logger.info(f"Updated vpn-deck to {installed_version}, restarting plugin_loader")
            self.restart_fn()
            return {
                "success": True,
                "error": None,
                "version": installed_version,
                "restarting": True,
            }
        finally:
            shutil.rmtree(work_root, ignore_errors=True)
