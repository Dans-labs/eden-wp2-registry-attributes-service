# WP2 Registry Attributes Service

The WP2 Registry Attributes Service is a FastAPI service that reads harmonized
repository and service metadata from an Apache Jena Fuseki SPARQL endpoint and
returns JSON suitable for clients in the EOSC EDEN preservation ecosystem.

It also provides a constrained HTTP proxy for browser clients that cannot read
external resources directly because of cross-origin restrictions.

!!! note "Specification status"
    The repository does not currently identify a normative core preservation
    process (CPP) requirement or link to a specification that this service
    implements. Add those references here when the project establishes them.

## Start here

- Complete the [first request tutorial](tutorials/first-request-curl.md).
- Run the stack with the
  [Docker Compose guide](how-to/docker-compose.md).
- Look up endpoints in the [REST API reference](reference/rest-api.md).
- Configure the service with
  [environment variables](reference/configuration.md).

## Runtime flow

```mermaid
flowchart LR
    Client -->|JSON HTTP API| Service[Registry Attributes Service]
    Service -->|SPARQL| Fuseki[Apache Jena Fuseki]
    Client -->|GET or HEAD /proxy| Proxy[Proxy endpoint]
    Proxy -->|SSRF-safe HTTP request| Resource[External resource]
```

## API at a glance

| Endpoint | Purpose |
| --- | --- |
| `GET /healthz` | Report API and Fuseki availability |
| `GET /repositories` | List harmonized repositories |
| `GET /repositories/{repository-id}/services` | List services associated with a repository |
| `GET /proxy?url=...` | Retrieve an external HTTP or HTTPS resource |
| `HEAD /proxy?url=...` | Retrieve external response metadata without a body |

The generated OpenAPI interface is available at `/docs` and the machine-readable
schema at `/openapi.json` when the service is running.
