"""Temporary local HTTP server for importing configs from a phone (QR) or PC.

Runs only while the user has the QR import modal open (plus an idle timeout
and forced stop on plugin unload). Authenticated with a short random path
token so QR scans open directly and typing the URL on a PC stays brief.
"""

from __future__ import annotations

import html as _html
import ipaddress
import json
import secrets
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, List, Optional, Tuple
from urllib.parse import urlsplit

import decky

from . import defaults
from .models import Json
from .network_watch import is_tunnel_dev, read_routes
from .runner import CommandRunner

TOKEN_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
TOKEN_LENGTH = 6
BAD_TOKEN_WINDOW_SEC = 60.0
BAD_TOKEN_MAX_ATTEMPTS = 15
SOCKET_TIMEOUT_SEC = 15.0
VIRTUAL_DEV_PREFIXES = ("lo", "docker", "br-", "veth", "virbr", "tun", "tap", "podman", "cni", "flannel", "tailscale", "zt")


def is_ignored_dev(dev: str) -> bool:
    if is_tunnel_dev(dev):
        return True
    for prefix in VIRTUAL_DEV_PREFIXES:
        if dev == prefix or dev.startswith(prefix):
            return True
    return False


def _parse_global_ipv4(output: str) -> List[Tuple[str, str]]:
    """Parses `ip -o -4 addr show scope global` into [(dev, ipv4), ...]."""
    result: List[Tuple[str, str]] = []
    for line in output.splitlines():
        tokens = line.split()
        if len(tokens) < 4:
            continue
        dev = tokens[1].rstrip(":")
        if is_ignored_dev(dev):
            continue
        if "inet" not in tokens:
            continue
        idx = tokens.index("inet")
        if idx + 1 >= len(tokens):
            continue
        addr = tokens[idx + 1].split("/", 1)[0]
        try:
            ip = ipaddress.IPv4Address(addr)
        except ValueError:
            continue
        if ip.is_link_local or ip.is_multicast:
            continue
        result.append((dev, str(ip)))
    return result


def detect_lan_ipv4(runner: CommandRunner) -> Optional[str]:
    """Best local IPv4 address reachable from the same Wi-Fi/LAN."""
    addr_res = runner.run(["ip", "-o", "-4", "addr", "show", "scope", "global"])
    if not addr_res.ok:
        return None
    candidates = _parse_global_ipv4(addr_res.stdout)
    if not candidates:
        return None

    routes = read_routes(runner)
    default_routes = [r for r in routes if r.dst.version == 4 and r.dst.prefixlen == 0 and not is_ignored_dev(r.dev)]
    if default_routes:
        best_dev = min(default_routes, key=lambda r: r.metric).dev
        for dev, ip in candidates:
            if dev == best_dev:
                return ip

    for _, ip in candidates:
        if ipaddress.IPv4Address(ip).is_private:
            return ip
    return candidates[0][1]


def _render_page(token: str) -> str:
    safe_token = _html.escape(token, quote=True)
    return _PAGE_TEMPLATE.replace("__TOKEN__", safe_token)


_PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>VPN Deck — Config Import</title>
<style>
  :root {
    --bg: #0e141b;
    --card: #1b2430;
    --card-2: #243040;
    --text: #e7edf4;
    --muted: #8b9bb0;
    --accent: #1a9fff;
    --accent-hover: #3db0ff;
    --ok: #4ade80;
    --warn: #fbbf24;
    --err: #f87171;
    --border: rgba(255,255,255,0.08);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    min-height: 100vh;
    background: radial-gradient(circle at top, #172436 0%, var(--bg) 60%);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    padding: 18px 14px 36px;
    display: flex;
    justify-content: center;
  }
  .wrap { width: 100%; max-width: 520px; }
  .head { margin-bottom: 14px; }
  h1 { font-size: 22px; margin: 0 0 6px; letter-spacing: -0.01em; }
  .notice {
    background: rgba(26, 159, 255, 0.12);
    border: 1px solid rgba(26, 159, 255, 0.35);
    color: #cfe9ff;
    border-radius: 10px;
    padding: 10px 12px;
    font-size: 13px;
    line-height: 1.4;
    margin-bottom: 14px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    box-shadow: 0 12px 30px rgba(0,0,0,0.35);
  }
  label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 6px; font-weight: 500; }
  textarea, input[type=text], select {
    width: 100%;
    background: #101720;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px;
    font-size: 14px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    outline: none;
  }
  textarea { min-height: 112px; resize: vertical; }
  textarea:focus, input[type=text]:focus, select:focus { border-color: var(--accent); }
  .row { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
  .btn {
    border: 0;
    border-radius: 10px;
    padding: 12px 16px;
    font-size: 15px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity .15s, background .15s;
  }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-primary { width: 100%; background: var(--accent); color: #06131f; margin-top: 14px; }
  .btn-primary:hover:not(:disabled) { background: var(--accent-hover); }
  .btn-secondary {
    background: var(--card-2);
    color: var(--text);
    border: 1px solid var(--border);
    font-size: 13px;
    padding: 9px 12px;
  }
  .field { margin-top: 14px; }
  .hint { font-size: 12px; color: var(--muted); margin-top: 4px; }
  .status {
    margin-top: 12px;
    padding: 10px 12px;
    border-radius: 10px;
    font-size: 13px;
    line-height: 1.4;
    display: none;
  }
  .status.show { display: block; }
  .status.ok { background: rgba(74, 222, 128, 0.12); border: 1px solid rgba(74, 222, 128, 0.35); color: #bbf7d0; }
  .status.err { background: rgba(248, 113, 113, 0.12); border: 1px solid rgba(248, 113, 113, 0.35); color: #fecaca; }
  .status.info { background: rgba(255,255,255,0.05); border: 1px solid var(--border); color: var(--text); }
  .warn { color: var(--warn); font-size: 12px; margin-top: 6px; }
  .check { display: flex; align-items: center; gap: 10px; margin-top: 12px; font-size: 13px; cursor: pointer; }
  .check input { width: 18px; height: 18px; accent-color: var(--accent); }
  .hidden { display: none; }
</style>
</head>
<body>
<div class="wrap">
  <div class="head">
    <h1>VPN Deck</h1>
    <div class="notice">
      Works only on the same local Wi-Fi network without VPN enabled.
    </div>
  </div>

  <div class="card">
    <label for="raw">Share link, subscription URL, or config</label>
    <textarea id="raw" placeholder="vless://...&#10;hy2://... (Hysteria2)&#10;https://... (subscription)&#10;vpn://...&#10;[Interface] ... or sing-box JSON"></textarea>

    <div class="row">
      <button type="button" class="btn btn-secondary" id="pasteBtn">Paste from clipboard</button>
      <label class="btn btn-secondary" style="margin:0;color:var(--text);">
        Choose file (.conf, .txt, .json)
        <input type="file" id="fileInput" accept="text/plain,application/json,.conf,.txt,.json" class="hidden">
      </label>
    </div>
    <div id="pasteHint" class="hint hidden">Tap the field above and choose Paste (or press Ctrl+V / ⌘V)</div>

    <div id="inspectStatus" class="status"></div>

    <div id="details" class="hidden">
      <div class="field">
        <label for="cfgName">Config name</label>
        <input type="text" id="cfgName" maxlength="12" autocomplete="off" spellcheck="false">
        <div class="hint">Up to 12 characters: a-z, 0-9, _ = + . -</div>
      </div>

      <div id="serverWrap" class="field hidden">
        <label for="serverSelect">Subscription server</label>
        <select id="serverSelect"></select>
        <div class="hint">You can switch and ping servers later on your device</div>
      </div>

      <label id="mtuWrap" class="check hidden">
        <input type="checkbox" id="fixMtu" checked>
        <span id="mtuLabel">Set MTU 1280 (recommended for AWG)</span>
      </label>

      <label id="overwriteWrap" class="check hidden">
        <input type="checkbox" id="overwriteCheck">
        <span>Overwrite existing config with this name</span>
      </label>

      <div id="warnings"></div>
    </div>

    <button type="button" class="btn btn-primary" id="submitBtn" disabled>Send to device</button>
    <div id="resultStatus" class="status"></div>
  </div>
</div>
<script>
const BASE = "/__TOKEN__";
const rawEl = document.getElementById("raw");
const nameEl = document.getElementById("cfgName");
const detailsEl = document.getElementById("details");
const inspectEl = document.getElementById("inspectStatus");
const resultEl = document.getElementById("resultStatus");
const serverWrap = document.getElementById("serverWrap");
const serverSelect = document.getElementById("serverSelect");
const mtuWrap = document.getElementById("mtuWrap");
const fixMtu = document.getElementById("fixMtu");
const overwriteWrap = document.getElementById("overwriteWrap");
const overwriteCheck = document.getElementById("overwriteCheck");
const warningsEl = document.getElementById("warnings");
const submitBtn = document.getElementById("submitBtn");
const fileInput = document.getElementById("fileInput");
const pasteBtn = document.getElementById("pasteBtn");
const pasteHint = document.getElementById("pasteHint");

if (!navigator.clipboard || typeof navigator.clipboard.readText !== "function") {
  pasteBtn.classList.add("hidden");
  pasteHint.classList.remove("hidden");
}

let nameTouched = false;
let lastInspection = null;
let timer = null;
let inspectSeq = 0;

function showBox(el, cls, text) {
  el.className = "status show " + cls;
  el.textContent = text;
}
function hideBox(el) {
  el.className = "status";
  el.textContent = "";
}

async function runInspect(sourceFilename) {
  const text = rawEl.value.trim();
  hideBox(resultEl);
  overwriteWrap.classList.add("hidden");
  overwriteCheck.checked = false;
  if (!text) {
    lastInspection = null;
    detailsEl.classList.add("hidden");
    hideBox(inspectEl);
    submitBtn.disabled = true;
    return;
  }
  const seq = ++inspectSeq;
  showBox(inspectEl, "info", "Checking config…");
  submitBtn.disabled = true;
  try {
    const res = await fetch(BASE + "/inspect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, filename: sourceFilename || null })
    });
    const data = await res.json();
    if (seq !== inspectSeq) return;
    lastInspection = data;
    if (!data.success) {
      detailsEl.classList.add("hidden");
      showBox(inspectEl, "err", data.error || "Could not recognize config");
      return;
    }
    showBox(inspectEl, "ok", "Detected: " + (data.label || data.kind));
    detailsEl.classList.remove("hidden");
    if (!nameTouched) {
      nameEl.value = data.suggested_name || data.kind || "vpn";
    }
    if (data.servers && data.servers.length > 0) {
      serverSelect.innerHTML = "";
      for (const s of data.servers) {
        const opt = document.createElement("option");
        opt.value = s;
        opt.textContent = s;
        serverSelect.appendChild(opt);
      }
      serverWrap.classList.remove("hidden");
    } else {
      serverWrap.classList.add("hidden");
    }
    if (data.mtu_warning) {
      mtuWrap.classList.remove("hidden");
      fixMtu.checked = true;
    } else {
      mtuWrap.classList.add("hidden");
    }
    warningsEl.innerHTML = "";
    for (const w of (data.warnings || [])) {
      const div = document.createElement("div");
      div.className = "warn";
      div.textContent = "⚠ " + w;
      warningsEl.appendChild(div);
    }
    submitBtn.disabled = false;
  } catch (e) {
    if (seq !== inspectSeq) return;
    detailsEl.classList.add("hidden");
    showBox(inspectEl, "err", "Cannot reach device. Make sure the QR screen is open in VPN Deck and both devices are on the same Wi-Fi without VPN.");
  }
}

rawEl.addEventListener("input", () => {
  clearTimeout(timer);
  lastInspection = null;
  submitBtn.disabled = true;
  overwriteWrap.classList.add("hidden");
  overwriteCheck.checked = false;
  timer = setTimeout(() => runInspect(null), 400);
});
rawEl.addEventListener("paste", () => {
  clearTimeout(timer);
  nameTouched = false;
  lastInspection = null;
  submitBtn.disabled = true;
  overwriteWrap.classList.add("hidden");
  overwriteCheck.checked = false;
  timer = setTimeout(() => runInspect(null), 20);
});
nameEl.addEventListener("input", () => {
  nameTouched = true;
  overwriteWrap.classList.add("hidden");
  overwriteCheck.checked = false;
});

pasteBtn.addEventListener("click", async () => {
  if (!navigator.clipboard || typeof navigator.clipboard.readText !== "function") {
    rawEl.focus();
    pasteHint.classList.remove("hidden");
    return;
  }
  try {
    const clip = await navigator.clipboard.readText();
    if (clip) {
      rawEl.value = clip;
      nameTouched = false;
      runInspect(null);
    }
  } catch (e) {
    rawEl.focus();
    pasteHint.classList.remove("hidden");
  }
});

fileInput.addEventListener("change", () => {
  const f = fileInput.files && fileInput.files[0];
  if (!f) return;
  const reader = new FileReader();
  reader.onload = () => {
    rawEl.value = String(reader.result || "");
    nameTouched = false;
    const fname = f.name;
    fileInput.value = "";
    runInspect(fname || null);
  };
  reader.readAsText(f);
});

submitBtn.addEventListener("click", async () => {
  if (!lastInspection || !lastInspection.success) return;
  const name = nameEl.value.trim();
  if (!name || name.length > 12 || !/^[a-zA-Z0-9_=+.-]+$/.test(name)) {
    showBox(resultEl, "err", "Config name: 1–12 characters (a-z, 0-9, _ = + . -)");
    return;
  }
  submitBtn.disabled = true;
  submitBtn.textContent = "Sending…";
  try {
    const payload = {
      name,
      text: rawEl.value,
      mtu: lastInspection.mtu_warning && fixMtu.checked ? 1280 : null,
      server: (lastInspection.servers && lastInspection.servers.length > 0) ? serverSelect.value : null,
      overwrite: Boolean(overwriteCheck.checked)
    };
    const res = await fetch(BASE + "/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!data.success) {
      if (data.exists) {
        overwriteWrap.classList.remove("hidden");
      }
      showBox(resultEl, "err", data.error || "Import error");
      submitBtn.disabled = false;
      submitBtn.textContent = "Send to device";
      return;
    }
    const savedName = data.name || name;
    showBox(resultEl, "ok", "✓ Config \"" + savedName + "\" sent to device! You can return to Steam.");
    rawEl.value = "";
    nameTouched = false;
    lastInspection = null;
    overwriteWrap.classList.add("hidden");
    overwriteCheck.checked = false;
    detailsEl.classList.add("hidden");
    hideBox(inspectEl);
    submitBtn.textContent = "Send to device";
  } catch (e) {
    showBox(resultEl, "err", "Send error: " + e);
    submitBtn.disabled = false;
    submitBtn.textContent = "Send to device";
  }
});
</script>
</body>
</html>
"""


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


InspectFn = Callable[[str, Optional[str]], Json]
ImportFn = Callable[[str, str, Optional[int], Optional[str], bool, Callable[[], bool]], Json]
VpnStateFn = Callable[[], Optional[str]]


class LanImportServer:
    """Manages an ephemeral HTTP server for importing configs over local Wi-Fi."""

    def __init__(
        self,
        runner: CommandRunner,
        inspect_fn: InspectFn,
        import_fn: ImportFn,
        vpn_state_fn: VpnStateFn,
        preferred_port: int = defaults.LAN_IMPORT_PORT,
        idle_timeout_sec: float = defaults.LAN_IMPORT_IDLE_SEC,
        bind_host: Optional[str] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.runner = runner
        self.inspect_fn = inspect_fn
        self.import_fn = import_fn
        self.vpn_state_fn = vpn_state_fn
        self.preferred_port = preferred_port
        self.idle_timeout_sec = idle_timeout_sec
        self.bind_host = bind_host
        self.clock = clock

        self._lock = threading.RLock()
        self._lifecycle_lock = threading.Lock()
        self._httpd: Optional[_QuietThreadingHTTPServer] = None
        self._serve_thread: Optional[threading.Thread] = None
        self._watchdog_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._token: Optional[str] = None
        self._host: Optional[str] = None
        self._port: Optional[int] = None
        self._last_activity: float = 0.0
        self._imported: List[Json] = []
        self._bad_token_times: List[float] = []

    def _record_bad_token(self) -> bool:
        """Returns True if bad-token attempts exceeded the rate limit."""
        now = self.clock()
        cutoff = now - BAD_TOKEN_WINDOW_SEC
        with self._lock:
            self._bad_token_times = [t for t in self._bad_token_times if t >= cutoff]
            self._bad_token_times.append(now)
            return len(self._bad_token_times) > BAD_TOKEN_MAX_ATTEMPTS

    def _is_rate_limited(self) -> bool:
        now = self.clock()
        cutoff = now - BAD_TOKEN_WINDOW_SEC
        with self._lock:
            self._bad_token_times = [t for t in self._bad_token_times if t >= cutoff]
            return len(self._bad_token_times) >= BAD_TOKEN_MAX_ATTEMPTS

    def _new_token(self) -> str:
        return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(TOKEN_LENGTH))

    def _touch(self) -> None:
        with self._lock:
            self._last_activity = self.clock()

    def _expires_in(self) -> int:
        if self._httpd is None:
            return 0
        remaining = self.idle_timeout_sec - (self.clock() - self._last_activity)
        return max(0, int(remaining))

    def _build_handler(self, expected_token: str, stop_event: threading.Event) -> type[BaseHTTPRequestHandler]:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            timeout = SOCKET_TIMEOUT_SEC

            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(SOCKET_TIMEOUT_SEC)

            def log_message(self, format: str, *args: Any) -> None:
                decky.logger.debug("lan_import: " + (format % args))

            def _send_json(self, status: int, payload: Json, close: bool = False) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                if close:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                self.end_headers()
                self.wfile.write(raw)

            def _send_html(self, status: int, html: str) -> None:
                raw = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _route(self) -> Optional[str]:
                path = urlsplit(self.path).path.rstrip("/")
                prefix = f"/{expected_token}"
                if path == prefix:
                    return ""
                if path.startswith(prefix + "/"):
                    return path[len(prefix):]
                return None

            def _read_json(self) -> Tuple[Optional[Json], Optional[Tuple[int, str]]]:
                ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype != "application/json":
                    return None, (HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json")
                origin = (self.headers.get("Origin") or "").strip()
                host_hdr = (self.headers.get("Host") or "").strip().lower()
                if origin and host_hdr:
                    origin_host = urlsplit(origin).netloc.lower()
                    if origin_host != host_hdr:
                        return None, (HTTPStatus.FORBIDDEN, "Cross-origin request rejected")
                raw_len = (self.headers.get("Content-Length") or "").strip()
                if not raw_len or not raw_len.isascii() or not raw_len.isdigit():
                    return None, (HTTPStatus.BAD_REQUEST, "Missing Content-Length")
                length = int(raw_len)
                if length > defaults.LAN_IMPORT_MAX_BODY_BYTES:
                    return None, (HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Payload too large")
                raw = self.rfile.read(length)
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    return None, (HTTPStatus.BAD_REQUEST, "Invalid JSON")
                if not isinstance(data, dict):
                    return None, (HTTPStatus.BAD_REQUEST, "Expected JSON object")
                return data, None

            def do_GET(self) -> None:
                if parent._is_rate_limited():
                    self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"success": False, "error": "Too many attempts"})
                    return
                sub = self._route()
                if sub is None:
                    limited = parent._record_bad_token()
                    status = HTTPStatus.TOO_MANY_REQUESTS if limited else HTTPStatus.NOT_FOUND
                    self._send_json(status, {"success": False, "error": "Not found"})
                    return
                parent._touch()
                if sub == "":
                    self._send_html(HTTPStatus.OK, _render_page(expected_token))
                    return
                if sub == "/ping":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "Not found"})

            def do_POST(self) -> None:
                if parent._is_rate_limited():
                    self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"success": False, "error": "Too many attempts"})
                    return
                sub = self._route()
                if sub is None:
                    limited = parent._record_bad_token()
                    status = HTTPStatus.TOO_MANY_REQUESTS if limited else HTTPStatus.NOT_FOUND
                    self._send_json(status, {"success": False, "error": "Not found"})
                    return
                parent._touch()
                data, err = self._read_json()
                if err is not None or data is None:
                    code, msg = err or (HTTPStatus.BAD_REQUEST, "Bad request")
                    self._send_json(code, {"success": False, "error": msg}, close=(code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE))
                    return

                if sub == "/inspect":
                    text = str(data.get("text", ""))
                    fname_raw = data.get("filename")
                    filename = str(fname_raw) if isinstance(fname_raw, str) and fname_raw.strip() else None
                    res = parent.inspect_fn(text, filename)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if sub == "/import":
                    if stop_event.is_set():
                        self._send_json(HTTPStatus.GONE, {"success": False, "error": "Import session was closed"})
                        return
                    name = str(data.get("name", "")).strip()
                    text = str(data.get("text", ""))
                    mtu_raw = data.get("mtu")
                    mtu = int(mtu_raw) if isinstance(mtu_raw, int) and not isinstance(mtu_raw, bool) else None
                    server_raw = data.get("server")
                    server = str(server_raw) if isinstance(server_raw, str) and server_raw else None
                    overwrite = bool(data.get("overwrite", False))
                    res = parent.import_fn(name, text, mtu, server, overwrite, stop_event.is_set)
                    if res.get("success"):
                        with parent._lock:
                            if parent._token == expected_token and not stop_event.is_set():
                                parent._imported.append({
                                    "name": str(res.get("name") or name),
                                    "kind": str(res.get("kind") or ""),
                                    "label": str(res.get("label") or ""),
                                    "at": time.time(),
                                })
                    self._send_json(HTTPStatus.OK, res)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "Not found"})

        return Handler

    def _bind_server(self, host: str, handler: type[BaseHTTPRequestHandler]) -> _QuietThreadingHTTPServer:
        bind_addr = self.bind_host if self.bind_host is not None else host
        if self.preferred_port > 0:
            try:
                return _QuietThreadingHTTPServer((bind_addr, self.preferred_port), handler)
            except OSError:
                decky.logger.warning(f"LAN import port {self.preferred_port} busy, falling back to ephemeral port")
        return _QuietThreadingHTTPServer((bind_addr, 0), handler)

    def _watchdog(self, stop_event: threading.Event) -> None:
        while not stop_event.wait(5.0):
            if self.check_idle():
                return

    def check_idle(self) -> bool:
        """Stops the server if it has been idle past `idle_timeout_sec`."""
        with self._lock:
            if self._httpd is None:
                return True
            if self.clock() - self._last_activity < self.idle_timeout_sec:
                return False
        decky.logger.info("LAN import server idle timeout reached, stopping")
        self.stop()
        return True

    def start(self) -> Json:
        with self._lifecycle_lock:
            with self._lock:
                if self._httpd is not None:
                    self._last_activity = self.clock()
                    return self.status()

            host = detect_lan_ipv4(self.runner)
            if host is None:
                return {
                    "success": False,
                    "error": "No local Wi-Fi/LAN connection",
                    "active": False,
                    "url": None,
                    "host": None,
                    "port": None,
                    "token": None,
                    "vpn_active": False,
                    "active_config": None,
                    "imported": [],
                    "expires_in": 0,
                }

            token = self._new_token()
            stop_event = threading.Event()
            httpd = self._bind_server(host, self._build_handler(token, stop_event))
            port = int(httpd.server_address[1])

            with self._lock:
                self._httpd = httpd
                self._token = token
                self._host = host
                self._port = port
                self._last_activity = self.clock()
                self._imported = []
                self._bad_token_times = []
                self._stop_event = stop_event

                self._serve_thread = threading.Thread(
                    target=httpd.serve_forever,
                    kwargs={"poll_interval": 0.2},
                    name="vpn-deck-lan-import",
                    daemon=True,
                )
                self._serve_thread.start()
                self._watchdog_thread = threading.Thread(
                    target=self._watchdog,
                    args=(stop_event,),
                    name="vpn-deck-lan-import-watch",
                    daemon=True,
                )
                self._watchdog_thread.start()
            decky.logger.info(f"LAN import server started at http://{host}:{port}/<redacted>")
            return self.status()

    def status(self) -> Json:
        active_cfg = self.vpn_state_fn()
        with self._lock:
            active = self._httpd is not None
            url = f"http://{self._host}:{self._port}/{self._token}" if active else None
            return {
                "success": True,
                "error": None,
                "active": active,
                "url": url,
                "host": self._host if active else None,
                "port": self._port if active else None,
                "token": self._token if active else None,
                "vpn_active": active_cfg is not None,
                "active_config": active_cfg,
                "imported": list(self._imported),
                "expires_in": self._expires_in(),
            }

    def stop(self) -> None:
        with self._lifecycle_lock:
            with self._lock:
                httpd = self._httpd
                serve_thread = self._serve_thread
                watchdog_thread = self._watchdog_thread
                stop_event = self._stop_event
                self._httpd = None
                self._serve_thread = None
                self._watchdog_thread = None
                self._token = None
                self._host = None
                self._port = None
                stop_event.set()
            if httpd is not None:
                try:
                    httpd.shutdown()
                except Exception as e:
                    decky.logger.warning(f"LAN import shutdown error: {e}")
                try:
                    httpd.server_close()
                except Exception as e:
                    decky.logger.warning(f"LAN import close error: {e}")
            if serve_thread is not None and serve_thread.is_alive():
                serve_thread.join(timeout=3.0)
            if (
                watchdog_thread is not None
                and watchdog_thread.is_alive()
                and watchdog_thread is not threading.current_thread()
            ):
                watchdog_thread.join(timeout=3.0)
