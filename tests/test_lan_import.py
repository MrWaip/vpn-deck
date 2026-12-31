"""Unit tests for LAN / QR config import server."""

from __future__ import annotations

import asyncio
import json
import unittest
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from tests.fakes import FakeBinaries, FakeRunner, tmpdir
from tests.test_importer import CONF
from tests.test_tunnels import make_configs
from vpn_deck import Diagnostics, ServiceManager, Settings, SingBoxManager
from vpn_deck.lan_import import LanImportServer, detect_lan_ipv4
from vpn_deck.singbox_manager import SingBoxPaths

from main import Deps, Plugin


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def http_req(url: str, body: Optional[Dict[str, Any]] = None) -> Tuple[int, str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


IP_ADDR_SAMPLE = """\
2: wlan0    inet 192.168.0.34/24 brd 192.168.0.255 scope global dynamic noprefixroute wlan0\\       valid_lft 86000sec preferred_lft 86000sec
3: vd-fin    inet 10.8.1.12/32 scope global vd-fin\\       valid_lft forever preferred_lft forever
4: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\\       valid_lft forever preferred_lft forever
"""

IP_ROUTE_SAMPLE = "default via 192.168.0.1 dev wlan0 proto dhcp src 192.168.0.34 metric 600\n"


class DetectLanIpTest(unittest.TestCase):
    def test_prefers_underlay_default_route_interface(self):
        runner = (
            FakeRunner()
            .on("ip", "-o", "-4", "addr", "show", "scope", "global", stdout=IP_ADDR_SAMPLE)
            .on("ip", "-o", "-4", "route", "show", "table", "main", stdout=IP_ROUTE_SAMPLE)
            .on("ip", "-o", "-6", "route", "show", "table", "main", stdout="")
        )
        self.assertEqual(detect_lan_ipv4(runner), "192.168.0.34")

    def test_ignores_tunnels_and_docker_when_no_default_route(self):
        only_virtual = """\
3: vd-fin    inet 10.8.1.12/32 scope global vd-fin
4: docker0    inet 172.17.0.1/16 scope global docker0
5: wg0    inet 10.66.66.2/32 scope global wg0
"""
        runner = (
            FakeRunner()
            .on("ip", "-o", "-4", "addr", "show", "scope", "global", stdout=only_virtual)
            .on("ip", "-o", "-4", "route", "show", "table", "main", stdout="")
            .on("ip", "-o", "-6", "route", "show", "table", "main", stdout="")
        )
        self.assertIsNone(detect_lan_ipv4(runner))


class LanImportPluginTest(unittest.TestCase):
    def setUp(self) -> None:
        binaries = FakeBinaries({"awg": "/bin/awg", "awg-quick": None, "sing-box": None})
        self.runner = (
            FakeRunner()
            .on("/bin/awg", "show", "interfaces", stdout="")
            .on("ip", "-o", "-4", "addr", "show", "scope", "global",
                stdout="2: wlan0    inet 127.0.0.1/8 scope global wlan0\n")
            .on("ip", "-o", "-4", "route", "show", "table", "main",
                stdout="default via 127.0.0.1 dev wlan0 metric 100\n")
            .on("ip", "-o", "-6", "route", "show", "table", "main", stdout="")
        )
        base = tmpdir("lan-import")
        self.plugin = Plugin(Deps(
            binary_manager=binaries,
            config_manager=make_configs(),
            service_manager=ServiceManager(binaries, self.runner),
            singbox_manager=SingBoxManager(binaries, SingBoxPaths(run_dir=f"{base}/run", log_dir=base), self.runner),
            settings=Settings(f"{base}/settings.json"),
            runner=self.runner,
            diagnostics=Diagnostics(),
        ))
        # Bind to loopback on an ephemeral port in unit tests.
        self.plugin.lan_import.bind_host = "127.0.0.1"
        self.plugin.lan_import.preferred_port = 0

    def tearDown(self) -> None:
        run(self.plugin.stop_lan_import())

    def test_start_rejects_bad_token_and_imports_via_http(self):
        started = run(self.plugin.start_lan_import())
        self.assertTrue(started["success"], started)
        self.assertTrue(started["active"])
        self.assertFalse(started["vpn_active"])
        url = started["url"]
        base_url = f"http://127.0.0.1:{started['port']}"

        # Wrong / missing token -> 404.
        self.assertEqual(http_req(f"{base_url}/")[0], 404)
        self.assertEqual(http_req(f"{base_url}/wrong/inspect", {"text": CONF})[0], 404)

        # Valid token serves HTML with Wi-Fi / no-VPN warning.
        code, html = http_req(url)
        self.assertEqual(code, 200)
        self.assertIn("Wi-Fi", html)
        self.assertIn("VPN", html)

        # Inspect AWG config.
        code, body = http_req(f"{url}/inspect", {"text": CONF})
        self.assertEqual(code, 200)
        inspected = json.loads(body)
        self.assertTrue(inspected["success"])
        self.assertEqual(inspected["kind"], "awg")
        self.assertTrue(inspected["mtu_warning"])

        # Import AWG config with MTU 1280.
        code, body = http_req(f"{url}/import", {"name": "phone1", "text": CONF, "mtu": 1280})
        self.assertEqual(code, 200)
        imported = json.loads(body)
        self.assertTrue(imported["success"], imported)

        # Status reflects imported config, and config is stored.
        status = run(self.plugin.get_lan_import_status())
        self.assertEqual([item["name"] for item in status["imported"]], ["phone1"])
        self.assertIn("MTU = 1280", run(self.plugin.get_vpn_config("phone1")))

        # Stop closes the server.
        run(self.plugin.stop_lan_import())
        self.assertFalse(run(self.plugin.get_lan_import_status())["active"])

    def test_rejects_oversized_payload(self):
        import http.client

        started = run(self.plugin.start_lan_import())
        conn = http.client.HTTPConnection("127.0.0.1", int(started["port"]), timeout=5)
        try:
            conn.putrequest("POST", f"/{started['token']}/inspect")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(3 * 1024 * 1024))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
        finally:
            conn.close()

    def test_idle_timeout_stops_server(self):
        now = [100.0]
        srv = LanImportServer(
            runner=self.runner,
            inspect_fn=lambda text: {"success": True},
            import_fn=lambda name, text, mtu, server: {"success": True},
            vpn_state_fn=lambda: None,
            preferred_port=0,
            bind_host="127.0.0.1",
            idle_timeout_sec=10.0,
            clock=lambda: now[0],
        )
        res = srv.start()
        self.assertTrue(res["success"])
        now[0] = 115.0
        srv.check_idle()
        self.assertFalse(srv.status()["active"])

    def test_unload_stops_lan_import(self):
        started = run(self.plugin.start_lan_import())
        self.assertTrue(started["active"])
        run(self.plugin._unload())
        self.assertFalse(run(self.plugin.get_lan_import_status())["active"])


if __name__ == "__main__":
    unittest.main()
