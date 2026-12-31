"""v2ray-style subscriptions: a URL that returns share links (usually base64).

Stored config (ConfigKind.SUBSCRIPTION) is a small JSON: the URL, the server
the user picked (by its `#name`), the last link seen for it, plus optional
cached server list, latency probe results, favorites, and sort preference.
Before each connect the subscription is fetched again and the server's current
link is used, so rotated keys keep working; if fetching fails, the stored link is.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote, unquote, urlencode

from . import defaults
from .errors import ConfigImportError
from .runner import CommandRunner

Fetcher = Callable[[str], str]
_HY2_SCHEMES = ("hysteria2://", "hy2://")
SUPPORTED_SCHEMES = ("vless://", *_HY2_SCHEMES)
VALID_SORT_MODES = ("speed", "original")


@dataclass(frozen=True)
class Server:
    name: str
    link: str


@dataclass(frozen=True)
class SubscriptionConfig:
    url: str
    server: str
    link: str
    servers: Tuple[Server, ...] = ()
    pings: Dict[str, Optional[int]] = field(default_factory=dict)
    checked_at: Optional[float] = None
    favorites: Tuple[str, ...] = ()
    sort_by: str = "speed"

    def dumps(self) -> str:
        payload: Dict[str, Any] = {
            "url": self.url,
            "server": self.server,
            "link": self.link,
        }
        if self.servers:
            payload["servers"] = [{"name": s.name, "link": s.link} for s in self.servers]
        if self.pings:
            payload["pings"] = dict(self.pings)
        if self.checked_at is not None:
            payload["checked_at"] = self.checked_at
        if self.favorites:
            payload["favorites"] = list(self.favorites)
        if self.sort_by != "speed":
            payload["sort_by"] = self.sort_by
        return json.dumps(payload, ensure_ascii=False) + "\n"

    @classmethod
    def loads(cls, text: str) -> SubscriptionConfig:
        obj = json.loads(text)
        if not isinstance(obj, dict):
            raise ValueError("Expected JSON object")
        raw_servers = obj.get("servers")
        servers: List[Server] = []
        if isinstance(raw_servers, list):
            for entry in raw_servers:
                if isinstance(entry, dict) and isinstance(entry.get("name"), str) and isinstance(entry.get("link"), str):
                    servers.append(Server(name=entry["name"], link=entry["link"]))

        raw_pings = obj.get("pings")
        pings: Dict[str, Optional[int]] = {}
        if isinstance(raw_pings, dict):
            for key, val in raw_pings.items():
                if not isinstance(key, str):
                    continue
                if val is None:
                    pings[key] = None
                elif isinstance(val, (int, float)) and not isinstance(val, bool):
                    pings[key] = int(val)

        raw_checked = obj.get("checked_at")
        checked_at = float(raw_checked) if isinstance(raw_checked, (int, float)) and not isinstance(raw_checked, bool) else None

        raw_favs = obj.get("favorites")
        favorites = tuple(str(x) for x in raw_favs if isinstance(x, str)) if isinstance(raw_favs, list) else ()

        raw_sort = obj.get("sort_by", "speed")
        sort_by = raw_sort if isinstance(raw_sort, str) and raw_sort in VALID_SORT_MODES else "speed"

        selected = Server(str(obj["server"]), str(obj["link"]))
        renamed = _legacy_server_names(selected, servers)
        if renamed:
            servers = [Server(renamed.get(s.name, s.name), s.link) for s in servers]
            pings = {renamed.get(k, k): v for k, v in pings.items()}
            favorites = tuple(renamed.get(k, k) for k in favorites)

        return cls(
            url=str(obj["url"]),
            server=renamed.get(selected.name, selected.name),
            link=selected.link,
            servers=tuple(servers),
            pings=pings,
            checked_at=checked_at,
            favorites=favorites,
            sort_by=sort_by,
        )


def is_subscription_url(text: str) -> bool:
    return re.fullmatch(r"https?://\S+", text.strip()) is not None


_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


def _unique_name(raw_name: str, fallback_idx: int, used: Set[str]) -> str:
    base = raw_name.strip() or f"Server {fallback_idx}"
    if base not in used:
        used.add(base)
        return base
    suffix = 2
    while True:
        candidate = f"{base} ({suffix})"
        if candidate not in used:
            used.add(candidate)
            return candidate
        suffix += 1


def _link_label(link: str) -> str:
    return unquote(link.partition("#")[2]).strip()


def _link_proto(link: str) -> str:
    return "hy2" if link.lower().startswith(_HY2_SCHEMES) else "vless"


def _name_servers(links: Sequence[str]) -> List[Server]:
    """Reserve VLESS identifiers from pre-Hysteria subscriptions, retaining provider order."""
    used: Set[str] = set()
    names = [""] * len(links)
    hy2_indices: List[int] = []
    for idx, link in enumerate(links):
        if link.lower().startswith(_HY2_SCHEMES):
            hy2_indices.append(idx)
            continue
        names[idx] = _unique_name(_link_label(link), idx + 1 - len(hy2_indices), used)
    for number, idx in enumerate(hy2_indices, 1):
        label = _link_label(links[idx]) or f"Hysteria2 {number}"
        names[idx] = _unique_name(label, number, used)
    return [Server(name, link) for name, link in zip(names, links)]


def _legacy_server_names(selected: Server, servers: Sequence[Server]) -> Dict[str, str]:
    """Migrate translated names and older caches numbered across all protocols."""
    def legacy_number(server: Server) -> Optional[str]:
        match = re.fullmatch(r"Сервер ([1-9][0-9]*)(?: \([0-9]+\))?", server.name)
        return match.group(1) if match and not _link_label(server.link) else None

    renamed: Dict[str, str] = {}
    if servers and any(legacy_number(s) or s.link.lower().startswith(_HY2_SCHEMES) for s in servers):
        canonical = _name_servers([s.link for s in servers])
        if [s.name for s in servers] != [s.name for s in canonical]:
            renamed = {old.name: new.name for old, new in zip(servers, canonical) if old.name != new.name}

    # Older releases stored only the selection, without a cached list.
    number = legacy_number(selected)
    if number and selected.name not in renamed:
        renamed[selected.name] = f"Server {number}"
    return renamed


def reconcile_servers(
    old: SubscriptionConfig,
    new_servers: Sequence[Server],
) -> Tuple[Optional[Server], Dict[str, Optional[int]], Tuple[str, ...]]:
    """Maps stored selection, pings, and favorites onto a freshly parsed server list
    without letting a newly added VLESS server hijack an existing Hysteria2 choice
    (or vice versa) when both share the same provider label."""
    old_by_name: Dict[str, Server] = {s.name: s for s in old.servers}
    if old.server not in old_by_name:
        old_by_name[old.server] = Server(old.server, old.link)

    new_by_name: Dict[str, Server] = {s.name: s for s in new_servers}
    name_map: Dict[str, str] = {}
    claimed_new: Set[str] = set()

    # Pass 1: keep exact name matches when protocol matches.
    for old_name, old_srv in old_by_name.items():
        candidate = new_by_name.get(old_name)
        if candidate is not None and _link_proto(candidate.link) == _link_proto(old_srv.link):
            name_map[old_name] = candidate.name
            claimed_new.add(candidate.name)

    # Pass 2: match renamed servers (e.g. Hysteria2 "Frankfurt" -> "Frankfurt (2)"
    # after a VLESS "Frankfurt" was added) by exact link first, then (proto, label).
    for old_name, old_srv in old_by_name.items():
        if old_name in name_map:
            continue
        proto = _link_proto(old_srv.link)
        old_label = _link_label(old_srv.link)
        matched: Optional[Server] = None
        for cand in new_servers:
            if cand.name in claimed_new or _link_proto(cand.link) != proto:
                continue
            if cand.link == old_srv.link:
                matched = cand
                break
        if matched is None and old_label:
            for cand in new_servers:
                if cand.name in claimed_new or _link_proto(cand.link) != proto:
                    continue
                if _link_label(cand.link) == old_label:
                    matched = cand
                    break
        if matched is not None:
            name_map[old_name] = matched.name
            claimed_new.add(matched.name)

    selected_name = name_map.get(old.server)
    selected_srv = new_by_name.get(selected_name) if selected_name is not None else None

    valid_names = set(new_by_name)
    new_pings: Dict[str, Optional[int]] = {}
    for k, v in old.pings.items():
        mapped = name_map.get(k)
        if mapped is not None and mapped in valid_names:
            new_pings[mapped] = v
        elif k not in old_by_name and k in valid_names:
            new_pings[k] = v

    new_favs_list: List[str] = []
    seen_favs: Set[str] = set()
    for fav in old.favorites:
        mapped = name_map.get(fav) if fav in old_by_name else (fav if fav in valid_names else None)
        if mapped is not None and mapped in valid_names and mapped not in seen_favs:
            seen_favs.add(mapped)
            new_favs_list.append(mapped)

    return selected_srv, new_pings, tuple(new_favs_list)


def _has_plain_links(text: str) -> bool:
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _SCHEME_RE.match(line):
            return True
    return False


def _xray_outbound_to_vless(outbound: Dict[str, Any], remarks: str) -> Optional[Tuple[str, str]]:
    if str(outbound.get("protocol") or "").lower() != "vless":
        return None
    settings = outbound.get("settings")
    if not isinstance(settings, dict):
        return None
    vnext = settings.get("vnext")
    if not isinstance(vnext, list) or not vnext or not isinstance(vnext[0], dict):
        return None
    node = vnext[0]
    address = str(node.get("address") or "").strip()
    port = node.get("port")
    users = node.get("users")
    if not address or not isinstance(port, int) or isinstance(port, bool):
        return None
    if not isinstance(users, list) or not users or not isinstance(users[0], dict):
        return None
    user = users[0]
    uid = str(user.get("id") or "").strip()
    if not uid:
        return None

    params: Dict[str, str] = {}
    encryption = str(user.get("encryption") or "").strip()
    if encryption and encryption != "none":
        params["encryption"] = encryption
    flow = str(user.get("flow") or "").strip()
    if flow:
        params["flow"] = flow

    stream = outbound.get("streamSettings")
    if isinstance(stream, dict):
        network = str(stream.get("network") or "tcp").strip().lower()
        params["type"] = network
        security = str(stream.get("security") or "none").strip().lower()
        params["security"] = security

        if security == "reality":
            rs = stream.get("realitySettings")
            if isinstance(rs, dict):
                if rs.get("publicKey"):
                    params["pbk"] = str(rs["publicKey"])
                if rs.get("shortId") is not None and str(rs.get("shortId")):
                    params["sid"] = str(rs["shortId"])
                if rs.get("serverName"):
                    params["sni"] = str(rs["serverName"])
                if rs.get("fingerprint"):
                    params["fp"] = str(rs["fingerprint"])
                if rs.get("spiderX"):
                    params["spx"] = str(rs["spiderX"])
        elif security == "tls":
            ts = stream.get("tlsSettings")
            if isinstance(ts, dict):
                if ts.get("serverName"):
                    params["sni"] = str(ts["serverName"])
                if ts.get("fingerprint"):
                    params["fp"] = str(ts["fingerprint"])
                alpn = ts.get("alpn")
                if isinstance(alpn, list) and alpn:
                    params["alpn"] = ",".join(str(a) for a in alpn if a)
                if ts.get("allowInsecure"):
                    params["allowInsecure"] = "1"

        if network == "ws":
            ws = stream.get("wsSettings")
            if isinstance(ws, dict):
                if ws.get("path"):
                    params["path"] = str(ws["path"])
                headers = ws.get("headers")
                if isinstance(headers, dict) and headers.get("Host"):
                    params["host"] = str(headers["Host"])
                elif ws.get("host"):
                    params["host"] = str(ws["host"])
        elif network == "grpc":
            grpc = stream.get("grpcSettings")
            if isinstance(grpc, dict) and grpc.get("serviceName"):
                params["serviceName"] = str(grpc["serviceName"])
        elif network == "httpupgrade":
            hu = stream.get("httpupgradeSettings")
            if isinstance(hu, dict):
                if hu.get("path"):
                    params["path"] = str(hu["path"])
                if hu.get("host"):
                    params["host"] = str(hu["host"])
        elif network in ("xhttp", "splithttp"):
            xh = stream.get("xhttpSettings") or stream.get("splithttpSettings")
            if isinstance(xh, dict):
                if xh.get("path"):
                    params["path"] = str(xh["path"])
                if xh.get("host"):
                    params["host"] = str(xh["host"])
                if xh.get("mode"):
                    params["mode"] = str(xh["mode"])

    host_part = f"[{address}]" if ":" in address and not address.startswith("[") else address
    query = urlencode(params)
    label = remarks or str(outbound.get("tag") or "").strip()
    frag = f"#{quote(label, safe='')}" if label else ""
    link = f"vless://{quote(uid, safe='')}@{host_part}:{port}"
    if query:
        link = f"{link}?{query}"
    return label, f"{link}{frag}"


def _parse_xray_json(text: str) -> Optional[List[Server]]:
    if not (text.startswith("{") or text.startswith("[")):
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    configs: List[Dict[str, Any]] = []
    if isinstance(parsed, dict):
        configs = [parsed]
    elif isinstance(parsed, list):
        configs = [item for item in parsed if isinstance(item, dict)]
    else:
        return None

    servers: List[Server] = []
    used: Set[str] = set()
    for cfg in configs:
        remarks = str(cfg.get("remarks") or "").strip()
        outbounds = cfg.get("outbounds")
        if not isinstance(outbounds, list):
            continue
        for outbound in outbounds:
            if not isinstance(outbound, dict):
                continue
            converted = _xray_outbound_to_vless(outbound, remarks)
            if converted is None:
                continue
            raw_name, link = converted
            servers.append(Server(name=_unique_name(raw_name, len(servers) + 1, used), link=link))
            break
    if not servers:
        raise ConfigImportError("No supported servers (VLESS / Hysteria2) found in subscription")
    return servers


def parse_subscription(body: str) -> List[Server]:
    """Share links from a subscription body (base64, plain, or Xray JSON).
    Unsupported schemes are skipped and duplicate server names are disambiguated."""
    text = body.lstrip("\ufeff").strip()
    if not text:
        raise ConfigImportError("Subscription is empty")

    xray_servers = _parse_xray_json(text)
    if xray_servers is not None:
        return xray_servers

    if not _has_plain_links(text):
        # Panels use either the standard or the URL-safe alphabet.
        compact = re.sub(r"\s+", "", text).replace("-", "+").replace("_", "/").rstrip("=")
        try:
            text = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            raise ConfigImportError("Unsupported subscription format (expected share links, base64, or Xray JSON)")
        text = text.lstrip("\ufeff").strip()
        xray_decoded = _parse_xray_json(text)
        if xray_decoded is not None:
            return xray_decoded

    lines = (line.strip() for line in text.splitlines())
    links = [line for line in lines if line.lower().startswith(SUPPORTED_SCHEMES)]
    if not links:
        raise ConfigImportError("No supported servers (VLESS / Hysteria2) found in subscription")
    return _name_servers(links)


def find_server(servers: Sequence[Server], name: str) -> Optional[Server]:
    for server in servers:
        if server.name == name:
            return server
    return None


def sort_servers(
    servers: Sequence[Server],
    pings: Dict[str, Optional[int]],
    favorites: Iterable[str] = (),
    sort_by: str = "speed",
) -> List[Server]:
    """Orders servers by speed (favorites pinned first) or original subscription order."""
    if sort_by == "original":
        return list(servers)

    fav_set = set(favorites)
    indexed = list(enumerate(servers))

    def key(item: Tuple[int, Server]) -> Tuple[int, int, int, int]:
        idx, srv = item
        is_not_fav = 0 if srv.name in fav_set else 1
        if srv.name not in pings:
            return (is_not_fav, 1, 0, idx)
        ms = pings[srv.name]
        if ms is None:
            return (is_not_fav, 2, 0, idx)
        return (is_not_fav, 0, ms, idx)

    indexed.sort(key=key)
    return [srv for _, srv in indexed]


def fastest_server(servers: Sequence[Server], pings: Dict[str, Optional[int]]) -> Optional[str]:
    """Name of the reachable server with the lowest latency, or None."""
    best_name: Optional[str] = None
    best_ms: Optional[int] = None
    for srv in servers:
        ms = pings.get(srv.name)
        if ms is None:
            continue
        if best_ms is None or ms < best_ms:
            best_ms = ms
            best_name = srv.name
    return best_name


def curl_fetcher(runner: CommandRunner) -> Fetcher:
    def fetch(url: str) -> str:
        if not is_subscription_url(url):
            raise ConfigImportError("Subscription URL must start with http:// or https://")
        r = runner.run(["curl", "-sSfL", "--max-time", "15", "--max-filesize", str(defaults.MAX_IMPORT_BYTES),
                        "-A", defaults.SUBSCRIPTION_USER_AGENT, "--", url], timeout=20)
        if not r.ok:
            raise ConfigImportError(f"Failed to download subscription: {r.stderr.strip() or f'curl rc={r.returncode}'}")
        return r.stdout
    return fetch


def refresh(cfg: SubscriptionConfig, fetch: Fetcher) -> SubscriptionConfig:
    """Current link for the stored server; raises if fetching or lookup fails."""
    servers = parse_subscription(fetch(cfg.url))
    server, kept_pings, kept_favs = reconcile_servers(cfg, servers)
    if server is None:
        raise ConfigImportError(f"Server '{cfg.server}' is no longer in the subscription")
    return SubscriptionConfig(
        url=cfg.url,
        server=server.name,
        link=server.link,
        servers=tuple(servers),
        pings=kept_pings,
        checked_at=cfg.checked_at,
        favorites=kept_favs,
        sort_by=cfg.sort_by,
    )
