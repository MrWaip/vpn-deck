import asyncio
import functools
import os
import threading
import time
import traceback as _traceback
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

from vpn_deck import (
    USER_EDITABLE,
    AwgBackend,
    BinaryManager,
    CommandRunner,
    ConfigImportError,
    ConfigKind,
    ConfigManager,
    Json,
    LanImportServer,
    OpResult,
    Server,
    StoredConfig,
    SubscriptionConfig,
    Diagnostics,
    NetworkWatcher,
    PluginUpdater,
    ServiceManager,
    Settings,
    SingBoxBackend,
    SingBoxManager,
    StatusProbe,
    SubprocessRunner,
    TunnelController,
    is_online,
    check_import_text,
    plan_import,
    read_import_file,
    read_routes,
    restore_last_active,
    curl_fetcher,
    fastest_server,
    parse_subscription,
    probe_vless_servers,
    sort_servers,
    to_rpc,
)
from vpn_deck import defaults as _defaults
from vpn_deck.lan_import import is_ignored_dev
from vpn_deck.singbox import hysteria2_label, share_link_outbound, vless_label
from vpn_deck.subscription import VALID_SORT_MODES, find_server, reconcile_servers

import decky

Rpc = Callable[..., Awaitable[Any]]


def _rpc(func: Rpc) -> Rpc:
    @functools.wraps(func)
    async def wrapper(self: "Plugin", *args: Any, **kwargs: Any) -> Any:
        try:
            return await func(self, *args, **kwargs)
        except ConfigImportError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            tb = _traceback.format_exc()
            decky.logger.error(f"{func.__name__} exception: {tb}")
            self.record_error(func.__name__, type(e).__name__, str(e), {"traceback": tb})
            return {"success": False, "error": f"{type(e).__name__}: {e}"}
    return wrapper


def _arg(value: Any, key: str) -> Any:
    """The frontend calls some endpoints with {key: value}; accept both."""
    return value.get(key, "") if isinstance(value, dict) else value


@dataclass
class Deps:
    """Everything Plugin talks to; tests pass fakes."""
    binary_manager: Any
    config_manager: ConfigManager
    service_manager: ServiceManager
    singbox_manager: SingBoxManager
    settings: Settings
    runner: CommandRunner
    diagnostics: Diagnostics

    @classmethod
    def real(cls) -> "Deps":
        binaries = BinaryManager()
        runner = SubprocessRunner()
        return cls(
            binary_manager=binaries,
            config_manager=ConfigManager(),
            service_manager=ServiceManager(binaries, runner),
            singbox_manager=SingBoxManager(binaries, runner=runner),
            settings=Settings(),
            runner=runner,
            diagnostics=Diagnostics(runner),
        )


class Plugin:
    def __init__(self, deps: Optional[Deps] = None):
        """Инициализация плагина"""
        self.errors: List[Json] = []
        self.max_errors = 50

        d = deps or Deps.real()
        self.binary_manager = d.binary_manager
        self.config_manager = d.config_manager
        self.service_manager = d.service_manager
        self.settings = d.settings
        self.runner = d.runner
        self.diagnostics = d.diagnostics

        self.fetch = curl_fetcher(d.runner)
        singbox = SingBoxBackend(d.singbox_manager, d.config_manager, d.settings, self.fetch)
        self.controller = TunnelController(
            d.config_manager,
            {ConfigKind.AWG: AwgBackend(d.service_manager),
             ConfigKind.VLESS: singbox,
             ConfigKind.HYSTERIA2: singbox,
             ConfigKind.SINGBOX: singbox,
             ConfigKind.SUBSCRIPTION: singbox},
            d.settings,
        )
        self.status_probe = StatusProbe(d.runner, d.service_manager)
        self.watcher = NetworkWatcher(self.controller, d.service_manager, d.runner,
                                      report_error=lambda op, msg: self.record_error(op, "NetworkWatch", msg))
        self.lan_import = LanImportServer(
            runner=d.runner,
            inspect_fn=self._inspect_lan_text,
            import_fn=self._import_lan_text,
            vpn_state_fn=self._active_config_name,
        )
        self.updater = PluginUpdater(
            runner=d.runner,
            report_restart_error=lambda msg: self.record_error("restart", "UpdateError", msg),
        )
        self._sub_lock = threading.Lock()
        self._stop = threading.Event()
        self._restore_thread: Optional[threading.Thread] = None
        self._auto_update_thread: Optional[threading.Thread] = None

    def record_error(self, operation: str, error_type: str, message: str, details: Optional[Json] = None):
        """Добавляет ошибку в историю"""
        self.errors.append({
            "timestamp": time.time(),
            "operation": operation,
            "error_type": error_type,
            "message": message,
            "details": details or {},
        })
        if len(self.errors) > self.max_errors:
            self.errors = self.errors[-self.max_errors:]
        decky.logger.error(f"VPN Error [{error_type}] in {operation}: {message}")

    def _online(self) -> bool:
        return is_online(read_routes(self.runner))

    def _restore(self) -> None:
        result = restore_last_active(self.controller, self.settings, self._online, self._stop)
        if result is not None and not result.success:
            self.record_error("restore", "ServiceError", result.error or "unknown")

    def _maybe_auto_update(self) -> None:
        if not self.settings.get("auto_update"):
            return
        try:
            # Wait for restore_on_boot (if running) so we don't race initial tunnel setup.
            if self._restore_thread is not None and self._restore_thread.is_alive():
                self._restore_thread.join(timeout=30.0)
            # Poll briefly until Wi-Fi / route comes up after boot.
            deadline = time.monotonic() + 60.0
            while not self._online():
                if time.monotonic() >= deadline or self._stop.wait(5.0):
                    return
            if self._stop.is_set():
                return
            start_gen = self.controller.generation
            # Never tear down an active session when restore_on_boot is off.
            if self.controller.running_interfaces() and not self.settings.get("restore_on_boot"):
                decky.logger.info("Skipping auto-update while VPN is active and restore_on_boot is disabled")
                return
            info = self.updater.check(force=False)
            if not info.get("success") or not info.get("update_available"):
                return
            if self.controller.running_interfaces() and (
                not self.settings.get("restore_on_boot") or self.controller.generation != start_gen
            ):
                return
            decky.logger.info(f"Auto-updating vpn-deck to {info.get('latest_version')}")
            res = self._install_update(automatic=True, expected_generation=start_gen)
            if not res.get("success"):
                self.record_error("auto_update", "UpdateError", str(res.get("error") or "unknown"))
        except Exception as e:
            self.record_error("auto_update", type(e).__name__, str(e))

    # Asyncio-compatible long-running code, executed in a task when the plugin is loaded
    async def _main(self):
        decky.logger.info("VPN Deck plugin initialized")
        try:
            repair = await self.config_manager.repair_symlinks()
            if repair["repaired"]:
                decky.logger.info(f"Auto-repaired {repair['repaired']}/{repair['total']} symlinks on startup")
        except Exception as e:
            decky.logger.error(f"Symlink auto-repair failed: {e}")
        self._stop.clear()
        self.watcher.start()
        self._restore_thread = threading.Thread(target=self._restore, name="vpn-deck-restore", daemon=True)
        self._restore_thread.start()
        self._auto_update_thread = threading.Thread(target=self._maybe_auto_update, name="vpn-deck-autoupdate", daemon=True)
        self._auto_update_thread.start()
        # New plugin version booted cleanly; drop previous pre-update backup if present.
        try:
            self.updater.cleanup_previous_backup()
        except Exception as e:
            decky.logger.warning(f"Cleanup of previous backup failed: {e}")

    # Function called first during the unload process, utilize this to handle your plugin being stopped, but not
    # completely removed
    async def _unload(self):
        decky.logger.info("VPN Deck plugin unloading")
        self._stop.set()
        await asyncio.to_thread(self.lan_import.stop)
        await asyncio.to_thread(self.watcher.stop)
        if self._restore_thread is not None:
            await asyncio.to_thread(self._restore_thread.join, 90)
        if self._auto_update_thread is not None:
            await asyncio.to_thread(self._auto_update_thread.join, 10)

    # Function called after `_unload` during uninstall, utilize this to clean up processes and other remnants of your
    # plugin that may remain on the system
    async def _uninstall(self):
        decky.logger.info("VPN Deck plugin uninstalling")

    # Migrations that should be performed before entering `_main()`.
    async def _migration(self):
        decky.logger.info("VPN Deck plugin migrating")

    # ── tunnels ──────────────────────────────────────────────────────

    @_rpc
    async def vpn_status_all(self) -> List[Json]:
        """Возвращает статус всех активных VPN интерфейсов"""
        return self.service_manager.get_all_statuses()

    @_rpc
    async def vpn_stop_all(self, only_managed: bool = False) -> Json:
        """Останавливает все (или только managed) VPN интерфейсы"""
        return self.service_manager.stop_all_interfaces(only_managed)

    def _label(self, cfg: StoredConfig) -> str:
        try:
            if cfg.kind is ConfigKind.VLESS:
                return vless_label(self.config_manager.read(cfg))
            if cfg.kind is ConfigKind.HYSTERIA2:
                return hysteria2_label(self.config_manager.read(cfg))
            if cfg.kind is ConfigKind.SUBSCRIPTION:
                return f"Subscription · {SubscriptionConfig.loads(self.config_manager.read(cfg)).server}"
        except (OSError, ValueError, KeyError, ConfigImportError):
            pass
        return cfg.kind.label

    def _subscription(self, name: str) -> Optional[SubscriptionConfig]:
        cfg = self.config_manager.find(name)
        if cfg is None or cfg.kind is not ConfigKind.SUBSCRIPTION:
            return None
        try:
            return SubscriptionConfig.loads(self.config_manager.read(cfg))
        except (OSError, ValueError, KeyError):
            return None

    @_rpc
    async def list_configs_with_status(self) -> List[Json]:
        running = set(await asyncio.to_thread(self.controller.running_interfaces))
        result: List[Json] = []
        for c in self.config_manager.list_managed():
            sub = self._subscription(c.name) if c.kind is ConfigKind.SUBSCRIPTION else None
            result.append({
                "name": c.name,
                "kind": c.kind.value,
                "label": self._label(c),
                "interface": c.interface,
                "managed_by": "vpn-deck",
                "active": c.interface in running,
                "server": sub.server if sub else None,
                "server_latency_ms": sub.pings.get(sub.server) if sub else None,
            })
        return result

    def _underlay_dev(self) -> Optional[str]:
        routes = read_routes(self.runner)
        defaults_v4 = [r for r in routes if r.dst.version == 4 and r.dst.prefixlen == 0 and not is_ignored_dev(r.dev)]
        if not defaults_v4:
            return None
        return min(defaults_v4, key=lambda r: r.metric).dev

    def probe_servers(self, servers: List[Server], probe_url: Optional[str] = None) -> Dict[str, Optional[int]]:
        bind_dev = self._underlay_dev() if self.controller.running_interfaces() else None
        return probe_vless_servers(
            servers=servers,
            singbox_binary=self.binary_manager.get_binary_path("sing-box"),
            probe_url=probe_url or _defaults.SUBSCRIPTION_PROBE_URL,
            bind_interface=bind_dev,
        )

    @staticmethod
    def _subscription_payload(sub: SubscriptionConfig, servers: List[Server]) -> Json:
        ordered = sort_servers(servers, sub.pings, sub.favorites, sub.sort_by)
        favs = set(sub.favorites)
        items: List[Json] = []
        for srv in ordered:
            tested = srv.name in sub.pings
            items.append({
                "name": srv.name,
                "latency_ms": sub.pings.get(srv.name) if tested else None,
                "tested": tested,
                "favorite": srv.name in favs,
            })
        return {
            "success": True,
            "error": None,
            "servers": [srv.name for srv in ordered],
            "items": items,
            "current": sub.server,
            "checked_at": sub.checked_at,
            "sort_by": sub.sort_by,
            "fastest": fastest_server(servers, sub.pings),
        }

    def _mutate_subscription(
        self,
        name: str,
        expected_url: str,
        mutate: Callable[[SubscriptionConfig], SubscriptionConfig],
    ) -> Optional[SubscriptionConfig]:
        """Atomically re-reads and updates a subscription config only if it still
        exists as the same subscription (prevents clobbering a deleted/replaced config)."""
        with self._sub_lock:
            latest = self._subscription(name)
            if latest is None or latest.url != expected_url:
                return None
            updated = mutate(latest)
            self.config_manager.write(name, updated.dumps(), ConfigKind.SUBSCRIPTION)
            return updated

    @_rpc
    async def get_subscription_servers(self, name: Any, refresh: bool = False) -> Json:
        """Servers in a subscription (cached when available, or fetched on refresh)."""
        if isinstance(name, dict):
            refresh = bool(name.get("refresh", False))
            name = name.get("name", "")
        sub = self._subscription(name)
        if sub is None:
            return {"success": False, "error": "Not a subscription"}
        if not refresh and sub.servers:
            return self._subscription_payload(sub, list(sub.servers))
        servers = parse_subscription(await asyncio.to_thread(self.fetch, sub.url))

        def apply_refresh(latest: SubscriptionConfig) -> SubscriptionConfig:
            picked, kept_pings, kept_favs = reconcile_servers(latest, servers)
            return SubscriptionConfig(
                url=latest.url,
                server=picked.name if picked is not None else latest.server,
                link=picked.link if picked is not None else latest.link,
                servers=tuple(servers),
                pings=kept_pings,
                checked_at=latest.checked_at,
                favorites=kept_favs,
                sort_by=latest.sort_by,
            )

        updated = self._mutate_subscription(name, sub.url, apply_refresh)
        if updated is None:
            return {"success": False, "error": "Subscription was deleted or modified"}
        return self._subscription_payload(updated, servers)

    @_rpc
    async def ping_subscription_servers(self, name: Any, refresh: bool = True,
                                        probe_url: Optional[str] = None) -> Json:
        """Probes real VLESS latency for every server in a subscription and persists results."""
        if isinstance(name, dict):
            refresh = bool(name.get("refresh", True))
            probe_url_val = name.get("probe_url")
            probe_url = str(probe_url_val) if isinstance(probe_url_val, str) and probe_url_val else None
            name = name.get("name", "")
        sub = self._subscription(name)
        if sub is None:
            return {"success": False, "error": "Not a subscription"}

        servers: List[Server]
        if refresh or not sub.servers:
            try:
                servers = parse_subscription(await asyncio.to_thread(self.fetch, sub.url))
            except ConfigImportError:
                if not sub.servers:
                    raise
                servers = list(sub.servers)
        else:
            servers = list(sub.servers)

        pings = await asyncio.to_thread(self.probe_servers, servers, probe_url)
        now = time.time()

        def apply_pings(latest: SubscriptionConfig) -> SubscriptionConfig:
            picked, _, kept_favs = reconcile_servers(latest, servers)
            return SubscriptionConfig(
                url=latest.url,
                server=picked.name if picked is not None else latest.server,
                link=picked.link if picked is not None else latest.link,
                servers=tuple(servers),
                pings=pings,
                checked_at=now,
                favorites=kept_favs,
                sort_by=latest.sort_by,
            )

        updated = self._mutate_subscription(name, sub.url, apply_pings)
        if updated is None:
            return {"success": False, "error": "Subscription was deleted or modified during ping"}
        return self._subscription_payload(updated, servers)

    @_rpc
    async def set_subscription_prefs(self, name: Any, sort_by: Optional[str] = None,
                                     toggle_favorite: Optional[str] = None) -> Json:
        """Updates sort preference and/or favorite pin for a subscription."""
        if isinstance(name, dict):
            sort_by = name.get("sort_by")
            toggle_favorite = name.get("toggle_favorite")
            name = name.get("name", "")
        sub = self._subscription(name)
        if sub is None:
            return {"success": False, "error": "Not a subscription"}
        if sort_by is not None and sort_by not in VALID_SORT_MODES:
            return {"success": False, "error": f"Unknown sort mode: {sort_by}"}

        servers = list(sub.servers) if sub.servers else parse_subscription(await asyncio.to_thread(self.fetch, sub.url))

        def apply_prefs(latest: SubscriptionConfig) -> SubscriptionConfig:
            new_sort = sort_by if sort_by is not None else latest.sort_by
            favs = list(latest.favorites)
            if toggle_favorite:
                if toggle_favorite in favs:
                    favs.remove(toggle_favorite)
                else:
                    favs.append(toggle_favorite)
            return SubscriptionConfig(
                url=latest.url,
                server=latest.server,
                link=latest.link,
                servers=tuple(servers),
                pings=dict(latest.pings),
                checked_at=latest.checked_at,
                favorites=tuple(favs),
                sort_by=new_sort,
            )

        updated = self._mutate_subscription(name, sub.url, apply_prefs)
        if updated is None:
            return {"success": False, "error": "Subscription was deleted or modified"}
        return self._subscription_payload(updated, servers)

    @_rpc
    async def set_subscription_server(self, name: Any, server: str = "") -> Json:
        """Switches a subscription to another server; reconnects if it is on."""
        if isinstance(name, dict):
            name, server = name.get("name", ""), name.get("server", "")
        sub = self._subscription(name)
        if sub is None:
            return {"success": False, "error": "Not a subscription"}
        try:
            servers = parse_subscription(await asyncio.to_thread(self.fetch, sub.url))
        except ConfigImportError:
            if not sub.servers:
                raise
            servers = list(sub.servers)
        picked = find_server(servers, server)
        if picked is None:
            return {"success": False, "error": f"Server '{server}' not found in subscription"}
        # Validate outbound options (e.g. unsupported pinSHA256 / transport) before
        # persisting the selection or stopping an active VPN tunnel.
        share_link_outbound(picked.link)

        def apply_pick(latest: SubscriptionConfig) -> SubscriptionConfig:
            _, kept_pings, kept_favs = reconcile_servers(latest, servers)
            return SubscriptionConfig(
                url=latest.url,
                server=picked.name,
                link=picked.link,
                servers=tuple(servers),
                pings=kept_pings,
                checked_at=latest.checked_at,
                favorites=kept_favs,
                sort_by=latest.sort_by,
            )

        updated = self._mutate_subscription(name, sub.url, apply_pick)
        if updated is None:
            return {"success": False, "error": "Subscription was deleted or modified"}
        reloaded = await asyncio.to_thread(self.controller.reload, name)
        self.status_probe.forget(self.config_manager.get_interface_name(name))
        if reloaded is not None and not reloaded.success:
            return {"success": False, "error": f"Server changed, but reconnect failed: {reloaded.error}"}
        return {"success": True, "error": None}

    async def _toggle(self, config_name: Any, action: Callable[[str], Any], op: str) -> Json:
        name = _arg(config_name, "config_name")
        if not name:
            return {"success": False, "error": "config_name is required", "interface": ""}
        interface = self.config_manager.get_interface_name(name)
        result = await asyncio.to_thread(action, name)
        if not result.success:
            self.record_error(op, "ServiceError", result.error or "unknown", {"interface": interface})
        self.status_probe.forget(interface)
        return {"success": result.success, "error": result.error, "interface": interface}

    @_rpc
    async def vpn_start_config(self, config_name: Any) -> Json:
        return await self._toggle(config_name, self.controller.connect, "start")

    @_rpc
    async def vpn_stop_config(self, config_name: Any) -> Json:
        return await self._toggle(config_name, self.controller.disconnect, "stop")

    @_rpc
    async def get_connection_status(self) -> Optional[Json]:
        """Status of the running config, or None when nothing is on."""
        running = await asyncio.to_thread(self.controller.running)
        if not running:
            return None
        status = await asyncio.to_thread(self.status_probe.status, running[0])
        return to_rpc(status)

    # ── settings ─────────────────────────────────────────────────────

    @_rpc
    async def get_settings(self) -> Json:
        return {k: v for k, v in self.settings.all().items() if k in USER_EDITABLE}

    @_rpc
    async def set_setting(self, key: str, value: Any = None) -> Json:
        if isinstance(key, dict):
            key, value = key.get("key", ""), key.get("value")
        if key not in USER_EDITABLE:
            return {"success": False, "error": f"Unknown setting: {key}"}
        self.settings.set(key, value)
        return {"success": True, "error": None}

    # ── updates ──────────────────────────────────────────────────────

    @_rpc
    async def check_for_updates(self, force: Any = False) -> Json:
        if isinstance(force, dict):
            force = bool(force.get("force", False))
        return await asyncio.to_thread(self.updater.check, bool(force))

    def _install_update(self, automatic: bool = False, expected_generation: Optional[int] = None) -> Json:
        suspended: Optional[tuple[str, int]] = None
        skipped = False

        def suspend() -> OpResult:
            nonlocal suspended, skipped
            with self.controller.lock:
                user_activated = (
                    expected_generation is not None
                    and self.controller.generation != expected_generation
                )
                if self._stop.is_set() or (
                    automatic
                    and self.controller.running_interfaces()
                    and (not self.settings.get("restore_on_boot") or user_activated)
                ):
                    skipped = True
                    return OpResult.fail("Update cancelled before stopping VPN")
                active = self._active_config_name()
                try:
                    return self.controller.suspend_active()
                finally:
                    if active:
                        suspended = (active, self.controller.generation)

        def resume() -> None:
            if suspended is None or self._stop.is_set():
                return
            result = self.controller.ensure_up(*suspended)
            if result is not None and not result.success:
                raise RuntimeError(result.error or "Failed to reconnect VPN")

        result = self.updater.install(stop_vpn_fn=suspend, resume_vpn_fn=resume)
        if automatic and skipped:
            decky.logger.info("Skipped auto-update because VPN became active or plugin is unloading")
            return {"success": True, "restarting": False}
        return result

    @_rpc
    async def install_update(self) -> Json:
        res = await asyncio.to_thread(self._install_update)
        if not res.get("success"):
            self.record_error("install_update", "UpdateError", str(res.get("error") or "unknown"))
        return res

    # ── errors ───────────────────────────────────────────────────────

    @_rpc
    async def get_errors(self) -> List[Json]:
        """Возвращает историю ошибок"""
        return list(self.errors)

    @_rpc
    async def clear_errors(self) -> bool:
        """Очищает историю ошибок"""
        self.errors = []
        decky.logger.info("Error history cleared")
        return True

    # ── binaries ─────────────────────────────────────────────────────

    @_rpc
    async def get_binaries_info(self) -> Dict[str, Dict[str, Optional[str]]]:
        return self.binary_manager.get_binaries_info()

    @_rpc
    async def check_binaries(self) -> Dict[str, bool]:
        return {name: path is not None for name, path in self.binary_manager.detect_binaries().items()}

    def _active_config_name(self) -> Optional[str]:
        running = self.controller.running()
        return running[0].name if running else None

    def _suggest_name(self, kind: ConfigKind, filename: Optional[str] = None) -> str:
        base_map = {
            ConfigKind.AWG: "awg",
            ConfigKind.VLESS: "vless",
            ConfigKind.HYSTERIA2: "hy2",
            ConfigKind.SINGBOX: "singbox",
            ConfigKind.SUBSCRIPTION: "sub",
        }
        base = base_map[kind]
        if filename:
            cleaned = self.config_manager.sanitize_name(filename)[:12].strip("-")
            if cleaned and cleaned != "config":
                base = cleaned
        taken = {c.name for c in self.config_manager.list_managed()}
        if base not in taken:
            return base
        idx = 2
        while True:
            suffix = str(idx)
            candidate = f"{base[:12 - len(suffix)]}{suffix}"
            if candidate not in taken:
                return candidate
            idx += 1

    def _apply_import_sync(
        self,
        name: str,
        text: str,
        mtu: Optional[int],
        server: Optional[str],
        reject_hooks: bool,
        allow_overwrite: bool,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> Json:
        if is_cancelled is not None and is_cancelled():
            return {"success": False, "error": "Import session was closed"}
        if not allow_overwrite:
            existing = self.config_manager.find(name)
            if existing is not None:
                return {
                    "success": False,
                    "exists": True,
                    "error": f"Config '{existing.name}' already exists. Pick another name or check overwrite.",
                }
        plan = plan_import(
            text,
            mtu_override=mtu,
            server=server,
            fetch=self.fetch,
            reject_hooks=reject_hooks,
        )
        with self._sub_lock:
            if is_cancelled is not None and is_cancelled():
                return {"success": False, "error": "Import session was closed"}
            # Re-check atomically under lock so two concurrent LAN imports cannot silently overwrite each other.
            if not allow_overwrite:
                existing_locked = self.config_manager.find(name)
                if existing_locked is not None:
                    return {
                        "success": False,
                        "exists": True,
                        "error": f"Config '{existing_locked.name}' already exists. Pick another name or check overwrite.",
                    }
            cfg, reloaded, written = self.controller.apply_updated_config(
                name,
                lambda: self.config_manager.write(name, plan.content, plan.kind),
            )
        if not written:
            err = reloaded.error if reloaded is not None and reloaded.error else "unknown"
            self.record_error("reload", "ServiceError", err, {"interface": cfg.interface})
            return {"success": False, "error": f"Could not replace active config: {err}"}
        self.status_probe.forget(cfg.interface)
        if reloaded is not None and not reloaded.success:
            self.record_error("reload", "ServiceError", reloaded.error or "unknown", {"interface": cfg.interface})
            return {"success": False, "error": f"Config saved, but reconnect failed: {reloaded.error}"}
        return {
            "success": True,
            "error": "",
            "name": cfg.name,
            "kind": plan.kind.value,
            "label": plan.label,
            "warnings": list(plan.warnings),
        }

    def _inspect_lan_text(self, text: str, filename: Optional[str] = None) -> Json:
        try:
            plan = plan_import(check_import_text(text), fetch=self.fetch, reject_hooks=True)
        except ConfigImportError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            self.record_error("lan_inspect", type(e).__name__, str(e))
            return {"success": False, "error": f"Config inspection failed: {e}"}
        return {
            "success": True,
            "error": None,
            "kind": plan.kind.value,
            "label": plan.label,
            "mtu": plan.mtu,
            "mtu_warning": plan.mtu_warning,
            "warnings": list(plan.warnings),
            "servers": list(plan.servers),
            "suggested_name": self._suggest_name(plan.kind, filename=filename),
        }

    def _import_lan_text(
        self,
        name: str,
        text: str,
        mtu: Optional[int],
        server: Optional[str],
        overwrite: bool = False,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> Json:
        if not name or len(name) > 12:
            return {"success": False, "error": "Config name must be 1 to 12 characters"}
        try:
            return self._apply_import_sync(
                name=name,
                text=check_import_text(text),
                mtu=mtu,
                server=server,
                reject_hooks=True,
                allow_overwrite=overwrite,
                is_cancelled=is_cancelled,
            )
        except ConfigImportError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            self.record_error("lan_import", type(e).__name__, str(e))
            return {"success": False, "error": f"Failed to save config: {e}"}

    # ── LAN / QR import ──────────────────────────────────────────────

    @_rpc
    async def start_lan_import(self) -> Json:
        return await asyncio.to_thread(self.lan_import.start)

    @_rpc
    async def get_lan_import_status(self) -> Json:
        return await asyncio.to_thread(self.lan_import.status)

    @_rpc
    async def stop_lan_import(self) -> Json:
        await asyncio.to_thread(self.lan_import.stop)
        return {"success": True, "error": None}

    # ── configs ──────────────────────────────────────────────────────

    @_rpc
    async def list_all_configs(self) -> List[Json]:
        return await self.config_manager.list_all_configs()

    @_rpc
    async def scan_existing_configs(self) -> Dict[str, List[Json]]:
        return await self.config_manager.scan_existing_configs()

    # Import works on text; the file variants only read the file first.
    async def _inspect(self, text: str) -> Json:
        plan = await asyncio.to_thread(plan_import, text, fetch=self.fetch)
        return {"success": True, "error": None, "kind": plan.kind.value, "label": plan.label,
                "mtu": plan.mtu, "mtu_warning": plan.mtu_warning, "warnings": list(plan.warnings),
                "servers": list(plan.servers)}

    @_rpc
    async def inspect_import(self, path: Any = "") -> Json:
        """What importing the file at `path` would do, without storing anything."""
        path = _arg(path, "path")
        if not os.path.isfile(path):
            return {"success": False, "error": "File not found"}
        return await self._inspect(read_import_file(path))

    @_rpc
    async def inspect_text(self, text: Any = "") -> Json:
        """Same for text typed or pasted into the import field."""
        return await self._inspect(check_import_text(_arg(text, "text")))

    @_rpc
    async def import_vpn_config(self, name: str, path: str = "", mtu: Optional[int] = None,
                                server: Optional[str] = None) -> Json:
        decky.logger.info(f"import_vpn_config: name={name}, path={path}, mtu={mtu}, server={server}")
        if not os.path.isfile(path):
            return {"success": False, "error": "File not found"}
        return await self._import(name, read_import_file(path), mtu, server)

    @_rpc
    async def import_text(self, name: str, text: str = "", mtu: Optional[int] = None,
                          server: Optional[str] = None) -> Json:
        decky.logger.info(f"import_text: name={name}, mtu={mtu}, server={server}")
        return await self._import(name, check_import_text(text), mtu, server)

    async def _import(self, name: str, text: str, mtu: Optional[int], server: Optional[str]) -> Json:
        return await asyncio.to_thread(
            self._apply_import_sync,
            name,
            text,
            mtu,
            server,
            False,
            True,
        )

    @_rpc
    async def delete_vpn_config(self, name: Any) -> Json:
        """Останавливает интерфейс, если он поднят, и удаляет конфиг (без бэкапа)."""
        name = _arg(name, "name")
        if not name:
            return {"success": False, "config_name": None, "error": "name is required"}
        await asyncio.to_thread(self.controller.release, name)
        with self._sub_lock:
            return await self.config_manager.delete_config(name)

    @_rpc
    async def repair_symlinks(self) -> Json:
        """Re-creates missing symlinks in /etc/amnezia/amneziawg/ (SteamOS updates reset /etc)."""
        return await self.config_manager.repair_symlinks()

    @_rpc
    async def diagnose_connectivity(self, targets: Optional[List[Json]] = None) -> List[Json]:
        """Runs ping/HTTP probes against default or custom targets."""
        return await asyncio.to_thread(self.diagnostics.check, targets)

    @_rpc
    async def get_vpn_config(self, name: str) -> Optional[str]:
        return await self.config_manager.get_config_content(name)
