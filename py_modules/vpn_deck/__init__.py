"""
VPN Deck - Plugin modules
"""

from .binary_manager import BinaryManager
from .config_manager import ConfigManager
from .diagnostics import Diagnostics
from .errors import ConfigImportError, TunnelError, VpnDeckError
from .importer import check_import_text, plan_import, read_import_file
from .lan_import import LanImportServer, detect_lan_ipv4
from .models import ConfigKind, ConnectionStatus, ImportPlan, Json, OpResult, StoredConfig, to_rpc
from .network_watch import NetworkWatcher, is_online, read_routes
from .restore import restore_last_active
from .runner import CommandRunner, SubprocessRunner
from .service_manager import ServiceManager
from .settings import USER_EDITABLE, Settings
from .singbox_manager import SingBoxManager
from .status import StatusProbe
from .subscription import (
    Server,
    SubscriptionConfig,
    curl_fetcher,
    fastest_server,
    parse_subscription,
    sort_servers,
)
from .subscription_probe import probe_vless_servers
from .tunnels import AwgBackend, SingBoxBackend, TunnelBackend, TunnelController
from .updater import PluginUpdater

__all__ = [
    "AwgBackend", "BinaryManager", "CommandRunner", "ConfigImportError", "ConfigKind",
    "ConfigManager", "ConnectionStatus", "Diagnostics", "ImportPlan", "Json", "LanImportServer", "NetworkWatcher",
    "OpResult", "PluginUpdater", "ServiceManager", "Settings", "SingBoxBackend", "SingBoxManager",
    "StatusProbe", "StoredConfig", "Server", "SubscriptionConfig", "curl_fetcher", "detect_lan_ipv4",
    "fastest_server", "parse_subscription", "probe_vless_servers", "sort_servers", "SubprocessRunner", "TunnelBackend", "TunnelController",
    "TunnelError", "USER_EDITABLE", "VpnDeckError", "is_online", "check_import_text", "plan_import",
    "read_import_file", "read_routes", "restore_last_active", "to_rpc",
]
