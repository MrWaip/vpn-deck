"""sing-box configs: VLESS link -> config, and safety checks for user JSON.

sing-box (like Xray) only takes JSON; `vless://` links are a client-side
convention, so the mapping below is ours. It is deliberately thin: share-link
params are copied into the outbound, and `sing-box check` validates the
result at start. We only refuse what would otherwise silently turn into a
broken config (transports/features sing-box lacks).

Targets the sing-box >= 1.12 schema (typed DNS servers, rule actions).
"""

from __future__ import annotations

import copy
import ipaddress
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, unquote, urlsplit

from . import defaults
from .errors import ConfigImportError
from .models import Json

PROXY_TAG = "proxy"
DIRECT_TAG = "direct"
# Top-level sections that could open listeners or write files as root.
FORBIDDEN_SECTIONS = ("experimental", "services")
LOOPBACK_LISTEN = frozenset({"127.0.0.1", "::1", "localhost"})
# Xray transports sing-box has no implementation for.
UNSUPPORTED_TRANSPORTS = frozenset({"xhttp", "splithttp", "kcp", "mkcp"})
# REALITY needs uTLS in sing-box; xray clients default to this fingerprint.
DEFAULT_REALITY_FINGERPRINT = "chrome"


@dataclass(frozen=True)
class VlessOptions:
    """User-tunable parts of the generated config (see Settings)."""
    dns_server: str = defaults.SINGBOX_DNS_SERVER
    ipv4_only: bool = defaults.SINGBOX_IPV4_ONLY


def is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


# ── vless:// ────────────────────────────────────────────────────────

def _params(query: str) -> Dict[str, str]:
    return {k: unquote(v[0]).strip() for k, v in parse_qs(query, keep_blank_values=True).items()}


def _transport(p: Dict[str, str]) -> Optional[Json]:
    net = p.get("type", "tcp").lower()
    path = p.get("path") or "/"
    host = p.get("host")

    if net in UNSUPPORTED_TRANSPORTS:
        raise ConfigImportError(f"Transport '{net}' is not supported by sing-box")
    if net in ("tcp", "raw"):
        if p.get("headerType", "none") not in ("", "none"):
            raise ConfigImportError("TCP headerType obfuscation is not supported by sing-box")
        return None
    if net == "ws":
        t: Json = {"type": "ws", "path": path}
        # xray encodes early data as `?ed=N` inside the path.
        ed = re.search(r"[?&]ed=(\d+)", path)
        if ed:
            t["path"] = re.sub(r"[?&]ed=\d+", "", path) or "/"
            t["max_early_data"] = int(ed.group(1))
            t["early_data_header_name"] = "Sec-WebSocket-Protocol"
        if host:
            t["headers"] = {"Host": host}
        return t
    if net == "grpc":
        return {"type": "grpc", "service_name": p.get("serviceName", "")}
    if net == "httpupgrade":
        return {"type": "httpupgrade", "path": path, **({"host": host} if host else {})}
    if net in ("http", "h2"):
        hosts = [h.strip() for h in (host or "").split(",") if h.strip()]
        return {"type": "http", "path": path, **({"host": hosts} if hosts else {})}
    # Unknown to us: pass through, `sing-box check` reports it at start.
    return {"type": net}


def _tls(p: Dict[str, str], server: str) -> Optional[Json]:
    security = p.get("security", "none").lower()
    if security in ("", "none"):
        return None
    tls: Json = {"enabled": True, "server_name": p.get("sni") or server}
    if p.get("alpn"):
        tls["alpn"] = [a.strip() for a in p["alpn"].split(",") if a.strip()]
    if p.get("allowInsecure") in ("1", "true"):
        tls["insecure"] = True
    fingerprint = p.get("fp")
    if security == "reality":
        tls["reality"] = {"enabled": True, "public_key": p.get("pbk", ""), "short_id": p.get("sid", "")}
        fingerprint = fingerprint or DEFAULT_REALITY_FINGERPRINT
    if fingerprint:
        tls["utls"] = {"enabled": True, "fingerprint": fingerprint}
    return tls


def vless_outbound(link: str, server_ip: Optional[str] = None) -> Json:
    """Maps a vless:// link to a sing-box outbound.

    `server_ip` replaces a hostname server (the name stays in TLS SNI);
    see build_vless_config for why.
    """
    link = link.strip()
    if not link.lower().startswith("vless://"):
        raise ConfigImportError("Link must start with vless://")
    try:
        url = urlsplit(link)
        server, port = url.hostname, url.port
    except ValueError:
        raise ConfigImportError("Corrupt vless:// link")
    if not url.username or not server or not port:
        raise ConfigImportError("vless:// link is missing UUID, host, or port")

    p = _params(url.query)
    if p.get("encryption", "none") not in ("", "none"):
        raise ConfigImportError("VLESS encryption is not supported by sing-box")

    out: Json = {
        "type": "vless",
        "tag": PROXY_TAG,
        "server": server_ip if server_ip and not is_ip(server) else server,
        "server_port": port,
        "uuid": unquote(url.username),
        "packet_encoding": "xudp",
    }
    if p.get("flow"):
        out["flow"] = p["flow"]
    transport = _transport(p)
    if transport is not None:
        out["transport"] = transport
    tls = _tls(p, server)
    if tls is not None:
        out["tls"] = tls
    return out


def vless_server(link: str) -> str:
    return vless_outbound(link)["server"]


def vless_label(link: str) -> str:
    """Short description for the UI, e.g. `VLESS REALITY` or `VLESS TLS WS`."""
    out = vless_outbound(link)
    parts = ["VLESS"]
    if "tls" in out:
        parts.append("REALITY" if "reality" in out["tls"] else "TLS")
    if "transport" in out:
        parts.append(str(out["transport"]["type"]).upper())
    return " ".join(parts)


# ── hysteria2:// / hy2:// ───────────────────────────────────────────

def _parse_hy2_ports(raw: str) -> List[str]:
    """Convert Hysteria2 multi-port notation to sing-box server_ports."""
    ports: List[str] = []
    for part in raw.split(","):
        token = part.strip()
        match = re.fullmatch(r"([0-9]{1,5})(?:-([0-9]{1,5}))?", token)
        if not match:
            raise ConfigImportError(f"Invalid Hysteria2 port specification: {token}")
        start = int(match[1])
        end = int(match[2] or match[1])
        if not 1 <= start <= end <= 65535:
            raise ConfigImportError(f"Invalid Hysteria2 port range: {token}")
        ports.append(f"{start}:{end}")
    return ports


def hysteria2_outbound(link: str, server_ip: Optional[str] = None) -> Json:
    """Maps a `hysteria2://` or `hy2://` link to a sing-box hysteria2 outbound."""
    link = link.strip()
    lower = link.lower()
    if not (lower.startswith("hysteria2://") or lower.startswith("hy2://")):
        raise ConfigImportError("Link must start with hysteria2:// or hy2://")
    try:
        url = urlsplit(link)
        server = url.hostname
        # url.port accepts only a single integer. Skip userinfo and bracketed IPv6.
        authority = url.netloc.rsplit("@", 1)[-1].rsplit("]", 1)[-1]
        raw_port = authority.partition(":")[2]
        hopping = "," in raw_port or "-" in raw_port
        port = None if hopping else url.port
    except ValueError:
        raise ConfigImportError("Corrupt Hysteria2 link")
    if port == 0:
        raise ConfigImportError("Invalid Hysteria2 port: 0")
    if not server:
        raise ConfigImportError("Hysteria2 link is missing server address")
    if url.username is None:
        raise ConfigImportError("Hysteria2 link is missing auth password")
    password = (
        f"{unquote(url.username)}:{unquote(url.password)}"
        if url.password is not None
        else unquote(url.username)
    )
    if not password:
        raise ConfigImportError("Hysteria2 link is missing auth password")

    p = _params(url.query)
    # HY2 pins the complete certificate. A public-key pin is not interchangeable.
    if any(key.lower() == "pinsha256" for key in p):
        raise ConfigImportError(
            "Hysteria2 pinSHA256 certificate verification is unsupported. "
            "Cannot connect without verifying the requested certificate fingerprint."
        )
    if hopping and p.get("mport"):
        raise ConfigImportError("Conflicting Hysteria2 port ranges in address and mport")
    multi_port = raw_port if hopping else p.get("mport")
    tls: Json = {"enabled": True, "server_name": p.get("sni") or server}
    if p.get("alpn"):
        tls["alpn"] = [a.strip() for a in p["alpn"].split(",") if a.strip()]
    if p.get("insecure") in ("1", "true") or p.get("allowInsecure") in ("1", "true"):
        tls["insecure"] = True

    out: Json = {
        "type": "hysteria2",
        "tag": PROXY_TAG,
        "server": server_ip if server_ip and not is_ip(server) else server,
        "password": password,
        "tls": tls,
    }

    obfs_type = p.get("obfs", "").lower()
    if obfs_type and obfs_type != "none":
        if obfs_type != "salamander":
            raise ConfigImportError(f"Hysteria2 obfs '{obfs_type}' is not supported by sing-box")
        obfs_password = p.get("obfs-password", "")
        if not obfs_password:
            raise ConfigImportError("Hysteria2 salamander obfs requires obfs-password")
        out["obfs"] = {"type": "salamander", "password": obfs_password}

    if multi_port:
        out["server_ports"] = _parse_hy2_ports(multi_port)
    if not hopping:
        out["server_port"] = port or 443

    for param_key, out_key in (("upmbps", "up_mbps"), ("downmbps", "down_mbps")):
        raw_val = p.get(param_key, "")
        if raw_val:
            if not raw_val.isdigit() or int(raw_val) <= 0:
                raise ConfigImportError(f"Invalid Hysteria2 {param_key}: {raw_val}")
            out[out_key] = int(raw_val)

    return out


def hysteria2_label(link: str) -> str:
    out = hysteria2_outbound(link)
    return "Hysteria2 OBFS" if "obfs" in out else "Hysteria2"


def is_hysteria2_link(link: str) -> bool:
    lower = link.strip().lower()
    return lower.startswith("hysteria2://") or lower.startswith("hy2://")


def share_link_outbound(link: str, server_ip: Optional[str] = None) -> Json:
    if is_hysteria2_link(link):
        return hysteria2_outbound(link, server_ip=server_ip)
    return vless_outbound(link, server_ip=server_ip)


def share_link_server(link: str) -> str:
    return str(share_link_outbound(link)["server"])


def share_link_label(link: str) -> str:
    if is_hysteria2_link(link):
        return hysteria2_label(link)
    return vless_label(link)


def build_proxy_config(link: str, interface: str, server_ip: Optional[str] = None,
                       options: VlessOptions = VlessOptions(), direct_domains: Sequence[str] = ()) -> Json:
    """Whole-device TUN config for VLESS or Hysteria2 share links: everything via
    the proxy, private ranges direct, DNS hijacked to DoH through the proxy.

    `direct_domains` bypass the proxy (matched on the sniffed TLS/HTTP host).
    Used for the subscription's own host: providers often don't let their
    exits reach it, so refreshing it while connected would hang.

    The plugin resolves the server name before start and passes `server_ip`:
    resolving through the system resolver once the TUN is up would loop the
    query back into the tunnel.
    """
    dns: Json = {
        "servers": [{"type": "https", "tag": "remote", "server": options.dns_server}],
        "final": "remote",
    }
    if options.ipv4_only:
        dns["strategy"] = "ipv4_only"

    return {
        "log": {"level": "warn", "timestamp": True},
        "dns": dns,
        "inbounds": [{
            "type": "tun",
            "tag": "tun-in",
            "interface_name": interface,
            "address": list(defaults.SINGBOX_TUN_ADDRESSES),
            "mtu": defaults.SINGBOX_TUN_MTU,
            "auto_route": True,
            "strict_route": True,
            "stack": defaults.SINGBOX_TUN_STACK,
        }],
        "outbounds": [share_link_outbound(link, server_ip), {"type": "direct", "tag": DIRECT_TAG}],
        "route": {
            "rules": [
                {"action": "sniff"},
                {"protocol": "dns", "action": "hijack-dns"},
                {"ip_is_private": True, "outbound": DIRECT_TAG},
                *([{"domain": list(direct_domains), "outbound": DIRECT_TAG}] if direct_domains else []),
            ],
            "final": PROXY_TAG,
            "auto_detect_interface": True,
        },
    }


def build_vless_config(link: str, interface: str, server_ip: Optional[str] = None,
                       options: VlessOptions = VlessOptions(), direct_domains: Sequence[str] = ()) -> Json:
    return build_proxy_config(link, interface, server_ip, options, direct_domains)


# ── user-supplied sing-box JSON ─────────────────────────────────────

def _dicts(value: Any) -> List[Json]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def validate_user_singbox(obj: Any) -> Json:
    """Safety checks only; schema validation is `sing-box check`'s job."""
    if not isinstance(obj, dict):
        raise ConfigImportError("JSON config must be an object")
    cfg: Json = obj

    inbounds = _dicts(cfg.get("inbounds"))
    if sum(1 for i in inbounds if i.get("type") == "tun") != 1:
        raise ConfigImportError("sing-box config must have exactly one tun inbound")

    for key in FORBIDDEN_SECTIONS:
        if key in cfg:
            raise ConfigImportError(
                f"Section '{key}' is not allowed: it can open listeners or write files as root")

    for inbound in inbounds:
        if inbound.get("type") != "tun" and str(inbound.get("listen", "")).strip() not in LOOPBACK_LISTEN:
            name = inbound.get("tag") or inbound.get("type")
            raise ConfigImportError(
                f"Inbound '{name}' listens outside localhost. Only 127.0.0.1 or ::1 is allowed")
    return cfg


def prepare_user_singbox(obj: Any, interface: str) -> Json:
    """Copy of a validated user config, ready to run as `interface`.
    `log.output` is dropped so sing-box never writes to a path as root."""
    cfg = copy.deepcopy(validate_user_singbox(obj))
    tun = next(i for i in _dicts(cfg.get("inbounds")) if i.get("type") == "tun")
    tun["interface_name"] = interface
    log = cfg.get("log")
    level = log.get("level", "warn") if isinstance(log, dict) else "warn"
    cfg["log"] = {"level": level, "timestamp": True}
    return cfg
