# Architecture and design

## Purpose

The service separates client-facing JSON APIs from SPARQL details. Browser and
other HTTP clients do not need to implement Fuseki-specific queries or expose
Fuseki directly.

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI service
    participant Fuseki

    Client->>API: GET /repositories
    API->>Fuseki: POST SPARQL SELECT
    Fuseki-->>API: SPARQL JSON results
    API->>API: Deduplicate and map bindings
    API-->>Client: RepositoryListResponse JSON
```

## Component boundaries

- **FastAPI routes** provide HTTP responses and OpenAPI models.
- **Fuseki client** constructs and executes SPARQL against the configured
  query endpoint.
- **Pydantic models** define the public JSON response shapes.
- **Settings** map environment variables into typed runtime configuration.
- **Proxy helpers** retrieve external resources with SSRF, redirect, size, and
  rate safeguards.

## Graph selection

Repository queries inspect named graphs beginning with
`REGISTRY_REPOSITORY_GRAPH_PREFIX`. This keeps harmonized graphs separate from
unrelated data that may exist in the same Fuseki dataset.

## Query adaptation

Predicate lists and optional RDF type IRIs allow deployments to adapt the
service to small differences in harvested metadata. The public response models
stay stable while the query vocabulary can be configured.

## Availability semantics

Startup does not fail when Fuseki is unavailable. `/healthz` reports the
dependency as `degraded`, allowing an orchestrator or monitoring system to
distinguish application availability from backend availability.

## Data exposure boundary

The registry endpoints currently have no application-level authentication.
They return the repository and service information stored in the configured
harmonized graphs. Deployments must therefore decide whether that inventory is
intentionally public. If it is not, place access control in front of or inside
the service before exposing it.
