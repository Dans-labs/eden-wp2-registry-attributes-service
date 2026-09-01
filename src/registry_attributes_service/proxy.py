import asyncio
import ipaddress
import socket
from urllib.parse import urljoin

import httpx
from fastapi import HTTPException, Response


ALLOWED_PROXY_SCHEMES = {"http", "https"}
MAX_PROXY_REDIRECTS = 20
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


def create_proxy_client(timeout_seconds: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=False,
    )


async def proxy_url(proxy_client: httpx.AsyncClient, url: str) -> Response:
    target_url = _parse_proxy_url(url)
    upstream_response = await _get_proxy_response(proxy_client, target_url)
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


async def _get_proxy_response(proxy_client: httpx.AsyncClient, target_url: httpx.URL) -> httpx.Response:
    await _raise_if_internal_target(target_url)

    try:
        response = await proxy_client.get(target_url)
        redirect_count = 0
        while response.has_redirect_location:
            redirect_count += 1
            if redirect_count > MAX_PROXY_REDIRECTS:
                raise HTTPException(status_code=502, detail="Too many redirects")

            target_url = httpx.URL(urljoin(str(target_url), response.headers["location"]))
            _validate_proxy_url(target_url)
            await _raise_if_internal_target(target_url)

            response = await proxy_client.get(target_url)
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Error retrieving URL: {exc}") from exc

    return response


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
        return True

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


def _build_proxy_response(upstream_response: httpx.Response) -> Response:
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