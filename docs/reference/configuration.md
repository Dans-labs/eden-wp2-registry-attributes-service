# Configuration

Configuration is supplied with environment variables. All service-specific
variables use the `REGISTRY_` prefix. The service also reads a local `.env` file
when present.

## Backend connectivity

| Variable | Default | Type | Description |
| --- | --- | --- | --- |
| `REGISTRY_FUSEKI_SPARQL_ENDPOINT` | `http://localhost:3030/service_registry_store/sparql` | string | Full URL of the Fuseki SPARQL query endpoint |
| `REGISTRY_FUSEKI_USERNAME` | unset | string | Optional Fuseki HTTP Basic username |
| `REGISTRY_FUSEKI_PASSWORD` | unset | secret string | Optional Fuseki HTTP Basic password |
| `REGISTRY_SPARQL_TIMEOUT_SECONDS` | `10.0` | number | Timeout in seconds for Fuseki and proxy HTTP requests |

Use HTTPS for authenticated Fuseki endpoints outside a trusted local or
container network.

## API behavior

| Variable | Default | Type | Description |
| --- | --- | --- | --- |
| `REGISTRY_APP_NAME` | `WP2 Registry Attributes Service` | string | Name shown in the generated OpenAPI metadata |
| `REGISTRY_CORS_ALLOWED_ORIGINS` | `["*"]` | JSON list | Browser origins allowed by CORS middleware |

## Proxy controls

| Variable | Default | Type | Description |
| --- | --- | --- | --- |
| `REGISTRY_PROXY_MAX_RESPONSE_SIZE_MB` | `10` | integer, minimum 1 | Maximum GET response size accepted from an upstream resource |
| `REGISTRY_PROXY_RATE_LIMIT_REQUESTS` | `60` | integer | Maximum proxy requests allowed per client in one window |
| `REGISTRY_PROXY_RATE_LIMIT_WINDOW_SECONDS` | `60.0` | number | Rate-limit window length |

Setting either rate-limit number to `0` or a negative value disables proxy
rate limiting.

## RDF model

| Variable | Default | Type | Description |
| --- | --- | --- | --- |
| `REGISTRY_REPOSITORY_GRAPH_PREFIX` | `eden://harvester/harmonized/` | string | Prefix used to select harmonized named graphs |
| `REGISTRY_REPOSITORY_CATALOG_TYPE_LITERAL` | `dcat:Catalog` | SPARQL term/literal | RDF type used to select repositories |
| `REGISTRY_REPOSITORY_TYPE_IRI` | unset | IRI | Declared optional repository type setting; not applied by the current query |
| `REGISTRY_SERVICE_TYPE_IRI` | unset | IRI | Optional RDF type used to limit service results |
| `REGISTRY_REPOSITORY_TITLE_PREDICATES` | list of label/name predicates | JSON list of IRIs | Declared title predicates; the current query uses `dcterms:title` directly |
| `REGISTRY_SERVICE_RELATION_PREDICATES` | list of has-part/hosting predicates | JSON list of IRIs | Predicates available to connect repositories and services |
| `REGISTRY_SERVICE_ENDPOINT_URL_PREDICATES` | `["http://www.w3.org/ns/dcat#endpointURL"]` | JSON list of IRIs | Predicates available to locate service endpoints |

List-valued settings must be JSON arrays. For example:

```dotenv
REGISTRY_CORS_ALLOWED_ORIGINS=["https://portal.example.org"]
REGISTRY_SERVICE_TYPE_IRI=https://www.w3.org/ns/dcat#DataService
REGISTRY_SERVICE_ENDPOINT_URL_PREDICATES=["http://www.w3.org/ns/dcat#endpointURL"]
```

## Docker Compose

The current Compose file passes through:

- `REGISTRY_FUSEKI_SPARQL_ENDPOINT`;
- `REGISTRY_FUSEKI_USERNAME`;
- `REGISTRY_FUSEKI_PASSWORD`.

To use other settings with Compose, add them to the service's `environment`
section or provide an equivalent Compose override.

## Security notes

- Do not commit real usernames, passwords, or production endpoint details.
- Treat registry and endpoint data as public only if that is intentional.
- Restrict CORS when the API is intended for a known browser origin.
- Keep the proxy controls enabled when exposing the service to untrusted users.
