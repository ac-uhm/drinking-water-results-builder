# Instructions for coding agents

A results builder that turns Zone I1 flushing reports from the emergency response phase, flushing stages 2 and 4, into a reviewed dataset for Red Hill Registry researchers. Researchers explore every batch and search the reports' text, a domain reviewer checks what the app reads against each source page, and the approved results can be exported for analysis with every value linked to its source page.

The full proposal is in `docs/proposal.md`.

## Layout

The app has three numbered steps, Explore, Review and Dataset, plus Report
Search (reached from Explore) and the rulebook page.

**`app/`, the web app** (Jinja2 templates in `app/templates/`, CSS and
JavaScript in `app/static/`):

- Core: `main.py` (FastAPI routes and the page; no business rules here),
  `rules.py` (business rules in plain Python; no FastAPI, no LLM client),
  `database.py` (the connection pool).
- Prepare and the agent: `prepare.py` (prepare a batch from the command line),
  `agent.py` (the Pydantic AI agent and its output model), `gateway.py` (the
  course model gateway), `batch_rows.py` and `report_tables.py` (the rule-read
  rows), `review_items.py` (review items and practice copies), `run_usage.py`
  and `costs.py` (a run's usage and estimated cost).
- `app/readers/`: rule-based readers, one per printed layout (`philis.py`,
  `navy_results_table.py`, `levels.py`).
- Explore and Report Search: `explore.py`, `document_view.py`, `peek.py` (the
  source pop-up), `report_search.py`, `report_passages.py`,
  `report_embeddings.py`, `aliases.py`.
- Review and sign-in: `review_page.py`, `review_view.py`, `rulebook.py`,
  `accounts.py`, `sessions.py`, `passwords.py`.
- Dataset and export: `dataset.py`, `dataset_page.py`, `export.py`.

**Elsewhere:**

- `db/`: SQL queries (`queries.py`, `dataset_queries.py`), migrations in
  `db/migrations/`, and `seed.py`.
- `loader/`: loads the archived reports into the database (`python -m loader`).
  Run by the maintainer, never by the app.
- `scripts/`: one-off maintainer scripts (report passages, aliases, locations,
  the Zone I1 outline, the app role's password, the local review seed,
  screenshots).
- `data/`: the locations snapshot and the Zone I1 outline.
- `evals/`: the evaluation of the agent's reading of report prose, with cases
  in `evals/datasets/` and saved runs in `evals/results/`. The app never
  imports it.
- `tests/`: pytest, including `test_acceptance.py` for the proposal's three
  acceptance criteria.
- `docs/`: `proposal.md`, `EVALUATIONS.md`, `deployment.md`, `diagrams/`, and
  `rulebook.md` (each rule's current wording, status and decision IDs;
  `app/rules.py` implements them, and the rulebook page reads the file), plus
  the submission files: `presentation/presentation.pdf`, `reflection.pdf`,
  `demo.mp4` and `postgres-role.png`.

## Commands

```bash
uv run fastapi dev app/main.py   # run the app
uv run ruff check                # lint, including the complexity limit
uv run mypy                      # check types
uv run pytest                    # run the tests
```

Maintainer and evaluation commands. `app.prepare` and `evals.run --model` call
the model and cost money: ask before running them.

```bash
uv run python -m app.prepare C22A016 --model claude-haiku-5.5   # prepare a batch
uv run python -m evals.run --dry-run                 # the eval plumbing, no model call
uv run python -m evals.run --model claude-haiku-5.5  # run the eval cases on one model
uv run python -m evals.rescore evals/results/<run>   # score a saved run again, no model call
uv run python -m evals.judge_sample draw <run> <run> # draw facts for a person to check the judge
uv run python -m evals.judge_sample compare <marked workbook>  # compare the person with the judge
uv run python -m evals.compare_judge <human-check.csv> <judge-verdicts.csv>
```

## Rules

- Tests never call a real model. Use `TestModel`, or `FunctionModel` when a
  test needs a reply it controls (such as a timeout), with
  `override_allow_model_requests(False)`.
- Read `LLM_API_KEY` and `LLM_BASE_URL` from the environment. Never
  write a key into a file other than `.env`.
- Every value shown to the user links to the source page it came from.
- Run `uv run ruff check`, `uv run mypy`, and `uv run pytest` after every
  change, and include their output in your report. Do not report a change as
  done while any of them fails.
- Never weaken a check: do not raise `max-complexity`, add a
  `# noqa` or `# type: ignore` comment, or skip a test.
- Write every commit message and pull request title as a Conventional
  Commit: `type(optional scope): description`, using `feat`, `fix`, `test`,
  `docs`, `ci`, `build`, `refactor`, or `chore`.

## Changes

- Never commit to `main`. Make each change on its own branch and open a pull
  request with `gh pr create`. The description has a `## Summary` section
  (what changed and why, citing docs/proposal.md) and a `## Test plan`
  checklist (checked items were run; unchecked items are left for the reviewer).
- After pushing, run `gh pr checks --watch` and report the result.
- Never merge a pull request. The person merges after reviewing it.

## Deployment

- Project: `pelagic-quanta-517115-n8`
- Region: `us-central1`
- Service: `drinking-water-results-builder`

Read the [deployment guide](docs/deployment.md) when investigating the service.
Ask before changing cloud resources. Never print or save secret values.
