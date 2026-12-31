import base64
import os
import unittest
from typing import List

from tests.fakes import FakeRunner, tmpdir
from tests.test_tunnels import make_configs
from vpn_deck.errors import ConfigImportError
from vpn_deck.importer import plan_import
from vpn_deck.models import ConfigKind, OpResult
from vpn_deck.settings import Settings
from vpn_deck.subscription import Server, SubscriptionConfig, curl_fetcher, parse_subscription, refresh
from vpn_deck.tunnels import SingBoxBackend

UUID = "11111111-2222-3333-4444-555555555555"
NL = f"vless://{UUID}@nl.example:443?type=tcp&security=reality&pbk=k&flow=xtls-rprx-vision#%F0%9F%87%B3%F0%9F%87%B1%20Amsterdam"
DE = f"vless://{UUID}@de.example:443?type=tcp&security=reality&pbk=k#Frankfurt"
URL = "https://sub.example/s/token"


def b64(text: str, urlsafe: bool = False) -> str:
    enc = base64.urlsafe_b64encode if urlsafe else base64.b64encode
    return enc(text.encode()).decode()


class ParseTest(unittest.TestCase):
    def test_base64_and_plain(self):
        hy2 = "hy2://pass123@hy2.example:8443/?sni=hy2.example&obfs=salamander&obfs-password=ob#Tokyo%20HY2"
        body = f"{NL}\nvmess://eyJhZGQiOiJ4In0=\n{DE}\n{hy2}\n"
        for variant in (body, b64(body), b64(body, urlsafe=True), b64(body)[:40] + "\n" + b64(body)[40:]):
            with self.subTest(variant=variant[:20]):
                servers = parse_subscription(variant)
                self.assertEqual([s.name for s in servers], ["🇳🇱 Amsterdam", "Frankfurt", "Tokyo HY2"])  # vmess skipped
                self.assertEqual(servers[1].link, DE)
                self.assertEqual(servers[2].link, hy2)

    def test_unnamed_servers_get_numbers(self):
        self.assertEqual(parse_subscription(f"vless://{UUID}@h:1?type=tcp")[0].name, "Server 1")

    def test_comments_bom_and_duplicate_names_disambiguated(self):
        body = (
            "\ufeff#profile-title: My Sub\n"
            "#subscription-userinfo: upload=0\n"
            f"{DE}\n"
            f"{DE.replace('de.example', 'de2.example')}\n"
            f"vless://{UUID}@a.example:443?type=tcp#Server 1\n"
            f"vless://{UUID}@b.example:443?type=tcp\n"
        )
        servers = parse_subscription(body)
        self.assertEqual([s.name for s in servers], ["Frankfurt", "Frankfurt (2)", "Server 1", "Server 4"])

    def test_xray_json_subscription_array_and_object(self):
        import json

        xray_payload = [
            {
                "remarks": "NL Reality",
                "outbounds": [
                    {
                        "protocol": "vless",
                        "settings": {
                            "vnext": [
                                {
                                    "address": "nl.example",
                                    "port": 443,
                                    "users": [{"id": UUID, "flow": "xtls-rprx-vision", "encryption": "none"}],
                                }
                            ]
                        },
                        "streamSettings": {
                            "network": "tcp",
                            "security": "reality",
                            "realitySettings": {
                                "publicKey": "PUBKEY123",
                                "shortId": "abcd",
                                "serverName": "www.microsoft.com",
                                "fingerprint": "chrome",
                            },
                        },
                    }
                ],
            }
        ]
        raw_json = json.dumps(xray_payload)
        for body in (raw_json, b64(raw_json)):
            servers = parse_subscription(body)
            self.assertEqual(len(servers), 1)
            self.assertEqual(servers[0].name, "NL Reality")
            self.assertIn(f"vless://{UUID}@nl.example:443?", servers[0].link)
            self.assertIn("pbk=PUBKEY123", servers[0].link)
            self.assertIn("sid=abcd", servers[0].link)
            self.assertIn("sni=www.microsoft.com", servers[0].link)

    def test_loads_rejects_non_dict_json(self):
        with self.assertRaises(ValueError):
            SubscriptionConfig.loads("[]")

    def test_errors(self):
        for body in ("", "<html>login</html>", b64("vmess://x\ntrojan://y"), '{"outbounds": []}'):
            with self.subTest(body=body[:20]):
                with self.assertRaises(ConfigImportError):
                    parse_subscription(body)


class ImportTest(unittest.TestCase):
    def fetch(self, url: str) -> str:
        self.assertEqual(url, URL)
        return b64(f"{NL}\n{DE}")

    def test_plan_defaults_to_first_server(self):
        plan = plan_import(URL + "\n", fetch=self.fetch)
        self.assertIs(plan.kind, ConfigKind.SUBSCRIPTION)
        self.assertEqual(plan.servers, ("🇳🇱 Amsterdam", "Frankfurt"))
        stored = SubscriptionConfig.loads(plan.content)
        self.assertEqual((stored.url, stored.server, stored.link), (URL, "🇳🇱 Amsterdam", NL))
        self.assertEqual([s.name for s in stored.servers], ["🇳🇱 Amsterdam", "Frankfurt"])

    def test_plan_with_picked_server(self):
        plan = plan_import(URL, server="Frankfurt", fetch=self.fetch)
        self.assertEqual(SubscriptionConfig.loads(plan.content).link, DE)
        with self.assertRaises(ConfigImportError):
            plan_import(URL, server="Tokyo", fetch=self.fetch)

    def test_curl_fetcher(self):
        runner = FakeRunner().on("curl", stdout="BODY")
        self.assertEqual(curl_fetcher(runner)(URL), "BODY")
        argv = runner.calls[0]
        self.assertIn("v2rayN/6.30", argv)
        self.assertIn("--", argv)
        self.assertEqual(argv[-1], URL)
        with self.assertRaises(ConfigImportError):
            curl_fetcher(runner)("file:///etc/shadow")
        with self.assertRaises(ConfigImportError):
            curl_fetcher(FakeRunner().on("curl", rc=22, stderr="404"))(URL)


class RefreshTest(unittest.TestCase):
    def test_hysteria_before_legacy_vless_keeps_selection_and_stats(self):
        link = DE.split("#")[0]
        rotated = link.replace(UUID, "99999999-2222-3333-4444-555555555555")
        body = b64(f"hy2://pass@hy.example:443\n{rotated}\nhysteria2://pass@other.example:443#Frankfurt\n{DE}")
        for name in ("Сервер 1", "Server 1"):
            with self.subTest(name=name):
                old = SubscriptionConfig(
                    URL, name, link, servers=(Server(name, link), Server("Frankfurt", DE)),
                    favorites=(name, "Frankfurt"), pings={name: 42, "Frankfurt": None},
                )
                updated = refresh(SubscriptionConfig.loads(old.dumps()), lambda _: body)
                self.assertEqual((updated.server, updated.link), ("Server 1", rotated))
                self.assertEqual(updated.servers[1], Server("Server 1", rotated))
                self.assertEqual(updated.servers[3], Server("Frankfurt", DE))
                self.assertEqual(updated.favorites, ("Server 1", "Frankfurt"))
                self.assertEqual(updated.pings, {"Server 1": 42, "Frankfurt": None})
                self.assertEqual(SubscriptionConfig.loads(updated.dumps()), updated)

    def test_hysteria_cannot_take_explicit_legacy_name_without_cache(self):
        named = DE.split("#")[0] + "#Сервер%201"
        hy = "hy2://pass@hy.example:443#Сервер%201"
        old = SubscriptionConfig(URL, "Сервер 1", named)
        updated = refresh(SubscriptionConfig.loads(old.dumps()), lambda _: f"{hy}\n{named}")
        self.assertEqual(updated.link, named)
        self.assertEqual(updated.servers[0], Server("Сервер 1 (2)", hy))

    def test_cached_mixed_subscription_keeps_hysteria_choice_after_renumbering(self):
        hy = "hy2://pass@hy.example:443"
        vless = DE.split("#")[0]
        old = SubscriptionConfig(
            URL, "Server 1", hy, servers=(Server("Server 1", hy), Server("Server 2", vless)),
            favorites=("Server 1",), pings={"Server 1": 83, "Server 2": 14},
        )
        rotated = hy.replace("pass", "changed")
        updated = refresh(SubscriptionConfig.loads(old.dumps()), lambda _: f"{rotated}\n{vless}")
        self.assertEqual(updated.link, rotated)
        self.assertEqual(updated.favorites, (updated.server,))
        self.assertEqual(updated.pings, {updated.server: 83, "Server 1": 14})

    def test_adding_same_named_vless_does_not_hijack_selected_hysteria2(self):
        hy = "hy2://pass@hy.example:443#Frankfurt"
        old = SubscriptionConfig(
            URL,
            "Frankfurt",
            hy,
            servers=(Server("Frankfurt", hy),),
            favorites=("Frankfurt",),
            pings={"Frankfurt": 55},
        )
        # Provider adds a VLESS server with the exact same #Frankfurt label.
        updated = refresh(old, lambda _: f"{DE}\n{hy}")
        self.assertEqual(updated.server, "Frankfurt (2)")
        self.assertEqual(updated.link, hy)
        self.assertEqual(updated.favorites, ("Frankfurt (2)",))
        self.assertEqual(updated.pings, {"Frankfurt (2)": 55})

    def test_legacy_unnamed_server_follows_rotation_without_cache(self):
        link = DE.split("#")[0]
        rotated = link.replace("de.example", "new.example")
        cfg = SubscriptionConfig.loads(SubscriptionConfig(URL, "Сервер 2", link).dumps())
        fresh = refresh(cfg, lambda _: f"{NL}\n{rotated}")
        self.assertEqual((fresh.server, fresh.link), ("Server 2", rotated))

    def test_legacy_cached_names_keep_preferences_and_resolve_collisions(self):
        named = NL.split("#")[0] + "#Server%202"
        unnamed = DE.split("#")[0]
        legacy = SubscriptionConfig(
            URL, "Сервер 2", unnamed,
            servers=(Server("Server 2", named), Server("Сервер 2", unnamed)),
            pings={"Server 2": None, "Сервер 2": 18}, favorites=("Сервер 2",),
        )
        cfg = SubscriptionConfig.loads(legacy.dumps())
        self.assertEqual(cfg.servers, tuple(parse_subscription(f"{named}\n{unnamed}")))
        self.assertEqual(cfg.server, "Server 2 (2)")
        self.assertEqual(cfg.favorites, ("Server 2 (2)",))
        self.assertEqual(cfg.pings, {"Server 2": None, "Server 2 (2)": 18})
        self.assertEqual(SubscriptionConfig.loads(cfg.dumps()), cfg)

    def test_explicit_russian_server_name_is_preserved(self):
        link = DE.split("#")[0] + "#Сервер%201"
        cfg = SubscriptionConfig(URL, "Сервер 1", link, servers=(Server("Сервер 1", link),))
        self.assertEqual(SubscriptionConfig.loads(cfg.dumps()), cfg)

    def test_refresh_picks_current_link(self):
        rotated = DE.replace(UUID, "99999999-2222-3333-4444-555555555555")
        cfg = SubscriptionConfig(URL, "Frankfurt", DE)
        self.assertEqual(refresh(cfg, lambda _: b64(rotated)).link, rotated)
        with self.assertRaises(ConfigImportError):
            refresh(cfg, lambda _: b64(NL))  # server gone


class FakeManager:
    def __init__(self) -> None:
        self.started: List[dict] = []

    def start(self, iface, config):
        self.started.append(config)
        return OpResult.ok()


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.configs = make_configs()
        self.cfg = self.configs.write("blanc", SubscriptionConfig(URL, "Frankfurt", DE).dumps(), ConfigKind.SUBSCRIPTION)
        self.manager = FakeManager()
        self.settings = Settings(os.path.join(tmpdir("s"), "settings.json"))

    def backend(self, fetch):
        return SingBoxBackend(self.manager, self.configs, self.settings, fetch,  # type: ignore[arg-type]
                              resolver=lambda host: "203.0.113.9")

    def test_start_uses_fresh_link_and_stores_it(self):
        rotated = DE.replace("de.example", "de2.example")
        self.assertTrue(self.backend(lambda _: b64(rotated)).start(self.cfg).success)
        out = self.manager.started[0]["outbounds"][0]
        self.assertEqual((out["server"], out["tls"]["server_name"]), ("203.0.113.9", "de2.example"))
        self.assertEqual(SubscriptionConfig.loads(self.configs.read(self.cfg)).link, rotated)

    def test_subscription_host_bypasses_the_proxy(self):
        self.backend(lambda _: b64(DE)).start(self.cfg)
        rules = self.manager.started[0]["route"]["rules"]
        self.assertIn({"domain": ["sub.example"], "outbound": "direct"}, rules)

    def test_offline_falls_back_to_stored_link(self):
        def offline(_):
            raise ConfigImportError("no network")
        self.assertTrue(self.backend(offline).start(self.cfg).success)
        self.assertEqual(self.manager.started[0]["outbounds"][0]["tls"]["server_name"], "de.example")


if __name__ == "__main__":
    unittest.main()
