# WP2 Registry Attributes Service

This project provides a FastAPI service that queries an Apache Fuseki SPARQL endpoint and returns JSON.

## Endpoints

- `GET /healthz`
- `GET /proxy?url={url}`
- `HEAD /proxy?url={url}`
- `GET /repositories`
- `GET /repositories/{repository-uri}/services`

The `proxy` endpoint has nothing to do with communicating with the registry for information. However, it is very useful for retrieving information from sites that have CORS restricted and disallow the client code in the browser to retrieve it.   

The `url` query parameter must be URL encoded when it contains reserved query-string characters.
Proxied responses are limited to 10 MB by default.
The `HEAD` proxy request returns upstream response metadata without reading or limiting a response body.

The `repository-uri` path segment must be URL encoded if it contains characters such as `/` or `:`.

## Configuration

Configuration is provided through environment variables with the `REGISTRY_` prefix.

- `REGISTRY_FUSEKI_SPARQL_ENDPOINT`: full HTTP URL of the Fuseki query endpoint.
- `REGISTRY_FUSEKI_USERNAME`: optional username for Fuseki HTTP Basic authentication.
- `REGISTRY_FUSEKI_PASSWORD`: optional password for Fuseki HTTP Basic authentication.
- `REGISTRY_SPARQL_TIMEOUT_SECONDS`: request timeout for SPARQL queries.
- `REGISTRY_PROXY_MAX_RESPONSE_SIZE_MB`: maximum proxied response size in MB (default: `10`).
- `REGISTRY_PROXY_RATE_LIMIT_REQUESTS`: maximum proxy requests per client in each rate-limit window (default: `60`).
- `REGISTRY_PROXY_RATE_LIMIT_WINDOW_SECONDS`: proxy rate-limit window in seconds (default: `60`).
- `REGISTRY_CORS_ALLOWED_ORIGINS`: optional JSON array of browser origins allowed to call the API (default: `["*"]`).
- `REGISTRY_REPOSITORY_GRAPH_PREFIX`: named graph prefix for repository discovery (default: `eden://harvester/harmonized/`).
- `REGISTRY_REPOSITORY_CATALOG_TYPE_LITERAL`: literal value used in `dcterms:type` for repositories (default: `dcat:Catalog`).
- `REGISTRY_REPOSITORY_TYPE_IRI`: optional RDF type used to limit repository results.
- `REGISTRY_SERVICE_TYPE_IRI`: optional RDF type used to limit service results.
- `REGISTRY_REPOSITORY_TITLE_PREDICATES`: optional JSON array of IRIs used to locate repository titles.
- `REGISTRY_SERVICE_RELATION_PREDICATES`: optional JSON array of IRIs used to connect repositories to services.
- `REGISTRY_SERVICE_ENDPOINT_URL_PREDICATES`: optional JSON array of IRIs used to locate service endpoint URLs.

If the RDF model in Fuseki uses different predicates, set the predicate lists to match your ontology.

## Local development with uv

Install `uv`, then run:

```bash
uv sync
uv run uvicorn registry_attributes_service.main:app --host 0.0.0.0 --port 8000 --app-dir src
```
__NOTE__ For development you can make it automatically reload on changes (watching) with:  `--reload`. 

## Docker

Build and run the container:

```bash
docker build -t eden-wp2-registry-attributes-service .
docker run --rm -p 8000:8000 \
  --add-host=host.docker.internal:host-gateway \
  -e REGISTRY_FUSEKI_SPARQL_ENDPOINT=http://host.docker.internal:3030/service_registry_store/sparql \
  eden-wp2-registry-attributes-service
```

The Docker Compose setup uses `REGISTRY_FUSEKI_SPARQL_ENDPOINT` from your environment when set, and inherits `REGISTRY_FUSEKI_USERNAME` and `REGISTRY_FUSEKI_PASSWORD` when they are available:

```bash
REGISTRY_FUSEKI_USERNAME=fuseki-user \
REGISTRY_FUSEKI_PASSWORD=fuseki-password \
docker compose up -d
```

## Example responses

`GET /repositories`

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

`GET /repositories/https%3A%2F%2Fexample.org%2Frepositories%2Frepo-1/services`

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

## Development setup with Fuseki

Having a 'local' Fuseki running with some triples in it can be useful when developing. The simplest way to do that is to clone the `wp2-repo-harvester` and have that setup. It will provide for a way to install and run a local Fuseki and fill it via the harvesting service. 

Once setup and filled you can run it like this:

```bash
cd ~/tools/apache-jena-fuseki-5.6.0
./fuseki-server --update --tdb2 --loc=./data /service_registry_store
```
