import asyncio
import socket

import httpx
import pytest
from fastapi import HTTPException

from registry_attributes_service import proxy
from registry_attributes_service.config import Settings
from registry_attributes_service.main import app


# Public example.com IP literal. These tests use fake upstream clients and never connect to it;
# the literal keeps SSRF validation deterministic by avoiding DNS resolution in tests.
PUBLIC_TEST_URL = "http://93.184.216.34"
PROXY_TEST_MAX_RESPONSE_SIZE_MB = 1
PROXY_TEST_MAX_RESPONSE_SIZE_BYTES = PROXY_TEST_MAX_RESPONSE_SIZE_MB * 1024 * 1024
MISSING_APP_STATE = object()


class ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]):
        self._chunks = chunks

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk


class StreamContext:
    def __init__(self, response: httpx.Response):
        self._response = response

    async def __aenter__(self) -> httpx.Response:
        return self._response

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self._response.aclose()


class FakeProxyClient:
    def __init__(self, responses: list[httpx.Response]):
        self._responses = responses
        self.requests: list[httpx.Request] = []

    def stream(
        self,
        method: str,
        target_url: httpx.URL,
        headers: dict[str, str] | None = None,
        extensions: dict[str, object] | None = None,
    ) -> StreamContext:
        request = httpx.Request(method, target_url, headers=headers, extensions=extensions)
        self.requests.append(request)
        response = self._responses.pop(0)
        response.request = request
        return StreamContext(response)


def run_async(awaitable):
    return asyncio.run(awaitable)


def response(status_code: int = 200, content: bytes = b"ok", headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status_code, content=content, headers=headers)


async def get_proxy_route_response(url: str, method: str = "GET") -> httpx.Response:
    # Disable ASGI lifespan handling: it would re-run the app's lifespan and overwrite the
    # app.state.* values these tests patch, causing the real proxy client/rate limiter to be used.
    try:
        transport = httpx.ASGITransport(app=app, lifespan="off")
    except TypeError:
        transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.request(method, "/proxy", params={"url": url})


def replace_app_state(name: str, value):
    original_value = getattr(app.state, name, MISSING_APP_STATE)
    setattr(app.state, name, value)
    return original_value


def restore_app_state(name: str, value) -> None:
    if value is MISSING_APP_STATE:
        delattr(app.state, name)
        return
    setattr(app.state, name, value)


def test_proxy_route_returns_upstream_response() -> None:
    fake_client = FakeProxyClient(
        [response(203, b"proxied", {"content-type": "text/plain", "content-length": "7"})]
    )
    rate_limiter = proxy.create_proxy_rate_limiter(max_requests=60, window_seconds=60)

    original_proxy_client = replace_app_state("proxy_client", fake_client)
    original_rate_limiter = replace_app_state("proxy_rate_limiter", rate_limiter)
    original_max_response_size = replace_app_state("proxy_max_response_size_mb", proxy.DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB)
    try:
        proxied_response = run_async(get_proxy_route_response(f"{PUBLIC_TEST_URL}/data"))
    finally:
        restore_app_state("proxy_client", original_proxy_client)
        restore_app_state("proxy_rate_limiter", original_rate_limiter)
        restore_app_state("proxy_max_response_size_mb", original_max_response_size)

    assert proxied_response.status_code == 203
    assert proxied_response.headers["content-type"] == "text/plain"
    assert "content-length" in proxied_response.headers
    assert proxied_response.text == "proxied"
    assert fake_client.requests[0].url == f"{PUBLIC_TEST_URL}/data"


def test_proxy_head_route_returns_upstream_metadata_without_body() -> None:
    fake_client = FakeProxyClient(
        [response(200, b"body ignored", {"content-type": "text/plain", "content-length": "12"})]
    )
    rate_limiter = proxy.create_proxy_rate_limiter(max_requests=60, window_seconds=60)

    original_proxy_client = replace_app_state("proxy_client", fake_client)
    original_rate_limiter = replace_app_state("proxy_rate_limiter", rate_limiter)
    original_max_response_size = replace_app_state("proxy_max_response_size_mb", proxy.DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB)
    try:
        proxied_response = run_async(get_proxy_route_response(f"{PUBLIC_TEST_URL}/data", method="HEAD"))
    finally:
        restore_app_state("proxy_client", original_proxy_client)
        restore_app_state("proxy_rate_limiter", original_rate_limiter)
        restore_app_state("proxy_max_response_size_mb", original_max_response_size)

    assert proxied_response.status_code == 200
    assert proxied_response.headers["content-type"] == "text/plain"
    assert proxied_response.content == b""
    assert fake_client.requests[0].method == "HEAD"
    assert fake_client.requests[0].url == f"{PUBLIC_TEST_URL}/data"


def test_proxy_rejects_non_http_schemes() -> None:
    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(FakeProxyClient([]), "ftp://example.com/file"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Only http and https URLs are allowed"


def test_proxy_rejects_internal_targets() -> None:
    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(FakeProxyClient([]), "http://127.0.0.1/"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Internal targets are not allowed"


def test_proxy_rejects_redirects_to_internal_targets() -> None:
    fake_client = FakeProxyClient(
        [response(302, b"", {"location": "http://127.0.0.1/blocked"})]
    )

    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(fake_client, f"{PUBLIC_TEST_URL}/redirect"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Internal targets are not allowed"


def _stub_getaddrinfo(monkeypatch: pytest.MonkeyPatch, resolved_ip: str) -> None:
    async def fake_getaddrinfo(self, host: str, port: int | None, *, type=None):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (resolved_ip, port or 0))]

    monkeypatch.setattr(asyncio.base_events.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)


def test_proxy_pins_connection_to_resolved_ip_and_preserves_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_getaddrinfo(monkeypatch, "93.184.216.34")
    fake_client = FakeProxyClient([response(200, b"ok")])

    run_async(proxy.proxy_url(fake_client, "http://example.com/data"))

    sent_request = fake_client.requests[0]
    assert sent_request.url.host == "93.184.216.34"
    assert sent_request.headers["host"] == "example.com"
    assert sent_request.extensions["sni_hostname"] == "example.com"


def test_proxy_rejects_hostname_that_resolves_to_internal_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_getaddrinfo(monkeypatch, "127.0.0.1")

    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(FakeProxyClient([]), "http://example.com/data"))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Internal targets are not allowed"


def test_proxy_rejects_unresolvable_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_getaddrinfo(self, host: str, port: int | None, *, type=None):
        raise socket.gaierror("nope")

    monkeypatch.setattr(asyncio.base_events.BaseEventLoop, "getaddrinfo", fake_getaddrinfo)

    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(FakeProxyClient([]), "http://nonexistent.example.invalid/data"))

    assert exc_info.value.status_code == 502


def test_proxy_rejects_declared_oversized_responses() -> None:
    fake_client = FakeProxyClient([response(200, b"", {"content-length": str(PROXY_TEST_MAX_RESPONSE_SIZE_BYTES + 1)})])

    with pytest.raises(HTTPException) as exc_info:
        run_async(
            proxy.proxy_url(
                fake_client,
                f"{PUBLIC_TEST_URL}/large",
                max_response_size_mb=PROXY_TEST_MAX_RESPONSE_SIZE_MB,
            )
        )

    assert exc_info.value.status_code == 413
    assert exc_info.value.detail == "Upstream response exceeds 1 MB limit"


def test_proxy_rejects_streamed_oversized_responses() -> None:
    streamed_response = httpx.Response(200, stream=ChunkStream([b"a" * PROXY_TEST_MAX_RESPONSE_SIZE_BYTES, b"!"]))
    fake_client = FakeProxyClient([streamed_response])

    with pytest.raises(HTTPException) as exc_info:
        run_async(
            proxy.proxy_url(
                fake_client,
                f"{PUBLIC_TEST_URL}/chunked",
                max_response_size_mb=PROXY_TEST_MAX_RESPONSE_SIZE_MB,
            )
        )

    assert exc_info.value.status_code == 413
    assert exc_info.value.detail == "Upstream response exceeds 1 MB limit"


def test_proxy_head_does_not_apply_response_size_limit() -> None:
    fake_client = FakeProxyClient(
        [response(200, b"", {"content-type": "text/plain", "content-length": str(PROXY_TEST_MAX_RESPONSE_SIZE_BYTES + 1)})]
    )

    proxied_response = run_async(proxy.proxy_head_url(fake_client, f"{PUBLIC_TEST_URL}/large"))

    assert proxied_response.status_code == 200
    assert proxied_response.body == b""
    assert fake_client.requests[0].method == "HEAD"


def test_proxy_rate_limiter_rejects_after_limit() -> None:
    rate_limiter = proxy.create_proxy_rate_limiter(max_requests=1, window_seconds=60)
    fake_client = FakeProxyClient([response(200)])

    run_async(proxy.proxy_url(fake_client, f"{PUBLIC_TEST_URL}/first", rate_limiter, "client-1"))
    with pytest.raises(HTTPException) as exc_info:
        run_async(proxy.proxy_url(fake_client, f"{PUBLIC_TEST_URL}/second", rate_limiter, "client-1"))

    assert exc_info.value.status_code == 429
    assert exc_info.value.detail == "Proxy rate limit exceeded"
    retry_after_seconds = int(exc_info.value.headers["Retry-After"])
    assert 0 < retry_after_seconds <= 60
    assert len(fake_client.requests) == 1


def test_proxy_route_returns_rate_limit_response() -> None:
    fake_client = FakeProxyClient([response(200)])
    rate_limiter = proxy.create_proxy_rate_limiter(max_requests=1, window_seconds=60)

    original_proxy_client = replace_app_state("proxy_client", fake_client)
    original_rate_limiter = replace_app_state("proxy_rate_limiter", rate_limiter)
    original_max_response_size = replace_app_state("proxy_max_response_size_mb", proxy.DEFAULT_PROXY_MAX_RESPONSE_SIZE_MB)
    try:
        first_response = run_async(get_proxy_route_response(f"{PUBLIC_TEST_URL}/first"))
        second_response = run_async(get_proxy_route_response(f"{PUBLIC_TEST_URL}/second"))
    finally:
        restore_app_state("proxy_client", original_proxy_client)
        restore_app_state("proxy_rate_limiter", original_rate_limiter)
        restore_app_state("proxy_max_response_size_mb", original_max_response_size)

    assert first_response.status_code == 200
    assert second_response.status_code == 429
    assert second_response.json()["detail"] == "Proxy rate limit exceeded"
    retry_after_seconds = int(second_response.headers["retry-after"])
    assert 0 < retry_after_seconds <= 60
    assert len(fake_client.requests) == 1


def test_proxy_max_response_size_is_configurable() -> None:
    settings = Settings(proxy_max_response_size_mb=25)

    assert settings.proxy_max_response_size_mb == 25