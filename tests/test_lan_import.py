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

        # Valid token serves HTML with Wi-Fi / no-VPN warning and HTTP clipboard fallback.
        code, html = http_req(url)
        self.assertEqual(code, 200)
        self.assertIn("Wi-Fi", html)
        self.assertIn("VPN", html)
        self.assertIn("pasteHint", html)
        self.assertIn('addEventListener("paste"', html)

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
            inspect_fn=lambda text, filename: {"success": True},
            import_fn=lambda name, text, mtu, server, overwrite, is_cancelled: {"success": True},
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

    def test_rejects_awg_hooks_over_lan(self):
        started = run(self.plugin.start_lan_import())
        url = started["url"]
        hooked_conf = CONF.replace("[Interface]\n", "[Interface]\nPostUp = /bin/sh -c id\n")
        code, body = http_req(f"{url}/inspect", {"text": hooked_conf})
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)["success"])
        code, body = http_req(f"{url}/import", {"name": "evil", "text": hooked_conf})
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(body)["success"])
        self.assertIsNone(run(self.plugin.get_vpn_config("evil")))

    def test_rejects_cross_origin_non_json_and_unicode_content_length(self):
        import http.client

        started = run(self.plugin.start_lan_import())
        port = int(started["port"])
        token = started["token"]

        # Non-JSON Content-Type -> 415.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", f"/{token}/inspect", body='{"text":"x"}', headers={"Content-Type": "text/plain"})
            self.assertEqual(conn.getresponse().status, 415)
        finally:
            conn.close()

        # Cross-origin Origin -> 403.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request(
                "POST",
                f"/{token}/inspect",
                body='{"text":"x"}',
                headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            )
            self.assertEqual(conn.getresponse().status, 403)
        finally:
            conn.close()

        # Non-ASCII digit Content-Length -> 400 (must not crash handler).
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.putrequest("POST", f"/{token}/inspect")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", "²")
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, 400)
        finally:
            conn.close()

    def test_rate_limits_bad_tokens(self):
        started = run(self.plugin.start_lan_import())
        base_url = f"http://127.0.0.1:{started['port']}"
        codes = [http_req(f"{base_url}/bad{i}")[0] for i in range(17)]
        self.assertIn(429, codes)

    def test_lan_import_requires_confirmation_before_overwrite_and_disambiguates_filenames(self):
        started = run(self.plugin.start_lan_import())
        url = started["url"]

        # First file with long prefix gets clean suggested name and imports.
        code, body = http_req(f"{url}/inspect", {"text": CONF, "filename": "amneziawg-server-01.conf"})
        self.assertEqual(code, 200)
        name1 = json.loads(body)["suggested_name"]
        self.assertLessEqual(len(name1), 12)
        code, body = http_req(f"{url}/import", {"name": name1, "text": CONF, "mtu": 1280})
        self.assertTrue(json.loads(body)["success"])

        # Second file with identical 12-char prefix gets a distinct suggested name!
        code, body = http_req(f"{url}/inspect", {"text": CONF, "filename": "amneziawg-server-02.conf"})
        self.assertEqual(code, 200)
        name2 = json.loads(body)["suggested_name"]
        self.assertNotEqual(name1, name2)
        self.assertLessEqual(len(name2), 12)

        # Attempting to import with the existing name without overwrite=True is rejected cleanly.
        code, body = http_req(f"{url}/import", {"name": name1, "text": CONF, "mtu": 1280})
        res = json.loads(body)
        self.assertFalse(res["success"])
        self.assertTrue(res.get("exists"))

        # Explicit overwrite=True succeeds.
        code, body = http_req(f"{url}/import", {"name": name1, "text": CONF, "mtu": 1280, "overwrite": True})
        self.assertTrue(json.loads(body)["success"])

    def test_parallel_lan_imports_with_same_name_do_not_overwrite_without_confirmation(self):
        import threading

        started = run(self.plugin.start_lan_import())
        url = started["url"]
        barrier = threading.Barrier(2)
        results: list[dict[str, Any]] = []

        def worker(tag: str) -> None:
            barrier.wait()
            _, body = http_req(f"{url}/import", {"name": "race", "text": CONF.replace("Jc = 4", f"Jc = {tag}"), "mtu": 1280})
            results.append(json.loads(body))

        t1 = threading.Thread(target=worker, args=("4",))
        t2 = threading.Thread(target=worker, args=("5",))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        successes = [r for r in results if r.get("success")]
        conflicts = [r for r in results if not r.get("success") and r.get("exists")]
        self.assertEqual(len(successes), 1, results)
        self.assertEqual(len(conflicts), 1, results)

    def test_failed_stop_of_active_tunnel_does_not_overwrite_config(self):
        from unittest import mock
        from vpn_deck.models import OpResult

        self.assertTrue(run(self.plugin.import_text("live", CONF))["success"])
        orig_content = run(self.plugin.get_vpn_config("live"))
        vless_link = "vless://11111111-2222-3333-4444-555555555555@198.51.100.10:443?type=tcp#x"

        with mock.patch.object(self.plugin.controller, "running_interfaces", return_value=["vd-live"]), \
             mock.patch.object(self.plugin.controller.backends[self.plugin.config_manager.find("live").kind],  # type: ignore[union-attr]
                               "stop", return_value=OpResult.fail("busy")):
            res = run(self.plugin.import_text("live", vless_link))

        self.assertFalse(res["success"])
        self.assertIn("busy", res["error"])
        # Original AWG config must remain intact on disk.
        self.assertEqual(run(self.plugin.get_vpn_config("live")), orig_content)

    def test_slow_lan_import_cancelled_when_session_closes_does_not_save_or_leak(self):
        import threading

        started = run(self.plugin.start_lan_import())
        url = started["url"]
        entered = threading.Event()
        release = threading.Event()
        orig_fetch = self.plugin.fetch

        def slow_fetch(sub_url: str) -> str:
            entered.set()
            release.wait(timeout=5)
            return "vless://11111111-2222-3333-4444-555555555555@198.51.100.10:443?type=tcp#SlowSrv"

        self.plugin.fetch = slow_fetch
        try:
            response_holder: list[dict[str, Any]] = []

            def do_import() -> None:
                _, body = http_req(f"{url}/import", {"name": "ghost", "text": "https://sub.example/slow"})
                response_holder.append(json.loads(body))

            t = threading.Thread(target=do_import)
            t.start()
            self.assertTrue(entered.wait(timeout=5))

            # Close QR modal and open a brand new session while the old import is still fetching.
            run(self.plugin.stop_lan_import())
            restarted = run(self.plugin.start_lan_import())
            self.assertTrue(restarted["active"])

            # Now let the slow fetch from session 1 finish.
            release.set()
            t.join(timeout=5)
        finally:
            self.plugin.fetch = orig_fetch

        self.assertEqual(len(response_holder), 1)
        self.assertFalse(response_holder[0]["success"])
        self.assertIsNone(run(self.plugin.get_vpn_config("ghost")))
        self.assertEqual(run(self.plugin.get_lan_import_status())["imported"], [])

    def test_unload_stops_lan_import(self):
        started = run(self.plugin.start_lan_import())
        self.assertTrue(started["active"])
        run(self.plugin._unload())
        self.assertFalse(run(self.plugin.get_lan_import_status())["active"])


if __name__ == "__main__":
    unittest.main()
