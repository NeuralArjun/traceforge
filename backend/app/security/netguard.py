"""SSRF and DNS-rebinding defence, domain authorization and the only outbound HTTP client."""

import asyncio
import ipaddress
import socket
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.config import get_settings

DESTRUCTIVE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
ALLOWED_METHODS = {"GET", "HEAD", "OPTIONS"} | DESTRUCTIVE_METHODS
METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}
METADATA_IPS = {ipaddress.ip_address(a) for a in ("169.254.169.254", "100.100.100.200", "fd00:ec2::254", "168.63.129.16")}


class BlockedTarget(ValueError):
    pass


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    url: str


def parse_target(url: str) -> Target:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https", "ws", "wss"):
        raise BlockedTarget("Only http, https, ws and wss URLs are allowed")
    if parts.username or parts.password:
        raise BlockedTarget("Credentials in URLs are not allowed")
    try:
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port
    except ValueError as exc:
        raise BlockedTarget("Invalid port") from exc
    if not host:
        raise BlockedTarget("URL has no host")
    return Target(parts.scheme, host, port or (443 if parts.scheme in ("https", "wss") else 80), url.strip())


def _unwrap(ip):
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip.sixtofour:
            return ip.sixtofour
        if ip.teredo:
            return ip.teredo[1]
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def check_address(address: str, host: str, port: int) -> None:
    ip = _unwrap(ipaddress.ip_address(address.split("%")[0]))
    if ip in METADATA_IPS or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise BlockedTarget(f"{host} resolves to a blocked address")
    if ip.is_global:
        return
    if (host, port) in get_settings().local_target_set:
        return
    raise BlockedTarget(
        f"{host}:{port} is an internal address. Add it to TRACEFORGE_LOCAL_TARGETS only if it is your own test server."
    )


async def resolve_checked(host: str, port: int) -> str:
    """Resolve once, validate every answer and return the address to connect to."""
    if host in METADATA_HOSTS:
        raise BlockedTarget("Cloud metadata endpoints are blocked")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise BlockedTarget(f"Cannot resolve {host}") from exc
    addresses = [info[4][0] for info in infos]
    for address in addresses:
        check_address(address, host, port)
    ipv4 = [a for a in addresses if ":" not in a]
    return (ipv4 or addresses)[0]


def is_authorized(host: str, port: int, domains) -> bool:
    """`domains` are AuthorizedDomain rows. Only attested entries count."""
    for domain in domains:
        if not domain.attested:
            continue
        name = domain.hostname
        matches = host == name or (name.startswith("*.") and host.endswith(name[1:]))
        if matches and (port == domain.port if domain.port else port in (80, 443)):
            return True
    return False


def require_authorized(url: str, domains) -> Target:
    target = parse_target(url)
    if not is_authorized(target.host, target.port, domains):
        raise BlockedTarget(f"{target.host}:{target.port} is not an authorized domain for this project")
    return target


class RateLimiter:
    """Sliding one-minute window per host. Uses Redis when configured."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._redis = None

    def check(self, host: str) -> None:
        settings = get_settings()
        limit = settings.requests_per_minute
        if settings.redis_url:
            import redis

            self._redis = self._redis or redis.Redis.from_url(settings.redis_url)
            key = f"tf:rate:{host}:{int(time.time() // 60)}"
            count = self._redis.incr(key)
            self._redis.expire(key, 120)
            if count > limit:
                raise BlockedTarget(f"Local request limit of {limit}/minute reached for {host}")
            return
        window, now = self._hits[host], time.monotonic()
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit:
            raise BlockedTarget(f"Local request limit of {limit}/minute reached for {host}")
        window.append(now)


rate_limiter = RateLimiter()


@dataclass
class SafeResponse:
    status: int
    headers: dict
    content: bytes
    truncated: bool
    duration_ms: float
    url: str

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


async def safe_request(
    method: str,
    url: str,
    domains,
    headers: dict | None = None,
    body: bytes | None = None,
    timeout: float = 30,
    max_redirects: int = 3,
    max_bytes: int = 2_000_000,
) -> SafeResponse:
    """Send one request to an authorized domain, pinned to a validated IP address."""
    method = method.upper()
    if method not in ALLOWED_METHODS:
        raise BlockedTarget(f"Method {method} is not supported")
    headers = {k: v for k, v in (headers or {}).items() if k.lower() not in ("host", "content-length")}
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
        for _ in range(max_redirects + 1):
            target = require_authorized(url, domains)
            rate_limiter.check(target.host)
            ip = await resolve_checked(target.host, target.port)
            pinned = httpx.URL(url).copy_with(host=ip)
            host_header = target.host if target.port in (80, 443) else f"{target.host}:{target.port}"
            request = client.build_request(
                method, pinned, headers={**headers, "Host": host_header}, content=body,
                extensions={"sni_hostname": target.host},
            )
            response = await client.send(request, stream=True)
            try:
                location = response.headers.get("location")
                if response.is_redirect and location and method in ("GET", "HEAD"):
                    next_url = urljoin(url, location)
                    if parse_target(next_url).host != target.host:
                        headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "cookie", "x-api-key")}
                    url = next_url
                    continue
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= max_bytes:
                        break
                content = b"".join(chunks)
                return SafeResponse(
                    response.status_code, dict(response.headers), content[:max_bytes], size >= max_bytes,
                    round((time.perf_counter() - started) * 1000, 1), url,
                )
            finally:
                await response.aclose()
    raise BlockedTarget("Too many redirects")
