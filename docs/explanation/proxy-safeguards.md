# Proxy safeguards

The proxy exists to help browser clients retrieve public resources that cannot
be fetched directly because of CORS restrictions. It is not a general-purpose
network proxy.

## Request restrictions

The service allows only `http` and `https` targets. Before connecting, it
resolves the hostname and rejects loopback, private, link-local, multicast,
reserved, and unspecified addresses. The same validation applies to every
redirect target.

## DNS-rebinding protection

After a hostname passes validation, the service connects to the validated IP
address directly. It preserves the original `Host` header and TLS SNI hostname,
so virtual hosting and certificate verification still use the requested
hostname. This prevents a second DNS lookup inside the HTTP client from
silently switching the destination to a different address.

## Redirect and size limits

- A maximum of 10 redirects is followed.
- GET response bodies are limited to 10 MB by default.
- Both the upstream `Content-Length` and the streamed byte count are checked.
- HEAD requests inspect response metadata without reading a body.

## Per-client rate limiting

Proxy requests are counted per client address in an in-memory sliding window.
The default is 60 requests per 60 seconds. `429 Too Many Requests` responses
include a `Retry-After` header.

This rate limiter is process-local. Multiple workers and replicas each maintain
independent counters, and a trusted reverse proxy must pass an accurate client
address before relying on address-based limits.

## Operational implications

The safeguards reduce common server-side request forgery paths, but the proxy
still makes outbound requests. Deployments should use network policy or firewall
rules as an additional boundary and should keep the configured response and
rate limits enabled.
