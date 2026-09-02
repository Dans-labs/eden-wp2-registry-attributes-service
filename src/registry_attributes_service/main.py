from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import unquote

from fastapi import FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from registry_attributes_service.config import get_settings
from registry_attributes_service.fuseki import FusekiClient
from registry_attributes_service.models import HealthResponse, RepositoryListResponse, RepositoryServicesResponse
from registry_attributes_service.proxy import create_proxy_client, create_proxy_rate_limiter, proxy_head_url, proxy_url


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.fuseki_client = FusekiClient(settings)
    app.state.proxy_client = create_proxy_client(settings.sparql_timeout_seconds)
    app.state.proxy_rate_limiter = create_proxy_rate_limiter(
        settings.proxy_rate_limit_requests,
        settings.proxy_rate_limit_window_seconds,
    )
    app.state.proxy_max_response_size_mb = settings.proxy_max_response_size_mb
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

# Note that we need to handle HEAD specifically, otherwise we get the default head behavior of FastAPI (via GET) which is not what we want
#@app.api_route("/proxy", methods=["GET", "HEAD"])
# Can not use the api_route due to a Swagger bug which make the docs page wrong for the HEAD request
@app.head("/proxy")
@app.get("/proxy")
async def proxy(request: Request, url: Annotated[str, Query(description="URL to retrieve and proxy")]) -> Response:
    client_key = request.client.host if request.client else "unknown"
    if request.method == "HEAD":
        return await proxy_head_url(app.state.proxy_client, url, app.state.proxy_rate_limiter, client_key)
    return await proxy_url(
        app.state.proxy_client,
        url,
        app.state.proxy_rate_limiter,
        client_key,
        app.state.proxy_max_response_size_mb,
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

