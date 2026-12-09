# Red Hill Drinking Water Results Builder

Turns Zone I1 flushing reports into a reviewed dataset for Red Hill Water Registry researchers. Every value links to the public report page it came from, so researchers can check it against the original and export the reviewed rows for analysis.

**Live app:** <https://drinking-water-results-builder-155392235576.us-central1.run.app/> (API docs at [`/docs`](https://drinking-water-results-builder-155392235576.us-central1.run.app/docs))

The app is an early skeleton: the page shows its main areas, and the endpoint returns a placeholder.

## Documents

- [Proposal](docs/proposal.md): users, workflow, data sources, and acceptance criteria
- [Rulebook](docs/rulebook.md): the rules the app applies, with their status and decisions
- [Diagrams](docs/diagrams/README.md): screen sketches, the review flow, and the components
- [Deployment](docs/deployment.md): Cloud Run settings, secrets by name, and read-only checks

## Run it locally

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync
uv run fastapi dev app/main.py   # http://127.0.0.1:8000
```

Checks, as run in GitHub Actions:

```bash
uv run ruff check
uv run mypy
uv run pytest
```

With Docker:

```bash
docker build -t results-builder .
docker run --env-file .env -p 8080:8080 results-builder   # http://localhost:8080
```

Copy `.env.example` to `.env` and fill in the values first. `.env` is never committed or copied into the image.
