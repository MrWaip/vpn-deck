"""Local test harness for Playwright browser E2E tests.

Starts:
  1. A real Plugin + LanImportServer backed by an isolated temp config dir
     and a mock subscription HTTP server (serving both base64 VLESS+Hysteria2
     and Marzneshin-style Xray JSON subscriptions).
  2. A static HTTP server serving `docs/` for landing page E2E checks.

Prints a single JSON line with URLs and paths, then runs until EOF on stdin
or SIGTERM/SIGINT.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.fakes import FakeBinaries, FakeRunner  # noqa: E402
from vpn_deck import ConfigManager, Diagnostics, ServiceManager, Settings, SingBoxManager  # noqa: E402
from vpn_deck.runner import CommandResult  # noqa: E402
from vpn_deck.singbox_manager import SingBoxPaths  # noqa: E402

from main import Deps, Plugin  # noqa: E402

UUID = "11111111-2222-3333-4444-555555555555"
VLESS_LINK = f"vless://{UUID}@nl.example:443?type=tcp&security=reality&pbk=PUBKEY123&sid=abcd&sni=www.microsoft.com&fp=chrome#Amsterdam%20VLESS"
HY2_LINK = "hy2://pass123@hy2.example:8443/?sni=hy2.example&obfs=salamander&obfs-password=obkey#Tokyo%20HY2"
XRAY_JSON = json.dumps([
    {
        "remarks": "Frankfurt Xray",
        "outbounds": [
            {
                "protocol": "vless",
                "settings": {
                    "vnext": [
                        {
                            "address": "de.example",
                            "port": 443,
                            "users": [{"id": UUID, "flow": "xtls-rprx-vision", "encryption": "none"}],
                        }
                    ]
                },
                "streamSettings": {
                    "network": "tcp",
                    "security": "reality",
                    "realitySettings": {
                        "publicKey": "PUBKEY456",
                        "shortId": "1234",
                        "serverName": "www.microsoft.com",
                        "fingerprint": "chrome",
                    },
                },
            }
        ],
    }
])
B64_SUB = base64.b64encode(f"{VLESS_LINK}\n{HY2_LINK}\n".encode("utf-8")).decode("ascii")


class _SubHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/b64":
            body = B64_SUB.encode("utf-8")
            ctype = "text/plain; charset=utf-8"
        elif self.path == "/xray":
            body = XRAY_JSON.encode("utf-8")
            ctype = "application/json; charset=utf-8"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> None:
    tmp_root = tempfile.mkdtemp(prefix="vpn-deck-pw-")
    sub_srv = ThreadingHTTPServer(("127.0.0.1", 0), _SubHandler)
    sub_port = int(sub_srv.server_address[1])
    threading.Thread(target=sub_srv.serve_forever, daemon=True).start()

    docs_handler = functools.partial(_QuietStaticHandler, directory=os.path.join(ROOT, "docs"))
    docs_srv = ThreadingHTTPServer(("127.0.0.1", 0), docs_handler)
    docs_port = int(docs_srv.server_address[1])
    threading.Thread(target=docs_srv.serve_forever, daemon=True).start()

    def handle_curl(argv: list[str]) -> CommandResult:
        url = argv[-1]
        if url.endswith("/b64"):
            return CommandResult(0, B64_SUB, "")
        if url.endswith("/xray"):
            return CommandResult(0, XRAY_JSON, "")
        return CommandResult(22, "", "404 Not Found")

    binaries = FakeBinaries({"awg": "/bin/awg", "awg-quick": None, "sing-box": None})
    runner = FakeRunner({
        ("/bin/awg", "show", "interfaces"): CommandResult(0, "", ""),
        ("ip", "-o", "-4", "addr", "show", "scope", "global"): CommandResult(
            0, "2: wlan0    inet 127.0.0.1/8 scope global wlan0\n", ""
        ),
        ("ip", "-o", "-4", "route", "show", "table", "main"): CommandResult(
            0, "default via 127.0.0.1 dev wlan0 metric 100\n", ""
        ),
        ("ip", "-o", "-6", "route", "show", "table", "main"): CommandResult(0, "", ""),
        ("curl",): handle_curl,
    })

    configs = ConfigManager()
    configs.config_dir = os.path.join(tmp_root, "configs")
    configs.system_config_dir = os.path.join(tmp_root, "etc-awg")
    os.makedirs(configs.config_dir, mode=0o700, exist_ok=True)
    os.makedirs(configs.system_config_dir, mode=0o755, exist_ok=True)

    plugin = Plugin(Deps(
        binary_manager=binaries,
        config_manager=configs,
        service_manager=ServiceManager(binaries, runner),
        singbox_manager=SingBoxManager(binaries, SingBoxPaths(run_dir=f"{tmp_root}/run", log_dir=tmp_root), runner),
        settings=Settings(f"{tmp_root}/settings.json"),
        runner=runner,
        diagnostics=Diagnostics(runner),
    ))
    plugin.lan_import.bind_host = "127.0.0.1"
    plugin.lan_import.preferred_port = 0

    started = asyncio.run(plugin.start_lan_import())
    assert started["success"], started

    info = {
        "lan_url": started["url"],
        "docs_url": f"http://127.0.0.1:{docs_port}",
        "sub_url": f"http://127.0.0.1:{sub_port}/b64",
        "xray_sub_url": f"http://127.0.0.1:{sub_port}/xray",
        "config_dir": configs.config_dir,
    }
    print(json.dumps(info), flush=True)

    stop_event = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())

    def watch_stdin() -> None:
        try:
            sys.stdin.read()
        finally:
            stop_event.set()

    threading.Thread(target=watch_stdin, daemon=True).start()
    stop_event.wait()

    asyncio.run(plugin.stop_lan_import())
    sub_srv.shutdown()
    docs_srv.shutdown()
    shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
