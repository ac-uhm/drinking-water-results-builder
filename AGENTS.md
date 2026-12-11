# Instructions for coding agents

A results builder that helps Red Hill Water Registry research assistants turn Zone I1 flushing reports into a reviewed dataset that researchers can check against the original reports and export for analysis.

The full proposal is in `docs/proposal.md`.

## Layout

- `app/main.py`: FastAPI routes and the page. No business rules here.
- `app/agent.py`: the Pydantic AI agent and its output model.
- `app/rules.py`: business rules in plain Python. No FastAPI, no LLM client.
- `docs/rulebook.md`: each rule's current wording, status and decision IDs.
  `app/rules.py` implements them.

## Commands

```bash
uv run fastapi dev app/main.py   # run the app
uv run ruff check                # lint, including the complexity limit
uv run mypy                      # check types
uv run pytest                    # run the tests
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
