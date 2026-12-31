"""End-to-end latency prober for VLESS subscription servers via temporary sing-box.

Runs a short-lived sing-box process with loopback HTTP proxy inbounds (no TUN,
no root routing changes), one per VLESS server, and issues concurrent HTTP
requests through each proxy to measure real end-to-end RTT (TCP + TLS/REALITY +
VLESS auth + remote egress). Dead ports and bad credentials both return None.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

import decky

from . import defaults
from ._utils import clean_env
from .errors import ConfigImportError
from .models import Json
from .singbox import is_ip, share_link_outbound
from .subscription import Server

Resolver = Callable[[str], Optional[str]]


def _resolve_ipv4(host: str) -> Optional[str]:
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return None
    return str(infos[0][4][0]) if infos else None


def _alloc_ports(count: int) -> List[int]:
    sockets: List[socket.socket] = []
    ports: List[int] = []
    try:
        for _ in range(count):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            ports.append(int(sock.getsockname()[1]))
            sockets.append(sock)
    finally:
        for sock in sockets:
            sock.close()
    return ports


def build_probe_config(
    items: Sequence[Tuple[int, int, str, Optional[str]]],
    bind_interface: Optional[str] = None,
) -> Json:
    """Minimal sing-box config mapping 127.0.0.1:<port> HTTP inbound -> VLESS outbound.

    Each item is `(index, local_port, vless_link, resolved_server_ip)`.
    """
    inbounds: List[Json] = []
    outbounds: List[Json] = []
    rules: List[Json] = []

    for idx, port, link, server_ip in items:
        in_tag = f"in-{idx}"
        out_tag = f"out-{idx}"
        out = share_link_outbound(link, server_ip=server_ip)
        out["tag"] = out_tag
        if bind_interface:
            out["bind_interface"] = bind_interface
        inbounds.append({
            "type": "http",
            "tag": in_tag,
            "listen": "127.0.0.1",
            "listen_port": port,
        })
        outbounds.append(out)
        rules.append({"inbound": [in_tag], "outbound": out_tag})

    return {
        "log": {"level": "error"},
        "inbounds": inbounds,
        "outbounds": outbounds,
        "route": {
            "rules": rules,
            "final": outbounds[0]["tag"] if outbounds else "direct",
            "auto_detect_interface": bind_interface is None,
        },
    }


def _wait_ports(ports: Sequence[int], proc: subprocess.Popen[bytes], timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    remaining = list(ports)
    while remaining and time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        still_waiting: List[int] = []
        for port in remaining:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    continue
            except OSError:
                still_waiting.append(port)
        remaining = still_waiting
        if remaining:
            time.sleep(0.05)
    return not remaining


def _probe_via_proxy(port: int, probe_url: str, timeout: float) -> Optional[int]:
    parsed = urlsplit(probe_url)
    scheme = (parsed.scheme or "http").lower()
    host = parsed.hostname
    if not host:
        return None
    target_port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    conn: Optional[http.client.HTTPConnection] = None
    start = time.monotonic()
    try:
        if scheme == "https":
            ctx = ssl.create_default_context()
            conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=timeout, context=ctx)
            conn.set_tunnel(host, target_port)
            conn.request("GET", path, headers={"Host": host, "Connection": "close"})
        else:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
            full_target = f"http://{host}:{target_port}{path}" if parsed.port else f"http://{host}{path}"
            conn.request("GET", full_target, headers={"Host": host, "Connection": "close"})
        resp = conn.getresponse()
        resp.read(256)
        # Only 2xx (e.g. 204 generate_204 or 200 echo) counts as reachable;
        # redirects (3xx), blocks (403/404/451), and proxy errors (5xx) fail.
        if not (200 <= resp.status < 300):
            return None
        elapsed_ms = int(round((time.monotonic() - start) * 1000))
        return max(1, elapsed_ms)
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _probe_entries(
    valid_entries: Sequence[Tuple[int, Server, Optional[str]]],
    singbox_binary: str,
    probe_url: str,
    timeout_sec: float,
    bind_interface: Optional[str],
) -> Dict[str, Optional[int]]:
    results: Dict[str, Optional[int]] = {srv.name: None for _, srv, _ in valid_entries}
    if not valid_entries:
        return results

    ports = _alloc_ports(len(valid_entries))
    items = [
        (idx, port, srv.link, server_ip)
        for (idx, srv, server_ip), port in zip(valid_entries, ports)
    ]
    cfg = build_probe_config(items, bind_interface=bind_interface)

    fd, cfg_path = tempfile.mkstemp(prefix="vpn-deck-probe-", suffix=".json")
    proc: Optional[subprocess.Popen[bytes]] = None
    started = False
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(cfg, f)
        proc = subprocess.Popen(
            [singbox_binary, "run", "-c", cfg_path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            start_new_session=True,
            env=clean_env(),
        )
        started = _wait_ports(ports, proc, timeout=4.0)
        if started:
            def measure(entry: Tuple[Server, int]) -> Tuple[str, Optional[int]]:
                srv, port = entry
                return srv.name, _probe_via_proxy(port, probe_url, timeout_sec)

            work = [(srv, port) for (_, srv, _), port in zip(valid_entries, ports)]
            with ThreadPoolExecutor(max_workers=min(16, len(work))) as pool:
                for name, ms in pool.map(measure, work):
                    results[name] = ms
    finally:
        if proc is not None:
            stderr_tail = ""
            try:
                if proc.poll() is None:
                    proc.terminate()
                _, err_bytes = proc.communicate(timeout=2.0)
                if err_bytes:
                    stderr_tail = err_bytes.decode("utf-8", errors="replace").strip()[-300:]
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.communicate(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
            except OSError:
                pass
            if not started and stderr_tail:
                decky.logger.warning(f"sing-box probe batch ({len(valid_entries)} servers) failed: {stderr_tail}")
        try:
            os.unlink(cfg_path)
        except OSError:
            pass

    # If one malformed link crashed the whole sing-box batch, bisect to isolate it
    # so the remaining healthy servers still get probed.
    if not started and len(valid_entries) > 1:
        mid = len(valid_entries) // 2
        results.update(_probe_entries(valid_entries[:mid], singbox_binary, probe_url, timeout_sec, bind_interface))
        results.update(_probe_entries(valid_entries[mid:], singbox_binary, probe_url, timeout_sec, bind_interface))
    return results


def _probe_batch(
    batch: Sequence[Server],
    singbox_binary: str,
    probe_url: str,
    timeout_sec: float,
    bind_interface: Optional[str],
    resolver: Resolver,
) -> Dict[str, Optional[int]]:
    results: Dict[str, Optional[int]] = {s.name: None for s in batch}
    valid_entries: List[Tuple[int, Server, Optional[str]]] = []

    # Resolve server hostnames concurrently before starting sing-box.
    host_by_idx: Dict[int, str] = {}
    for idx, srv in enumerate(batch):
        try:
            out = share_link_outbound(srv.link)
        except ConfigImportError:
            continue
        host = str(out["server"])
        if is_ip(host):
            valid_entries.append((idx, srv, None))
        else:
            host_by_idx[idx] = host

    if host_by_idx:
        unique_hosts = list(set(host_by_idx.values()))
        resolved_map: Dict[str, Optional[str]] = {}
        with ThreadPoolExecutor(max_workers=min(16, len(unique_hosts))) as pool:
            for host, ip in zip(unique_hosts, pool.map(resolver, unique_hosts)):
                resolved_map[host] = ip
        for idx, host in host_by_idx.items():
            ip = resolved_map.get(host)
            if ip is not None:
                valid_entries.append((idx, batch[idx], ip))

    if not valid_entries:
        return results

    results.update(_probe_entries(valid_entries, singbox_binary, probe_url, timeout_sec, bind_interface))
    return results


def probe_vless_servers(
    servers: Sequence[Server],
    singbox_binary: Optional[str],
    probe_url: str = defaults.SUBSCRIPTION_PROBE_URL,
    timeout_sec: float = defaults.SUBSCRIPTION_PROBE_TIMEOUT_SEC,
    bind_interface: Optional[str] = None,
    resolver: Resolver = _resolve_ipv4,
) -> Dict[str, Optional[int]]:
    """Probes all VLESS servers in batches and returns {server_name: latency_ms | None}."""
    if not servers:
        return {}
    if not singbox_binary:
        raise ConfigImportError("sing-box binary not found")

    all_results: Dict[str, Optional[int]] = {}
    batch_size = defaults.SUBSCRIPTION_PROBE_BATCH
    for offset in range(0, len(servers), batch_size):
        chunk = servers[offset : offset + batch_size]
        all_results.update(_probe_batch(chunk, singbox_binary, probe_url, timeout_sec, bind_interface, resolver))
    return all_results
