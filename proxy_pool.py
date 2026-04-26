import threading
import time
from dataclasses import dataclass, field
from urllib.parse import quote, urlparse

COOLDOWN_SECONDS = 60.0


class ParseError(ValueError):
    pass


def parse_line(line: str) -> str:
    """Normalize a pasted proxy line to an httpx-compatible URL.

    Accepts:
      - host:port
      - host:port:user:pass
      - http://host:port
      - http://user:pass@host:port
      - https://...
      - socks5://user:pass@host:port
    """
    s = line.strip()
    if not s:
        raise ParseError("empty line")

    if "://" in s:
        u = urlparse(s)
        if u.scheme not in ("http", "https", "socks5", "socks5h", "socks4"):
            raise ParseError(f"unsupported scheme: {u.scheme}")
        if not u.hostname or not u.port:
            raise ParseError("missing host or port")
        return s

    parts = s.split(":")
    if len(parts) == 2:
        host, port = parts
        _validate_host_port(host, port)
        return f"http://{host}:{port}"
    if len(parts) == 4:
        host, port, user, pwd = parts
        _validate_host_port(host, port)
        return f"http://{quote(user, safe='')}:{quote(pwd, safe='')}@{host}:{port}"
    raise ParseError("expected host:port or host:port:user:pass")


def _validate_host_port(host: str, port: str) -> None:
    if not host:
        raise ParseError("empty host")
    try:
        p = int(port)
    except ValueError as e:
        raise ParseError(f"bad port: {port!r}") from e
    if not (0 < p < 65536):
        raise ParseError(f"port out of range: {p}")


@dataclass
class _ProxyState:
    url: str
    cooldown_until: float = 0.0
    last_used: float = 0.0
    last_status: str = "idle"  # idle | ok | cooldown | error


class ProxyPool:
    """Round-robin pool with per-proxy cooldown on errors."""

    def __init__(self, urls: list[str]):
        self._states: list[_ProxyState] = [_ProxyState(url=u) for u in urls]
        self._idx = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._states)

    def next(self) -> str | None:
        with self._lock:
            if not self._states:
                return None
            now = time.monotonic()
            for _ in range(len(self._states)):
                s = self._states[self._idx]
                self._idx = (self._idx + 1) % len(self._states)
                if s.cooldown_until <= now:
                    s.last_used = now
                    return s.url
            return None  # all cooling down

    def report_error(self, url: str) -> None:
        with self._lock:
            for s in self._states:
                if s.url == url:
                    s.cooldown_until = time.monotonic() + COOLDOWN_SECONDS
                    s.last_status = "cooldown"
                    return

    def report_ok(self, url: str) -> None:
        with self._lock:
            for s in self._states:
                if s.url == url:
                    s.last_status = "ok"
                    return

    def snapshot(self) -> list[dict]:
        with self._lock:
            now = time.monotonic()
            return [
                {
                    "url": s.url,
                    "last_status": s.last_status,
                    "cooldown_remaining": max(0, int(s.cooldown_until - now)),
                }
                for s in self._states
            ]
