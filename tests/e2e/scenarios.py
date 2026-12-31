"""End-to-end scenarios; run by tests/e2e/run.sh inside a privileged container.

The plugin runs for real (real binaries, routes, TUN); calls go through the
RPC methods exactly as the frontend makes them. "Where did traffic exit" is
checked with the echo server in the srv netns, which answers with the
client address it sees:
  10.99.0.1 / 10.98.0.1  direct (no VPN)
  10.66.66.2             through AWG
  198.51.100.1           through the VLESS server (its direct outbound
                         reaches the echo address inside the same netns)
"""

import asyncio
import base64
import os
import subprocess
import time
import unittest
from typing import Callable, List, Optional

import tests.fakes  # noqa: F401  (fake decky)
from main import Plugin

CFG = os.environ.get("E2E_CONFIGS", "/work/e2e-configs")
ECHO = "http://198.51.100.1:8080/"
DIRECT = {"10.99.0.1", "10.98.0.1"}  # home / hotspot address
VIA_AWG = "10.66.66.2"
VIA_VLESS = "198.51.100.1"


def run(coro):
    return asyncio.run(coro)


def sh(*argv: str) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=False).stdout


def exit_ip(timeout: float = 5) -> Optional[str]:
    r = subprocess.run(["curl", "-sS", "--max-time", str(timeout), ECHO], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def wait_for(fn: Callable[[], bool], timeout: float = 30, step: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if fn():
            return True
        time.sleep(step)
    return False


def ping(target: str = "10.66.66.1") -> bool:
    return subprocess.run(["ping", "-c1", "-W2", target], capture_output=True).returncode == 0


def wait_exit(expected: str, timeout: float = 30) -> Optional[str]:
    last: List[Optional[str]] = [None]

    def check() -> bool:
        last[0] = exit_ip(3)
        return last[0] == expected
    wait_for(check, timeout)
    return last[0]


HOME = ("10.99.0.1/24", "10.99.0.2")
HOTSPOT = ("10.98.0.1/24", "10.98.0.2")


def switch_network(to_hotspot: bool) -> None:
    """Join another Wi-Fi: same wlan0, new address and gateway."""
    (old_addr, _), (new_addr, new_gw) = (HOME, HOTSPOT) if to_hotspot else (HOTSPOT, HOME)
    sh("ip", "addr", "del", old_addr, "dev", "wlan0")
    sh("ip", "addr", "replace", new_addr, "dev", "wlan0")
    sh("ip", "route", "replace", "default", "via", new_gw, "dev", "wlan0", "metric", "100")


def switch_router(to_new: bool) -> None:
    """Another Wi-Fi with the *same* subnet but a different router
    (both 10.99.0.0/24): the kernel keeps routes via the old gateway."""
    if to_new:
        sh("ip", "-n", "srv", "addr", "add", "10.99.0.254/24", "dev", "s0")
        sh("ip", "-n", "srv", "addr", "del", "10.99.0.2/24", "dev", "s0")
        sh("ip", "route", "replace", "default", "via", "10.99.0.254", "dev", "wlan0", "metric", "100")
    else:
        sh("ip", "-n", "srv", "addr", "add", "10.99.0.2/24", "dev", "s0")
        sh("ip", "-n", "srv", "addr", "del", "10.99.0.254/24", "dev", "s0")
        sh("ip", "route", "replace", "default", "via", "10.99.0.2", "dev", "wlan0", "metric", "100")
    sh("ip", "-n", "srv", "route", "replace", "10.99.0.0/24", "dev", "s0", "src", "203.0.113.1")
    sh("ip", "neigh", "flush", "dev", "wlan0")


class E2E(unittest.TestCase):
    plugin: Plugin

    @classmethod
    def setUpClass(cls) -> None:
        cls.plugin = Plugin()
        for name, file in (("full", "full.conf"), ("split", "split.conf"),
                           ("vtcp", "vless-tcp.txt"), ("vws", "vless-ws.txt"),
                           ("hy2", "hysteria2.txt")):
            r = run(cls.plugin.import_vpn_config(name, os.path.join(CFG, file)))
            assert r["success"], r

    def setUp(self) -> None:
        switch_network(to_hotspot=False)
        self.assertIn(exit_ip(), DIRECT, "baseline: traffic must go direct before each test")

    def tearDown(self) -> None:
        for c in run(self.plugin.list_configs_with_status()):
            if c["active"]:
                run(self.plugin.vpn_stop_config(c["name"]))
        if "10.99.0.254" in sh("ip", "-n", "srv", "addr", "show", "dev", "s0"):
            switch_router(to_new=False)
        switch_network(to_hotspot=False)

    def start(self, name: str) -> None:
        r = run(self.plugin.vpn_start_config({"config_name": name}))
        self.assertTrue(r["success"], r.get("error"))

    def active(self):
        return [c["name"] for c in run(self.plugin.list_configs_with_status()) if c["active"]]

    # ── AWG ──────────────────────────────────────────────────────────
    def test_awg_full_tunnel(self):
        self.start("full")
        self.assertEqual(self.active(), ["full"])
        self.assertEqual(wait_exit(VIA_AWG), VIA_AWG)
        # Full tunnel: no endpoint pin (it would break after a network change).
        self.assertFalse(os.path.exists("/var/run/awg-quick/vd-full.endpoint-routes"))

        status = run(self.plugin.get_connection_status())
        self.assertEqual(status["name"], "full")
        self.assertIn("10.66.66.2/32", status["addresses"])
        self.assertIsNotNone(status["latest_handshake"])

        run(self.plugin.vpn_stop_config("full"))
        self.assertIn(exit_ip(), DIRECT)

    def test_awg_full_tunnel_survives_network_change(self):
        self.start("full")
        self.assertEqual(wait_exit(VIA_AWG), VIA_AWG)
        switch_network(to_hotspot=True)
        # WireGuard roams by itself as long as nothing is pinned to the old gateway.
        self.assertEqual(wait_exit(VIA_AWG, timeout=40), VIA_AWG)

    def test_awg_full_tunnel_survives_router_change(self):
        """Regression for the endpoint pin: with a pin via the old router
        the full tunnel's own packets go nowhere."""
        self.start("full")
        self.assertEqual(wait_exit(VIA_AWG), VIA_AWG)
        switch_router(to_new=True)
        self.assertEqual(wait_exit(VIA_AWG, timeout=40), VIA_AWG)

    def test_awg_split_tunnel_repinned_after_router_change(self):
        self.start("split")
        self.assertTrue(wait_for(ping, 20))
        switch_router(to_new=True)
        self.assertIn("via 10.99.0.2", sh("ip", "route", "show", "203.0.113.1/32"))  # stale pin kept
        self.assertFalse(ping())
        self.plugin.watcher.tick()
        self.assertIn("203.0.113.1 via 10.99.0.254 dev wlan0", sh("ip", "route", "show", "203.0.113.1/32"))
        self.assertTrue(wait_for(ping, 40), "tunnel did not recover after re-pin")

    def test_awg_split_tunnel_repinned_after_network_change(self):
        self.start("split")
        pins = "/var/run/awg-quick/vd-split.endpoint-routes"
        self.assertTrue(os.path.exists(pins))
        self.assertIn("203.0.113.1 via 10.99.0.2 dev wlan0", sh("ip", "route", "show", "203.0.113.1/32"))
        self.assertTrue(wait_for(ping, 20))

        switch_network(to_hotspot=True)
        # The pin still points at the home gateway (or is gone and the endpoint
        # falls into 203.0.113.0/24 -> the tunnel itself). Either way: dead.
        self.assertNotIn("via 10.98.0.2", sh("ip", "route", "show", "203.0.113.1/32"))
        self.assertFalse(ping(), "expected the tunnel to be broken before the watcher runs")
        self.plugin.watcher.tick()
        self.assertIn("203.0.113.1 via 10.98.0.2 dev wlan0", sh("ip", "route", "show", "203.0.113.1/32"))
        self.assertTrue(wait_for(ping, 40), "tunnel did not recover after re-pin")

    # ── VLESS ────────────────────────────────────────────────────────
    def test_vless_tcp_by_hostname(self):
        self.start("vtcp")  # server given as vless.test -> resolved before the TUN is up
        self.assertTrue(os.path.exists("/sys/class/net/vd-vtcp"))
        self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
        run(self.plugin.vpn_stop_config("vtcp"))
        self.assertTrue(wait_for(lambda: not os.path.exists("/sys/class/net/vd-vtcp"), 15))
        self.assertIn(exit_ip(), DIRECT)

    def test_vless_ws_with_early_data(self):
        self.start("vws")
        self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)

    def test_hysteria2_tunnel_with_salamander_obfs(self):
        self.start("hy2")
        self.assertTrue(os.path.exists("/sys/class/net/vd-hy2"))
        self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
        run(self.plugin.vpn_stop_config("hy2"))
        self.assertTrue(wait_for(lambda: not os.path.exists("/sys/class/net/vd-hy2"), 15))
        self.assertIn(exit_ip(), DIRECT)

    def test_diagnostics_reports_ok_and_failure_accurately(self):
        probes = run(self.plugin.diagnose_connectivity([
            {"name": "Echo OK", "kind": "http", "url": ECHO},
            {"name": "Dead Port", "kind": "http", "url": "http://198.51.100.1:8089/"},
        ]))
        by_name = {p["name"]: p for p in probes}
        self.assertTrue(by_name["Echo OK"]["ok"], by_name["Echo OK"])
        self.assertIsNotNone(by_name["Echo OK"]["latency_ms"])
        self.assertFalse(by_name["Dead Port"]["ok"], by_name["Dead Port"])
        self.assertIsNone(by_name["Dead Port"]["latency_ms"])

    def test_subscription_pick_server_and_follow_rotation(self):
        path = os.path.join(CFG, "subscription.txt")
        inspected = run(self.plugin.inspect_import(path))
        self.assertEqual(inspected["servers"], ["Amsterdam TCP", "Frankfurt WS"])
        self.assertTrue(run(self.plugin.import_vpn_config("sub", path, None, "Frankfurt WS"))["success"])
        label = {c["name"]: c["label"] for c in run(self.plugin.list_configs_with_status())}["sub"]
        self.assertEqual(label, "Subscription · Frankfurt WS")

        self.start("sub")
        self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
        run(self.plugin.vpn_stop_config("sub"))

        # The panel rotates the server: same name, now the TCP inbound.
        sub_file = os.path.join(CFG, "sub", "s")
        with open(sub_file) as f:
            original = f.read()
        try:
            links = base64.b64decode(original).decode().splitlines()
            rotated = [links[0], links[0].split("#")[0] + "#Frankfurt WS"]
            with open(sub_file, "w") as f:
                f.write(base64.b64encode("\n".join(rotated).encode()).decode())
            self.start("sub")
            self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
            stored = run(self.plugin.get_vpn_config("sub"))
            self.assertIn(":8443?", stored)  # picked up the rotated link
        finally:
            with open(sub_file, "w") as f:
                f.write(original)

    def test_subscription_ping_sort_and_persistence(self):
        path = os.path.join(CFG, "subscription-ping.txt")
        self.assertTrue(run(self.plugin.import_vpn_config("subping", path))["success"])
        try:
            res = run(self.plugin.ping_subscription_servers({"name": "subping", "probe_url": ECHO}))
            self.assertTrue(res["success"], res)
            items = {i["name"]: i for i in res["items"]}

            # Fast TCP and Fast HY2 must both succeed and beat Slow TCP (250ms relay).
            self.assertIsNotNone(items["Fast TCP"]["latency_ms"])
            self.assertIsNotNone(items["Fast HY2"]["latency_ms"])
            self.assertIsNotNone(items["Slow TCP"]["latency_ms"])
            self.assertLess(items["Fast TCP"]["latency_ms"], items["Slow TCP"]["latency_ms"])
            self.assertLess(items["Fast HY2"]["latency_ms"], items["Slow TCP"]["latency_ms"])
            self.assertGreaterEqual(items["Slow TCP"]["latency_ms"], 200)

            # Both Dead Port AND Bad UUID (open port, invalid credential) must fail real probe.
            self.assertIsNone(items["Dead Port"]["latency_ms"])
            self.assertIsNone(items["Bad UUID"]["latency_ms"])

            # Sorted fastest-first; fastest two are Fast TCP and Fast HY2, followed by Slow TCP.
            self.assertEqual(set(res["servers"][:2]), {"Fast TCP", "Fast HY2"})
            self.assertEqual(res["servers"][2], "Slow TCP")
            self.assertIn(res["fastest"], {"Fast TCP", "Fast HY2"})

            # Switch to fastest and verify persistence across Plugin reload + real tunnel traffic.
            self.assertTrue(run(self.plugin.set_subscription_server("subping", res["fastest"]))["success"])
            reloaded = Plugin()
            cached = run(reloaded.get_subscription_servers("subping"))
            self.assertEqual(set(cached["servers"][:2]), {"Fast TCP", "Fast HY2"})
            self.assertEqual(cached["current"], res["fastest"])

            self.start("subping")
            self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)

            # Active-VPN bypass: pinging while a tunnel is already up must bind underlay wlan0
            # and still measure real server latency accurately.
            res_while_up = run(self.plugin.ping_subscription_servers({"name": "subping", "probe_url": ECHO}))
            self.assertTrue(res_while_up["success"], res_while_up)
            items_up = {i["name"]: i for i in res_while_up["items"]}
            self.assertIsNotNone(items_up["Fast TCP"]["latency_ms"])
            self.assertIsNone(items_up["Dead Port"]["latency_ms"])
        finally:
            run(self.plugin.delete_vpn_config("subping"))

    # ── switching / lifecycle ───────────────────────────────────────
    def test_switching_between_awg_and_vless(self):
        self.start("full")
        self.assertEqual(wait_exit(VIA_AWG), VIA_AWG)
        self.start("vtcp")
        self.assertEqual(self.active(), ["vtcp"])
        self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
        self.start("split")
        self.assertEqual(self.active(), ["split"])
        self.assertIn(exit_ip(), DIRECT)  # split tunnel: echo server isn't in AllowedIPs

    def test_singbox_survives_plugin_reload(self):
        self.start("vtcp")
        reloaded = Plugin()
        self.assertEqual([c["name"] for c in run(reloaded.list_configs_with_status()) if c["active"]], ["vtcp"])
        self.assertTrue(run(reloaded.vpn_stop_config("vtcp"))["success"])
        self.assertIn(exit_ip(), DIRECT)

    def test_delete_running_config(self):
        r = run(self.plugin.import_vpn_config("tmp", os.path.join(CFG, "full.conf")))
        self.assertTrue(r["success"])
        self.start("tmp")
        self.assertTrue(run(self.plugin.delete_vpn_config({"name": "tmp"}))["success"])
        self.assertNotIn("vd-tmp", sh("ip", "link"))
        self.assertIn(exit_ip(), DIRECT)

    # ── LAN / QR import ──────────────────────────────────────────────
    def test_lan_import_from_phone_or_pc(self):
        import json as _json

        started = run(self.plugin.start_lan_import())
        self.assertTrue(started["success"], started)
        try:
            self.assertEqual(started["host"], "10.99.0.1")
            self.assertFalse(started["vpn_active"])
            url = started["url"]
            base = f"http://{started['host']}:{started['port']}"

            # Request from srv netns (simulating a phone/PC on the same Wi-Fi).
            bad_code = sh("ip", "netns", "exec", "srv", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                          f"{base}/badtoken")
            self.assertEqual(bad_code.strip(), "404")

            page = sh("ip", "netns", "exec", "srv", "curl", "-sS", "--max-time", "5", url)
            self.assertIn("Wi-Fi", page)

            with open(os.path.join(CFG, "vless-tcp.txt")) as f:
                vless_link = f.read().strip()

            inspected = _json.loads(sh(
                "ip", "netns", "exec", "srv", "curl", "-sS", "--max-time", "5",
                "-H", "Content-Type: application/json",
                "-d", _json.dumps({"text": vless_link}),
                f"{url}/inspect",
            ))
            self.assertTrue(inspected["success"], inspected)
            self.assertEqual(inspected["kind"], "vless")

            imported = _json.loads(sh(
                "ip", "netns", "exec", "srv", "curl", "-sS", "--max-time", "5",
                "-H", "Content-Type: application/json",
                "-d", _json.dumps({"name": "lanvless", "text": vless_link}),
                f"{url}/import",
            ))
            self.assertTrue(imported["success"], imported)

            status = run(self.plugin.get_lan_import_status())
            self.assertEqual([i["name"] for i in status["imported"]], ["lanvless"])
            names = [c["name"] for c in run(self.plugin.list_configs_with_status())]
            self.assertIn("lanvless", names)

            # While a VPN is active, status reports vpn_active=True so UI warns the user.
            self.start("lanvless")
            self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)
            vpn_status = run(self.plugin.get_lan_import_status())
            self.assertTrue(vpn_status["vpn_active"])
            self.assertEqual(vpn_status["active_config"], "lanvless")
        finally:
            run(self.plugin.stop_lan_import())
            run(self.plugin.delete_vpn_config("lanvless"))
        self.assertFalse(run(self.plugin.get_lan_import_status())["active"])

    # ── In-app updater & install.sh ──────────────────────────────────
    def test_updater_and_install_script(self):
        import json as _json
        import shutil
        import tempfile
        import zipfile
        from vpn_deck.updater import PluginUpdater

        tmp = tempfile.mkdtemp(prefix="e2e-upd-")
        plugin_dir = os.path.join(tmp, "vpn-deck")
        os.makedirs(os.path.join(plugin_dir, "dist"))
        os.makedirs(os.path.join(plugin_dir, "bin"))
        with open(os.path.join(plugin_dir, "package.json"), "w") as f:
            _json.dump({"name": "vpn-deck", "version": "3.1.0"}, f)
        with open(os.path.join(plugin_dir, "plugin.json"), "w") as f:
            _json.dump({"name": "vpn-deck"}, f)
        with open(os.path.join(plugin_dir, "main.py"), "w") as f:
            f.write("# v3.1.0\n")

        # Serve mock GitHub release JSON + valid plugin zip from srv netns HTTP server (:8081).
        release_zip = os.path.join(CFG, "sub", "vpn-deck-release.zip")
        release_json = os.path.join(CFG, "sub", "latest.json")
        try:
            with zipfile.ZipFile(release_zip, "w") as zf:
                zf.writestr("vpn-deck/plugin.json", _json.dumps({"name": "vpn-deck"}))
                zf.writestr("vpn-deck/package.json", _json.dumps({"name": "vpn-deck", "version": "4.0.0"}))
                zf.writestr("vpn-deck/main.py", "# v4.0.0\n")
                zf.writestr("vpn-deck/dist/index.js", "// v4\n")
                zf.writestr("vpn-deck/py_modules/vpn_deck/__init__.py", "")
                zf.writestr("vpn-deck/bin/awg-quick", "#!/bin/sh\n")
                zf.writestr("vpn-deck/bin/awg", "#!/bin/sh\n")
                zf.writestr("vpn-deck/bin/amneziawg-go", "#!/bin/sh\n")
                zf.writestr("vpn-deck/bin/sing-box", "#!/bin/sh\n")
            with open(release_json, "w") as f:
                _json.dump({
                    "tag_name": "v4.0.0",
                    "html_url": "http://198.51.100.1:8081/release",
                    "body": "Test release",
                    "assets": [
                        {"name": "vpn-deck.zip", "browser_download_url": "http://198.51.100.1:8081/vpn-deck-release.zip"},
                    ],
                }, f)

            restarted: List[bool] = []
            orig_updater = self.plugin.updater
            self.plugin.updater = PluginUpdater(
                runner=self.plugin.runner,
                plugin_dir=plugin_dir,
                releases_api_url="http://198.51.100.1:8081/latest.json",
                restart_fn=lambda: restarted.append(True),
            )
            try:
                # Start VPN first: updater must download while VPN is up, then stop VPN cleanly
                # while keeping last_active so restore_on_boot brings it back after restart.
                self.start("vtcp")
                self.assertEqual(wait_exit(VIA_VLESS), VIA_VLESS)

                checked = run(self.plugin.check_for_updates(True))
                self.assertTrue(checked["success"], checked)
                self.assertTrue(checked["update_available"])
                self.assertEqual(checked["latest_version"], "4.0.0")

                installed = run(self.plugin.install_update())
                self.assertTrue(installed["success"], installed)
                self.assertEqual(restarted, [True])
                self.assertEqual(self.active(), [])
                self.assertEqual(self.plugin.settings.get("last_active"), "vtcp")
                with open(os.path.join(plugin_dir, "package.json")) as f:
                    self.assertEqual(_json.load(f)["version"], "4.0.0")
            finally:
                self.plugin.updater = orig_updater

            # Verify one-liner install.sh against the same mock zip into an isolated HOME.
            fake_home = os.path.join(tmp, "home")
            os.makedirs(os.path.join(fake_home, "homebrew", "plugins"))
            env = dict(os.environ, HOME=fake_home, VPN_DECK_ZIP_URL="http://198.51.100.1:8081/vpn-deck-release.zip",
                       VPN_DECK_SKIP_RESTART="1")
            res = subprocess.run(["bash", os.path.join(os.getcwd(), "install.sh")],
                                 env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            installed_pkg = os.path.join(fake_home, "homebrew", "plugins", "vpn-deck", "package.json")
            self.assertTrue(os.path.isfile(installed_pkg))
            with open(installed_pkg) as f:
                self.assertEqual(_json.load(f)["version"], "4.0.0")
        finally:
            for p in (release_zip, release_json):
                if os.path.exists(p):
                    os.unlink(p)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
