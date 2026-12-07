# WP2 Registry Attributes Service

FastAPI service for exposing harmonized repository and service metadata from an
Apache Jena Fuseki SPARQL registry. It also includes a guarded HTTP proxy for
browser clients.

## Documentation

See the [documentation site](https://dans-labs.github.io/eden-wp2-registry-attributes-service/).

To preview it locally:

```bash
python3 -m venv .venv-docs
source .venv-docs/bin/activate
pip install -r docs/requirements.txt
mkdocs serve
```

## Quick start

```bash
cp dot_env_example .env
docker compose up --build -d
curl --fail http://localhost:8000/healthz
```

The generated API documentation is available at
`http://localhost:8000/docs`.

See the documentation for the full
[REST API](docs/reference/rest-api.md) and
[configuration reference](docs/reference/configuration.md).

## Development

```bash
uv sync
uv run uvicorn registry_attributes_service.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --app-dir src
```

Run the tests with:

```bash
uv run pytest
```
