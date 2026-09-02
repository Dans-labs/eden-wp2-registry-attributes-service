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
MAX_PROXY_REDIRECTS = 20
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
        self._lock = asyncio.Lock()

    async def check(self, client_key: str) -> None:
        if self._max_requests <= 0 or self._window_seconds <= 0:
            return

        now = time.monotonic()
        oldest_allowed = now - self._window_seconds
        async with self._lock:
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
    await _raise_if_internal_target(target_url)

    try:
        redirect_count = 0
        while True:
            async with proxy_client.stream(method, target_url) as response:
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

                target_url = httpx.URL(urljoin(str(target_url), response.headers["location"]))
                _validate_proxy_url(target_url)
                await _raise_if_internal_target(target_url)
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


async def _raise_if_internal_target(target_url: httpx.URL) -> None:
    if await is_internal_target(target_url):
        raise HTTPException(status_code=400, detail="Internal targets are not allowed")


async def is_internal_target(target_url: httpx.URL) -> bool:
    if target_url.host is None:
        return True

    try:
        return _is_internal_ip_address(ipaddress.ip_address(target_url.host))
    except ValueError:
        pass

    try:
        address_infos = await asyncio.get_running_loop().getaddrinfo(
            target_url.host,
            target_url.port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror:
        return False

    return any(_is_internal_ip_address(ipaddress.ip_address(address_info[4][0])) for address_info in address_infos)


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