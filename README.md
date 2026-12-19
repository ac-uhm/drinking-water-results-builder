# Red Hill Drinking Water Results Builder

Turns Zone I1 flushing reports from the emergency response phase, flushing stages 2 and 4, into a reviewed dataset for Red Hill Registry researchers. Researchers explore every batch and search the reports' text, a domain reviewer checks what the app reads against each source page, and the approved results can be exported for analysis with every value linked to its source page.

**Live app:** <https://drinking-water-results-builder.cloud.run/>

**Recorded demo:** [Download the walkthrough (MP4)](docs/demo.mp4)

https://github.com/user-attachments/assets/b51f0cf1-b58c-4d55-a694-afdd848b9172

## What the app does

Version one covers one batch end to end: C22A016, a Navy batch from EPA's PHILIS mobile lab, whose 332 rows the domain reviewer approved in the live app. The other Zone I1 batches are listed as not prepared.

- **Explore** (the landing page): every Zone I1 batch, Navy and DOH, with its lab, documents and review status. It opens filtered to **Approved** batches; **All** shows every batch. A batch's page shows its samples and homes, the samples that aren't homes, and its documents; any document opens at a page with the rows read from it. An approved batch leads to its rows in the Dataset.
- **Report Search** (from Explore): searches the prose of the validation reports, review reports, checklists and lab narratives by matching words and by similar meaning, with filters for document type, stage, agency and batch. It returns passages linked to their pages, never a generated answer.
- **Review** (sign in): a reviewer answers each item the app raises about a batch beside its source page, with the relevant fields boxed: the agent's facts that change rows, missing information, and five spot checks of values read by code. *Matches the report*, *Fix the value* or *Can't tell*; once every item is answered, the reviewer approves the batch. Review opens on a replay of how the model read the batch, with its estimated AI cost.
- **Practice reviewer**: anyone can try Review in one click, without a password, on their own practice copy. Practice answers never reach the Dataset or the export.
- **Dataset and export**: search analytes (by name or reviewed alias) or samples, filter by category, location and batch, and open any value's source page in a pop-up with the value boxed. **Export** downloads a ZIP of `results.csv`, `level_comparisons.csv`, `data_dictionary.csv` and `manifest.csv`, with reviewed rows only.
- **Rulebook**: the rules the app applies, read from [`docs/rulebook.md`](docs/rulebook.md).

## How it fits together

![Components of the app: people and the browser, FastAPI on Cloud Run, the course model gateway, Logfire, Secret Manager, the maintainer's Prepare command, Neon Postgres with pgvector, the one-time load scripts and the public report PDFs, GitHub Actions and Cloud Build.](docs/diagrams/img/components.png)

*Which part owns the work. Each arrow is labelled with what it carries.*

The model never touches the database: the agent's tools return stored page text, and nothing it proposes reaches the Dataset until a reviewer approves the batch. The [diagrams](docs/diagrams/README.md) also show each screen, the review flow, and preparing and reviewing C22A016 step by step.

## Documents

- [Proposal](docs/proposal.md): users, workflow, data sources, and acceptance criteria
- [Evaluations](docs/EVALUATIONS.md): 18 cases on two models, an LLM judge, and the judge checked against a person
- [Rulebook](docs/rulebook.md): the rules the app applies, with their status and decisions
- [Diagrams](docs/diagrams/README.md): the screens, the review flow, the components, and a prepare-and-review sequence
- [Deployment](docs/deployment.md): Cloud Run settings, secrets by name, and read-only checks
- [Presentation](docs/presentation/presentation.pdf): the slides
- [Reflection](docs/reflection.pdf): one moment from the build and what it taught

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

Copy `.env.example` to `.env` and fill in the values first. `.env` is never committed or copied into the image. Write the values in `.env` without quotes: `docker run --env-file` keeps quotes as part of the value, so a quoted `DATABASE_URL` fails to connect.
