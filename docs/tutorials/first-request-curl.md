# First request with curl

This tutorial takes you from a running service to a successful registry request.

## Before you begin

You need:

- the service running on `http://localhost:8000`;
- a Fuseki endpoint containing harmonized repository metadata;
- `curl` installed.

If the service is not running yet, complete
[Run with Docker Compose](../how-to/docker-compose.md).

## 1. Check service health

Run:

```bash
curl --fail http://localhost:8000/healthz
```

A healthy connection to Fuseki returns:

```json
{
  "status": "ok",
  "fuseki_available": true
}
```

The service can remain available when Fuseki is unavailable. In that case the
response uses status `degraded`, has `fuseki_available` set to `false`, and still
returns HTTP 200.

## 2. List repositories

Request the registry inventory:

```bash
curl --fail http://localhost:8000/repositories
```

The response has a `repositories` array. Each item contains a `uri` and an
optional `title`:

```json
{
  "repositories": [
    {
      "uri": "https://example.org/repositories/repo-1",
      "title": "Repository 1"
    }
  ]
}
```

## 3. Select a repository

Copy one `uri` from the previous response. Percent-encode it before placing it
in the path. For example:

```bash
curl --fail \
  http://localhost:8000/repositories/https%3A%2F%2Fexample.org%2Frepositories%2Frepo-1/services
```

The response contains the repository URI and its services:

```json
{
  "repository_uri": "https://example.org/repositories/repo-1",
  "services": [
    {
      "uri": "https://example.org/services/api",
      "title": "Example API",
      "conformsTo": "https://example.org/spec/openapi-3.1",
      "endpointUrl": "https://api.example.org"
    }
  ]
}
```

## Next steps

Use the [REST API reference](../reference/rest-api.md) to inspect every
endpoint, supported method, and response shape.
