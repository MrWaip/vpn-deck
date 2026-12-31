"""Diagnostics - lightweight connectivity probes for VPN troubleshooting."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from . import defaults
from .runner import RC_NOT_FOUND, RC_TIMEOUT, CommandRunner, SubprocessRunner
from .status import parse_trace

# Lightweight endpoints that return tiny responses quickly without downloading
# multi-MB HTML pages. Works reliably across both AWG and VLESS (no raw ICMP).
DEFAULT_TARGETS: List[Dict[str, Any]] = [
    {"name": "Network (Cloudflare 204)", "kind": "http", "url": defaults.SUBSCRIPTION_PROBE_URL},
    {"name": "Cloudflare", "kind": "trace", "url": defaults.EXIT_IP_URL},
    {"name": "Steam", "kind": "http", "url": "https://api.steampowered.com/ISteamWebAPIUtil/GetServerInfo/v1/"},
    {"name": "YouTube", "kind": "http", "url": "https://www.youtube.com/generate_204"},
    {"name": "Discord", "kind": "http", "url": "https://discord.com/api/v10/gateway"},
    {"name": "Twitch", "kind": "http", "url": "https://www.twitch.tv/robots.txt"},
]


def _format_ms(latency_ms: Optional[float]) -> str:
    if latency_ms is None:
        return ""
    if latency_ms < 1000:
        return f"{round(latency_ms)} ms"
    return f"{latency_ms / 1000:.2f} s"


class Diagnostics:
    def __init__(self, runner: Optional[CommandRunner] = None) -> None:
        self.runner: CommandRunner = runner or SubprocessRunner()

    def check(self, targets: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        probes = DEFAULT_TARGETS if targets is None else targets
        if not probes:
            return []
        with ThreadPoolExecutor(max_workers=len(probes)) as pool:
            return list(pool.map(self._probe, probes))

    def _probe(self, t: Dict[str, Any]) -> Dict[str, Any]:
        kind = t.get("kind")
        name = str(t.get("name") or t.get("host") or t.get("url") or "?")
        if kind == "ping":
            host = t.get("host")
            if not isinstance(host, str) or not host:
                return {"name": name, "kind": "ping", "target": "", "ok": False, "detail": "missing host", "latency_ms": None}
            return self._ping(name, host)
        if kind == "http":
            url = t.get("url")
            if not isinstance(url, str) or not url:
                return {"name": name, "kind": "http", "target": "", "ok": False, "detail": "missing url", "latency_ms": None}
            return self._http(name, url)
        if kind == "trace":
            url = t.get("url")
            if not isinstance(url, str) or not url:
                return {"name": name, "kind": "trace", "target": "", "ok": False, "detail": "missing url", "latency_ms": None}
            return self._trace(name, url)
        return {
            "name": name,
            "kind": str(kind or "unknown"),
            "ok": False,
            "detail": f"unknown kind: {kind}",
            "target": "",
            "latency_ms": None,
        }

    def _ping(self, name: str, host: str) -> Dict[str, Any]:
        r = self.runner.run(["ping", "-c", "3", "-W", "2", "-n", "--", host], timeout=12)
        if r.returncode == RC_TIMEOUT:
            return {"name": name, "kind": "ping", "target": host, "ok": False, "detail": "timeout", "latency_ms": None}
        if r.returncode == RC_NOT_FOUND:
            return {"name": name, "kind": "ping", "target": host, "ok": False, "detail": "ping not found", "latency_ms": None}
        ok = r.returncode == 0
        avg_ms: Optional[float] = None
        if ok:
            m = re.search(r"min/avg/max/\S+\s*=\s*[\d.]+/([\d.]+)/", r.stdout)
            if m:
                avg_ms = float(m.group(1))
        detail = _format_ms(avg_ms) if avg_ms is not None else (r.stderr.strip() or "no response")
        return {"name": name, "kind": "ping", "target": host, "ok": ok, "detail": detail, "latency_ms": avg_ms}

    def _trace(self, name: str, url: str) -> Dict[str, Any]:
        """Cloudflare /cdn-cgi/trace: reachability plus the exit country."""
        r = self.runner.run(
            ["curl", "-4", "-sS", "--connect-timeout", "4", "--max-time", "6", "-w", "\n%{time_starttransfer}", "--", url],
            timeout=10,
        )
        if r.returncode == RC_TIMEOUT:
            return {"name": name, "kind": "trace", "target": url, "ok": False, "detail": "timeout", "latency_ms": None}
        if r.returncode == RC_NOT_FOUND:
            return {"name": name, "kind": "trace", "target": url, "ok": False, "detail": "curl not found", "latency_ms": None}
        body, _, total = r.stdout.rpartition("\n")
        info = parse_trace(body, 0) if r.returncode == 0 else None
        if info is None:
            err = r.stderr.strip().splitlines()
            return {
                "name": name,
                "kind": "trace",
                "target": url,
                "ok": False,
                "detail": err[-1] if err else "no response",
                "latency_ms": None,
            }
        try:
            latency: Optional[float] = round(float(total) * 1000, 1)
        except ValueError:
            latency = None
        where = f"exit: {info.country}" if info.country else "exit: ?"
        ms_str = _format_ms(latency)
        detail = f"{where}, {ms_str}" if ms_str else where
        return {"name": name, "kind": "trace", "target": url, "ok": True, "detail": detail, "latency_ms": latency}

    def _http(self, name: str, url: str) -> Dict[str, Any]:
        r = self.runner.run(
            [
                "curl",
                "-4",
                "-sS",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code} %{time_starttransfer}",
                "--connect-timeout",
                "4",
                "--max-time",
                "6",
                "--max-redirs",
                "5",
                "--max-filesize",
                "262144",
                "-L",
                "--",
                url,
            ],
            timeout=10,
        )
        if r.returncode == RC_TIMEOUT:
            return {"name": name, "kind": "http", "target": url, "ok": False, "detail": "timeout", "latency_ms": None}
        if r.returncode == RC_NOT_FOUND:
            return {"name": name, "kind": "http", "target": url, "ok": False, "detail": "curl not found", "latency_ms": None}

        parts = r.stdout.strip().split()
        code_num = int(parts[0]) if parts and parts[0].isdigit() else 0
        time_s: Optional[float] = None
        if len(parts) > 1:
            try:
                time_s = float(parts[1])
            except ValueError:
                time_s = None

        latency_ms = round(time_s * 1000, 1) if time_s is not None and time_s > 0 else None
        ok = r.returncode == 0 and 200 <= code_num < 400
        if ok:
            ms_str = _format_ms(latency_ms)
            detail = f"HTTP {code_num}, {ms_str}" if ms_str else f"HTTP {code_num}"
        else:
            err_lines = r.stderr.strip().splitlines()
            if code_num > 0:
                detail = f"HTTP {code_num}"
                if err_lines:
                    detail += f" ({err_lines[-1]})"
            else:
                detail = err_lines[-1] if err_lines else "no response"
        return {"name": name, "kind": "http", "target": url, "ok": ok, "detail": detail, "latency_ms": latency_ms if ok else None}
