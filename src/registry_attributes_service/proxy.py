import asyncio
import ipaddress
import math
import socket
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx
from fastapi import HTTPException, Response


ALLOWED_PROXY_SCHEMES = {"http", "https"}
MAX_PROXY_REDIRECTS = 10
DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB = 10
EXCLUDED_PROXY_RESPONSE_HEADERS = {
    "connection",
    "content-encoding",
    "content-length",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


@dataclass(frozen=True)
class ProxyUpstreamResponse:
    content: bytes
    status_code: int
    headers: httpx.Headers


class ProxyRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._requests: defaultdict[str, deque[float]] = defaultdict(deque)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._sweep_lock = asyncio.Lock()
        self._last_sweep = time.monotonic()

    async def check(self, client_key: str) -> None:
        if self._max_requests <= 0 or self._window_seconds <= 0:
            return

        now = time.monotonic()
        oldest_allowed = now - self._window_seconds
        async with self._locks[client_key]:
            client_requests = self._requests[client_key]
            while client_requests and client_requests[0] <= oldest_allowed:
                client_requests.popleft()

            if len(client_requests) >= self._max_requests:
                retry_after_seconds = max(1, math.ceil(client_requests[0] + self._window_seconds - now))
                raise HTTPException(
                    status_code=429,
                    detail="Proxy rate limit exceeded",
                    headers={"Retry-After": str(retry_after_seconds)},
                )

            client_requests.append(now)

        await self._evict_stale_clients(now, oldest_allowed)

    async def _evict_stale_clients(self, now: float, oldest_allowed: float) -> None:
        # Bound growth of _requests/_locks (one entry per distinct client_key ever seen)
        # by sweeping at most once per window instead of on every call.
        if now - self._last_sweep < self._window_seconds:
            return

        async with self._sweep_lock:
            if now - self._last_sweep < self._window_seconds:
                return
            self._last_sweep = now

            stale_keys = [
                key
                for key, timestamps in self._requests.items()
                if not timestamps or timestamps[-1] <= oldest_allowed
            ]
            for key in stale_keys:
                lock = self._locks.get(key)
                if lock is not None and lock.locked():
                    continue
                self._requests.pop(key, None)
                self._locks.pop(key, None)


def create_proxy_client(timeout_seconds: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=False,
    )


def create_proxy_rate_limiter(max_requests: int, window_seconds: float) -> ProxyRateLimiter:
    return ProxyRateLimiter(max_requests=max_requests, window_seconds=window_seconds)


async def proxy_url(
    proxy_client: httpx.AsyncClient,
    url: str,
    rate_limiter: ProxyRateLimiter | None = None,
    client_key: str | None = None,
    max_response_size_mb: int = DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB,
) -> Response:
    if rate_limiter is not None:
        await rate_limiter.check(client_key or "unknown")

    target_url = _parse_proxy_url(url)
    upstream_response = await _get_proxy_response(
        proxy_client,
        "GET",
        target_url,
        read_body=True,
        max_response_size_mb=max_response_size_mb,
    )
    return _build_proxy_response(upstream_response)


async def proxy_head_url(
    proxy_client: httpx.AsyncClient,
    url: str,
    rate_limiter: ProxyRateLimiter | None = None,
    client_key: str | None = None,
) -> Response:
    if rate_limiter is not None:
        await rate_limiter.check(client_key or "unknown")

    target_url = _parse_proxy_url(url)
    upstream_response = await _get_proxy_response(
        proxy_client,
        "HEAD",
        target_url,
        read_body=False,
    )
    return _build_proxy_response(upstream_response)


def _parse_proxy_url(url: str) -> httpx.URL:
    try:
        target_url = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise HTTPException(status_code=400, detail=f"Invalid URL: {url}") from exc

    _validate_proxy_url(target_url)
    return target_url


def _validate_proxy_url(target_url: httpx.URL) -> None:
    if target_url.scheme not in ALLOWED_PROXY_SCHEMES:
        raise HTTPException(status_code=400, detail="Only http and https URLs are allowed")


async def _get_proxy_response(
    proxy_client: httpx.AsyncClient,
    method: str,
    target_url: httpx.URL,
    read_body: bool,
    max_response_size_mb: int = DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB,
) -> ProxyUpstreamResponse:
    try:
        redirect_count = 0
        while True:
            # Pin the connection to the validated IP so a second, unvalidated DNS
            # resolution inside httpx can't be used to bypass the SSRF check (DNS rebinding).
            pinned_target = await _resolve_pinned_target(target_url)
            async with proxy_client.stream(
                method,
                pinned_target.url,
                headers=pinned_target.headers,
                extensions=pinned_target.extensions,
            ) as response:
                if not response.has_redirect_location:
                    content = b""
                    if read_body:
                        content = await _read_limited_response_content(response, max_response_size_mb)
                    return ProxyUpstreamResponse(
                        content=content,
                        status_code=response.status_code,
                        headers=response.headers,
                    )

                redirect_count += 1
                if redirect_count > MAX_PROXY_REDIRECTS:
                    raise HTTPException(status_code=502, detail="Too many redirects")

                try:
                    target_url = httpx.URL(urljoin(str(target_url), response.headers["location"]))
                except httpx.InvalidURL as exc:
                    raise HTTPException(status_code=502, detail="Invalid redirect URL") from exc
                _validate_proxy_url(target_url)
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Error retrieving URL: {exc}") from exc


async def _read_limited_response_content(response: httpx.Response, max_response_size_mb: int) -> bytes:
    max_response_size_bytes = _megabytes_to_bytes(max_response_size_mb)
    content_length = response.headers.get("content-length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError:
            declared_size = None
        if declared_size is not None and declared_size > max_response_size_bytes:
            raise HTTPException(status_code=413, detail=f"Upstream response exceeds {max_response_size_mb} MB limit")

    chunks: list[bytes] = []
    total_size = 0
    async for chunk in response.aiter_bytes():
        total_size += len(chunk)
        if total_size > max_response_size_bytes:
            raise HTTPException(status_code=413, detail=f"Upstream response exceeds {max_response_size_mb} MB limit")
        chunks.append(chunk)

    return b"".join(chunks)


def _megabytes_to_bytes(megabytes: int) -> int:
    return megabytes * 1024 * 1024


@dataclass(frozen=True)
class PinnedProxyTarget:
    url: httpx.URL
    headers: dict[str, str]
    extensions: dict[str, object]


async def _resolve_pinned_target(target_url: httpx.URL) -> PinnedProxyTarget:
    host = target_url.host
    if not host:
        raise HTTPException(status_code=400, detail="Internal targets are not allowed")

    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_internal_ip_address(literal_ip):
            raise HTTPException(status_code=400, detail="Internal targets are not allowed")
        return PinnedProxyTarget(url=target_url, headers={}, extensions={})

    resolved_ip = await _resolve_safe_ip(host, target_url.port)

    # Connect to the validated IP directly; httpx must not re-resolve `host` itself,
    # otherwise a rebinding attacker could return a different (internal) IP on the
    # second lookup. Host/SNI are preserved so virtual hosting and TLS cert checks
    # still target the original hostname.
    pinned_url = target_url.copy_with(host=resolved_ip)
    port_suffix = "" if target_url.port is None else f":{target_url.port}"
    return PinnedProxyTarget(
        url=pinned_url,
        headers={"Host": f"{host}{port_suffix}"},
        extensions={"sni_hostname": host},
    )


async def _resolve_safe_ip(host: str, port: int | None) -> str:
    try:
        address_infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(status_code=502, detail=f"Could not resolve host: {host}") from exc

    resolved_ips = [address_info[4][0] for address_info in address_infos]
    if any(_is_internal_ip_address(ipaddress.ip_address(resolved_ip)) for resolved_ip in resolved_ips):
        raise HTTPException(status_code=400, detail="Internal targets are not allowed")

    return resolved_ips[0]


def _is_internal_ip_address(ip_address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(
        (
            ip_address.is_loopback,
            ip_address.is_private,
            ip_address.is_link_local,
            ip_address.is_multicast,
            ip_address.is_reserved,
            ip_address.is_unspecified,
        )
    )


def _build_proxy_response(upstream_response: ProxyUpstreamResponse) -> Response:
    headers = {
        header_name: header_value
        for header_name, header_value in upstream_response.headers.items()
        if header_name.lower() not in EXCLUDED_PROXY_RESPONSE_HEADERS
    }
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        headers=headers,
        media_type=upstream_response.headers.get("content-type"),
    )