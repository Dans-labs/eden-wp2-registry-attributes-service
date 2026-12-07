# REST API

The base examples below assume the service runs at `http://localhost:8000`.

## `GET /healthz`

Reports service health and whether Fuseki responds to an `ASK {}` query.

| HTTP status | Meaning |
| --- | --- |
| `200` | The endpoint completed its check |

The response status is `ok` when Fuseki is available and `degraded` otherwise.
A Fuseki failure does not produce an HTTP 5xx response from the health endpoint.

## `GET /repositories`

Returns repositories from harmonized named graphs whose names begin with the
configured graph prefix.

### Response

An object containing a `repositories` array. See
[response formats](response-formats.md#repository-list).

## `GET /repositories/{repository_id}/services`

Returns services associated with one repository URI.

`repository_id` is a catch-all path parameter. Percent-encode reserved
characters such as `/`, `:` and `?`.

### Example

```text
/repositories/https%3A%2F%2Fexample.org%2Frepositories%2Frepo-1/services
```

### Response

An object containing `repository_uri` and a `services` array. See
[response formats](response-formats.md#repository-services).

## `GET /proxy`

Retrieves an external HTTP or HTTPS resource on behalf of a client.

### Query parameters

| Parameter | Required | Description |
| --- | --- | --- |
| `url` | Yes | HTTP or HTTPS URL to retrieve |

Percent-encode reserved characters in the target URL.

```bash
curl --get http://localhost:8000/proxy \
  --data-urlencode 'url=https://example.org/data?format=json'
```

The upstream status code, body, content type, and safe response headers are
forwarded.

### Proxy responses

| HTTP status | Condition |
| --- | --- |
| `400` | Invalid URL, unsupported scheme, or forbidden internal target |
| `413` | Upstream response exceeds the configured size limit |
| `429` | Client exceeded the configured proxy rate limit |
| `502` | Upstream request failed, DNS resolution failed, redirect URL was invalid, or redirects were exhausted |

Redirects are followed subject to the same URL and network validation on every
hop.

## `HEAD /proxy`

Uses the same `url` query parameter as `GET /proxy`, but asks the upstream
server for metadata and returns no body. The proxy response-size limit is not
applied to a HEAD response.

## OpenAPI

FastAPI publishes:

- interactive Swagger UI at `/docs`;
- the OpenAPI 3 schema at `/openapi.json`.
