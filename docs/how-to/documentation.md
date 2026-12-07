# Build and publish the documentation

The documentation is a strict MkDocs build deployed from GitHub Actions to
GitHub Pages.

## Build locally

Create a dedicated environment and install the pinned tools:

```bash
python3 -m venv .venv-docs
source .venv-docs/bin/activate
pip install -r docs/requirements.txt
```

Preview the site:

```bash
mkdocs serve
```

Open `http://127.0.0.1:8000`. If the service is already using that port:

```bash
mkdocs serve -a 127.0.0.1:8002
```

Run the same strict check used by CI:

```bash
NO_MKDOCS_2_WARNING=1 mkdocs build --strict
```

## Add or move a page

Creating, moving, or renaming a page always requires two coordinated changes:

1. Update the Markdown file in `docs/`.
2. Update the `nav` section in `mkdocs.yml`.

Use relative `.md` links between pages so the strict build can detect broken
links and heading anchors.

## Validate a pull request

The `docs` workflow runs for pull requests that change:

- documentation pages or assets under `docs/`;
- `mkdocs.yml`;
- the documentation workflow itself;
- or service files whose API and configuration behavior is documented.

## Publish

The workflow publishes pushes to `main` and manual runs from the Actions tab.
A repository administrator must set **Settings > Pages > Build and deployment
> Source** to **GitHub Actions**.

After the first run:

1. Verify that both the build and deploy jobs succeeded.
2. Open the URL from the deployment job.
3. Verify navigation, search, code-copy buttons, and the Mermaid diagram.
4. Confirm that the URL appears in the repository About box and README.

## Build the standalone docs image

The docs image uses a strict MkDocs build followed by an unprivileged Nginx
runtime:

```bash
docker build -f docs/Dockerfile -t registry-attributes-service-docs .
docker run --rm -p 8001:8080 registry-attributes-service-docs
```
