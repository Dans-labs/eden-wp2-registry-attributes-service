import asyncio
import ipaddress
import socket
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import unquote, urljoin

import httpx
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from registry_attributes_service.config import get_settings
from registry_attributes_service.fuseki import FusekiClient
from registry_attributes_service.models import HealthResponse, RepositoryListResponse, RepositoryServicesResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.fuseki_client = FusekiClient(settings)
    app.state.proxy_client = httpx.AsyncClient(
        timeout=settings.sparql_timeout_seconds,
        follow_redirects=False,
    )
    try:
        yield
    finally:
        await app.state.fuseki_client.close()
        await app.state.proxy_client.aclose()


settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    fuseki_available = await app.state.fuseki_client.is_available()
    status = "ok" if fuseki_available else "degraded"
    return HealthResponse(status=status, fuseki_available=fuseki_available)


@app.get("/proxy")
async def proxy(url: Annotated[str, Query(description="URL to retrieve and proxy")]) -> Response:
    try:
        target_url = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise HTTPException(status_code=400, detail=f"Invalid URL: {url}") from exc

    if target_url.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only http and https URLs are allowed")

    if await _is_internal_target(target_url):
        raise HTTPException(status_code=400, detail="Internal targets are not allowed")

    try:
        upstream_response = await _get_proxy_response(target_url)
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Error retrieving URL: {exc}") from exc

    # Exclude certain headers from the upstream response before returning it to the client
    # Only forward useful response metadata, but let the current server/client connection generate its own transport headers. 
    excluded_headers = {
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
    headers = {
        header_name: header_value
        for header_name, header_value in upstream_response.headers.items()
        if header_name.lower() not in excluded_headers
    }
    return Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
        headers=headers,
        media_type=upstream_response.headers.get("content-type"),
    )


async def _get_proxy_response(target_url: httpx.URL) -> httpx.Response:
    response = await app.state.proxy_client.get(target_url)
    redirect_count = 0
    while response.has_redirect_location:
        redirect_count += 1
        if redirect_count > 20:
            raise HTTPException(status_code=502, detail="Too many redirects")

        target_url = httpx.URL(urljoin(str(target_url), response.headers["location"]))
        if target_url.scheme not in {"http", "https"}:
            raise HTTPException(status_code=400, detail="Only http and https URLs are allowed")
        if await _is_internal_target(target_url):
            raise HTTPException(status_code=400, detail="Internal targets are not allowed")

        response = await app.state.proxy_client.get(target_url)
    return response


async def _is_internal_target(target_url: httpx.URL) -> bool:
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


@app.get("/repositories", response_model=RepositoryListResponse)
async def list_repositories() -> RepositoryListResponse:
    repositories = await app.state.fuseki_client.list_repositories()
    return RepositoryListResponse(repositories=repositories)


@app.get("/repositories/{repository_id:path}/services", response_model=RepositoryServicesResponse)
async def list_repository_services(repository_id: str) -> RepositoryServicesResponse:
    repository_uri = unquote(repository_id)
    services = await app.state.fuseki_client.list_repository_services(repository_uri)
    return RepositoryServicesResponse(repository_uri=repository_uri, services=services)

