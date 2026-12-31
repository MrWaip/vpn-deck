"""Unit tests for VLESS subscription probing, sorting, and persistence."""

from __future__ import annotations

import asyncio
import base64
import unittest
from typing import Any, Dict, List, Optional

from tests.fakes import FakeBinaries, FakeRunner, tmpdir
from tests.test_tunnels import make_configs
from vpn_deck import Diagnostics, ServiceManager, Settings, SingBoxManager
from vpn_deck.singbox_manager import SingBoxPaths
from vpn_deck.subscription import (
    Server,
    SubscriptionConfig,
    fastest_server,
    sort_servers,
)
from vpn_deck.subscription_probe import build_probe_config

from main import Deps, Plugin


def run(coro: Any) -> Any:
    return asyncio.run(coro)


LINK_NL = "vless://11111111-2222-3333-4444-555555555555@198.51.100.10:443?type=tcp#nl"
LINK_DE = "vless://11111111-2222-3333-4444-555555555555@198.51.100.11:443?type=tcp#de"
LINK_US = "vless://11111111-2222-3333-4444-555555555555@198.51.100.12:443?type=tcp#us"
LINK_DEAD = "vless://11111111-2222-3333-4444-555555555555@198.51.100.13:443?type=tcp#dead"


class SubscriptionPersistenceAndSortTest(unittest.TestCase):
    def test_loads_legacy_json_without_probe_fields(self):
        legacy = '{"url": "https://sub.example/x", "server": "nl", "link": "' + LINK_NL + '"}'
        cfg = SubscriptionConfig.loads(legacy)
        self.assertEqual(cfg.url, "https://sub.example/x")
        self.assertEqual(cfg.server, "nl")
        self.assertEqual(cfg.servers, ())
        self.assertEqual(cfg.pings, {})
        self.assertEqual(cfg.favorites, ())
        self.assertEqual(cfg.sort_by, "speed")
        self.assertIsNone(cfg.checked_at)

    def test_roundtrip_preserves_cache_pings_and_favorites(self):
        servers = (Server("nl", LINK_NL), Server("de", LINK_DE))
        cfg = SubscriptionConfig(
            url="https://sub.example/x",
            server="de",
            link=LINK_DE,
            servers=servers,
            pings={"nl": 120, "de": 35},
            checked_at=1700000000.0,
            favorites=("nl",),
            sort_by="speed",
        )
        restored = SubscriptionConfig.loads(cfg.dumps())
        self.assertEqual(restored, cfg)

    def test_sort_by_speed_puts_favorites_then_fastest_then_untested_then_dead(self):
        servers = [
            Server("us", LINK_US),
            Server("dead", LINK_DEAD),
            Server("nl", LINK_NL),
            Server("de", LINK_DE),
            Server("new", LINK_NL),
        ]
        pings: Dict[str, Optional[int]] = {"us": 190, "dead": None, "nl": 60, "de": 25}
        ordered = sort_servers(servers, pings=pings, favorites=("us",), sort_by="speed")
        self.assertEqual([s.name for s in ordered], ["us", "de", "nl", "new", "dead"])

        orig = sort_servers(servers, pings=pings, favorites=("us",), sort_by="original")
        self.assertEqual([s.name for s in orig], ["us", "dead", "nl", "de", "new"])

    def test_fastest_server_ignores_unreachable(self):
        servers = [Server("dead", LINK_DEAD), Server("us", LINK_US), Server("de", LINK_DE)]
        self.assertEqual(fastest_server(servers, {"dead": None, "us": 180, "de": 42}), "de")
        self.assertIsNone(fastest_server(servers, {"dead": None}))

    def test_build_probe_config_creates_loopback_http_inbounds_and_routes(self):
        cfg = build_probe_config(
            items=[(0, 18001, LINK_NL, None), (1, 18002, LINK_DE, "198.51.100.11")],
            bind_interface="wlan0",
        )
        self.assertEqual(len(cfg["inbounds"]), 2)
        self.assertEqual(cfg["inbounds"][0]["listen"], "127.0.0.1")
        self.assertEqual(cfg["inbounds"][0]["listen_port"], 18001)
        self.assertEqual(cfg["outbounds"][0]["bind_interface"], "wlan0")
        self.assertEqual(len(cfg["route"]["rules"]), 2)


class SubscriptionProbePluginTest(unittest.TestCase):
    def setUp(self) -> None:
        binaries = FakeBinaries({"awg": "/bin/awg", "awg-quick": None, "sing-box": "/bin/sing-box"})
        body = base64.b64encode("\n".join([LINK_US, LINK_DEAD, LINK_DE, LINK_NL]).encode()).decode()
        self.runner = (
            FakeRunner()
            .on("/bin/awg", "show", "interfaces", stdout="")
            .on("curl", stdout=body)
        )
        self.base = tmpdir("sub-probe")
        self.configs = make_configs()
        self.deps = Deps(
            binary_manager=binaries,
            config_manager=self.configs,
            service_manager=ServiceManager(binaries, self.runner),
            singbox_manager=SingBoxManager(binaries, SingBoxPaths(run_dir=f"{self.base}/run", log_dir=self.base),
                                           self.runner),
            settings=Settings(f"{self.base}/settings.json"),
            runner=self.runner,
            diagnostics=Diagnostics(),
        )
        self.plugin = Plugin(self.deps)

    def test_ping_persists_sorts_and_survives_reload(self):
        self.assertTrue(run(self.plugin.import_text("sub", "https://sub.example/s"))["success"])

        def fake_probe(servers: List[Server], probe_url: Optional[str] = None) -> Dict[str, Optional[int]]:
            mapping: Dict[str, Optional[int]] = {"us": 210, "dead": None, "de": 38, "nl": 75}
            return {s.name: mapping[s.name] for s in servers}

        self.plugin.probe_servers = fake_probe  # type: ignore[method-assign]
        res = run(self.plugin.ping_subscription_servers("sub"))
        self.assertTrue(res["success"], res)
        self.assertEqual(res["servers"], ["de", "nl", "us", "dead"])
        self.assertEqual(res["fastest"], "de")
        self.assertIsNotNone(res["checked_at"])

        # Pin 'us' as favorite -> moves to top in speed sort.
        pref = run(self.plugin.set_subscription_prefs({"name": "sub", "toggle_favorite": "us"}))
        self.assertTrue(pref["success"], pref)
        self.assertEqual(pref["servers"][0], "us")

        # Switch to fastest server and verify pings/favorites survive switch and Plugin reload.
        self.assertTrue(run(self.plugin.set_subscription_server("sub", "de"))["success"])
        reloaded = Plugin(self.deps)
        cached = run(reloaded.get_subscription_servers("sub"))
        self.assertEqual(cached["servers"], ["us", "de", "nl", "dead"])
        self.assertEqual(cached["current"], "de")
        items = {item["name"]: item for item in cached["items"]}
        self.assertEqual(items["de"]["latency_ms"], 38)
        self.assertTrue(items["us"]["favorite"])
        self.assertIsNone(items["dead"]["latency_ms"])
        self.assertTrue(items["dead"]["tested"])

        # list_configs_with_status exposes current server latency.
        listed = {c["name"]: c for c in run(reloaded.list_configs_with_status())}
        self.assertEqual(listed["sub"]["server_latency_ms"], 38)


if __name__ == "__main__":
    unittest.main()
