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
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote

from . import defaults
from .errors import ConfigImportError
from .runner import CommandRunner

Fetcher = Callable[[str], str]
SUPPORTED_SCHEMES = ("vless://",)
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

        return cls(
            url=str(obj["url"]),
            server=str(obj["server"]),
            link=str(obj["link"]),
            servers=tuple(servers),
            pings=pings,
            checked_at=checked_at,
            favorites=favorites,
            sort_by=sort_by,
        )


def is_subscription_url(text: str) -> bool:
    return re.fullmatch(r"https?://\S+", text.strip()) is not None


def parse_subscription(body: str) -> List[Server]:
    """Share links from a subscription body (base64 or plain, one per line).
    Unsupported schemes are skipped."""
    text = body.strip()
    if not re.match(r"^[a-z0-9]+://", text):
        # Panels use either the standard or the URL-safe alphabet.
        compact = re.sub(r"\s+", "", text).replace("-", "+").replace("_", "/")
        try:
            text = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            raise ConfigImportError("Подписка не в формате v2ray (ожидался список ссылок или base64)")
    servers: List[Server] = []
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith(SUPPORTED_SCHEMES):
            name = unquote(line.split("#", 1)[1]).strip() if "#" in line else ""
            servers.append(Server(name=name or f"Сервер {len(servers) + 1}", link=line))
    if not servers:
        raise ConfigImportError("В подписке нет серверов VLESS")
    return servers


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
            raise ConfigImportError("Ссылка на подписку должна начинаться с http:// или https://")
        r = runner.run(["curl", "-sSfL", "--max-time", "15", "--max-filesize", str(defaults.MAX_IMPORT_BYTES),
                        "-A", defaults.SUBSCRIPTION_USER_AGENT, url], timeout=20)
        if not r.ok:
            raise ConfigImportError(f"Не удалось скачать подписку: {r.stderr.strip() or f'curl rc={r.returncode}'}")
        return r.stdout
    return fetch


def refresh(cfg: SubscriptionConfig, fetch: Fetcher) -> SubscriptionConfig:
    """Current link for the stored server; raises if fetching or lookup fails."""
    servers = parse_subscription(fetch(cfg.url))
    server = find_server(servers, cfg.server)
    if server is None:
        raise ConfigImportError(f"Сервера «{cfg.server}» больше нет в подписке")
    valid_names = {s.name for s in servers}
    kept_pings = {k: v for k, v in cfg.pings.items() if k in valid_names}
    kept_favs = tuple(f for f in cfg.favorites if f in valid_names)
    return SubscriptionConfig(
        url=cfg.url,
        server=cfg.server,
        link=server.link,
        servers=tuple(servers),
        pings=kept_pings,
        checked_at=cfg.checked_at,
        favorites=kept_favs,
        sort_by=cfg.sort_by,
    )
