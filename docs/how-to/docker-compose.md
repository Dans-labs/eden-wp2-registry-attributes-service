# Run with Docker Compose

Use Docker Compose to build and start the Registry Attributes Service with its
environment configuration.

## 1. Create the local environment file

From the repository root, copy the example:

```bash
cp dot_env_example .env
```

Update `.env` if your Fuseki endpoint or credentials differ. The `.env` file is
ignored by Git and must not contain values you intend to publish.

## 2. Start the service

Run:

```bash
docker compose up --build -d
```

The API listens on `http://localhost:8000`.

## 3. Verify the deployment

```bash
curl --fail http://localhost:8000/healthz
```

## 4. View logs

```bash
docker compose logs -f registry-attributes-service
```

## 5. Stop the service

```bash
docker compose down
```

## Connect to Fuseki on the host

The default example endpoint uses `host.docker.internal`. Compose maps that name
to the host gateway:

```dotenv
REGISTRY_FUSEKI_SPARQL_ENDPOINT=http://host.docker.internal:3030/service_registry_store/sparql
```

If Fuseki is another container, use the name of its Compose service and make
sure both containers share a network.

## Serve the documentation locally

The optional `docs` profile builds the MkDocs site into an unprivileged Nginx
container:

```bash
docker compose --profile docs up --build -d docs
```

Open `http://localhost:8001`. The docs service is not started by a plain
`docker compose up`.

See [Configuration](../reference/configuration.md) for all supported
environment variables.
