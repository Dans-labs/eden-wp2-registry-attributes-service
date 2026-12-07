# Response formats

## Health

```json
{
  "status": "ok",
  "fuseki_available": true
}
```

`status` is `ok` or `degraded`. `fuseki_available` is a boolean.

## Repository list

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

Repositories are returned in URI order, then title order after duplicate URIs
are combined. `title` can be `null` when the named graph has no title binding.

## Repository services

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

Services are returned in URI order. The `title`, `conformsTo`, and `endpointUrl`
fields can be `null` when the selected RDF statements do not contain them.

If one service produces multiple SPARQL rows, the client combines those rows
into one service object and retains the first available value for each optional
field.

## Proxy

Proxy responses preserve the upstream status, body, content type, and headers
except transport-specific or hop-by-hop headers. A HEAD proxy response has no
body.
