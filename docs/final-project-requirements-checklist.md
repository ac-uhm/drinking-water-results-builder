# Final project requirements checklist

**Red Hill Drinking Water Results Builder** · ICS 603, Fall 2026 · December 18, 2026 (HST)

The Module 12 handout, *Final Project and Presentation* (`12.0-Final-Project-Requirements.pdf`), assigns **100 project points** across the proposal (10), application (50), presentation (30), and reflection (10). The project is worth **40% of the course grade**. Points shown for a group apply to the whole group.

**Try the workflow.** Open batch C22A016, then choose **Try reviewing as a practice reviewer** on the sign-in page and save a decision beside its source page. In the Dataset, find sample `220113-I1-IT02`, open the source for its **2.28 mg/L** total organic carbon result, and export the approved dataset. The recorded agent run is available in Review. [Live batch](https://drinking-water-results-builder.cloud.run/batches/C22A016) · [Practice sign-in](https://drinking-water-results-builder.cloud.run/sign-in) · [Dataset](https://drinking-water-results-builder.cloud.run/dataset)

## Proposal (10 points · p. 1)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Propose the application, intended user, and task the final project demonstrates. | Already graded per the handout | The proposal describes the Registry's workflow, report sources, example batch, and three acceptance criteria. [Project proposal](proposal.md) |

## Application (50 points · pp. 1–2)

### Core workflow (15 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Build a browser interface suited to the proposed user and task, backed by Python and FastAPI. A classmate can open the public app, complete the workflow, and return to the saved result. | Implemented | Explore → practice Review → Dataset and export. C22A016 is prepared and approved, with 332 reviewed rows. A classmate can save a practice decision through the browser. [Live app](https://drinking-water-results-builder.cloud.run/) · [FastAPI routes](../app/main.py) · [Practice and approval tests](../tests/test_review_pages.py#L104) |
| Look up relevant records from a database, spreadsheet, API, or document collection. | Implemented | Explore uses the batch catalog and its linked reports and pages. The agent retrieves stored page text from the batch's reports. [Batch lookup](../app/explore.py) · [Agent lookup tools](../app/agent.py#L129) |
| Use an LLM for a meaningful step in the workflow. Implement the agent with Pydantic AI, return structured fields as needed, and validate structured data with Pydantic models. | Implemented | The maintainer's Prepare command calls the agent to extract facts from report prose. Its tools are `list_batch_documents` and `read_page`. Its typed output is `BatchFacts`, made up of `Fact` records with evidence IDs. [Pydantic models and agent](../app/agent.py#L44) · [Prepare command](../app/prepare.py#L108) |
| Show the source behind every factual claim so a user can verify or correct it. | Implemented | Review shows each item beside its boxed evidence and lets a reviewer confirm or correct the reading. Dataset values open their source pages, and exported rows retain source links. [Review page](../app/templates/review.html) · [Dataset source-link tests](../tests/test_dataset_page.py#L87) · [Export](../app/export.py) |
| Save at least two linked record types in PostgreSQL on Neon, so a user can reopen work after an app restart. | Implemented | A batch links to its runs, a run to its results and review items, and each review item to its decisions. The acceptance test uses a fresh app client to check that an approved run and its decisions can still be exported. [Database schema](../db/migrations/20261209094135_create_tables.sql#L126) · [Restart and export test](../tests/test_acceptance.py#L70) |

### Semantic feature (10 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Store embeddings with pgvector in the same Neon database and use them in a feature a user can try. Semantic search is the option implemented. | Implemented | In Report Search, search for `holding time` and select **Similar meaning**. Results link to the original pages. Embeddings are stored on report passages alongside the rest of the app's records, and search ranks them by vector distance. [Report Search](https://drinking-water-results-builder.cloud.run/search) · [pgvector schema](../db/migrations/20261209094135_create_tables.sql#L1) · [Search query](../app/report_search.py#L191) · [Search test](../tests/test_report_search.py#L95) |

### Evaluation (10 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Run a versioned Pydantic Evals set of at least 15 cases, each with an input and an expected result. Proposal examples can count if they still fit. | Complete | v6 has 18 cases and 69 required facts. Each case identifies the report pages and expected facts. [Versioned cases](../evals/datasets/zone_i1_prose_v6.yaml) · [Pydantic Evals runner](../evals/run.py#L151) |
| Include a deterministic check and an LLM-judge rubric. Compare the judge's decisions with human judgments. | Complete | The deterministic check scores facts against the answer key. The judge checks whether each fact's reason is supported by its cited page. The human and judge agreed on 41 of 44 blind judgments. [Deterministic check](../evals/scoring.py) · [Judge rubric](../evals/judge.py) · [Human comparison](../evals/results/2026-12-16-judge-check/comparison.txt) |
| Run a baseline, change one factor, and rerun the same cases. | Complete | The changed factor was the agent model. Claude Haiku 5.5 and GPT-6 Luna each ran the same 18 cases three times. Applying the v6 scoring to both saved runs yielded 22/54 and 25/54 passing case runs, respectively. [Baseline run](../evals/results/2026-12-16-0543-claude-haiku-5.5/report.txt) · [Comparison run](../evals/results/2026-12-16-0602-gpt-6-luna/report.txt) · [v6 results](EVALUATIONS.md#results) |
| In `docs/EVALUATIONS.md`, report baseline settings, the changed factor, both results, what was learned, and images that illustrate the findings. If using synthetic inputs, explain how their realism was checked. | Complete | The write-up records both runs and includes a comparison chart. Both models had zero unsupported qualifiers after page checks, and the best repeat passed 9 of 18 cases against the project's target of 16. All 18 cases use real public reports, so the synthetic-input condition is inapplicable. [Evaluation write-up](EVALUATIONS.md) · [Comparison chart](presentation/img/evaluations/eval-comparison.png) |
| Use Logfire to trace agent calls and inspect the results. | Complete | Prepare and the eval runner instrument Pydantic AI. Saved runs record trace IDs. The evaluation documents how Logfire exposed the harness retry problem in the first runs. [Prepare instrumentation](../app/prepare.py#L134) · [Eval instrumentation](../evals/run.py#L164) · [Findings from the traces](EVALUATIONS.md#how-the-dataset-changed) |

### Tests and continuous integration (5 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Link all three acceptance criteria from `docs/proposal.md` to the tests that check the expected outcomes. | Implemented | Each criterion names its matching test and links to the shared test file. Jump to the [proposal criteria](proposal.md?plain=1#L150), the [draft facts and source links test](../tests/test_acceptance.py#L17), the [restart and export test](../tests/test_acceptance.py#L70), or the [timeout test](../tests/test_acceptance.py#L48). |
| Test the documented failure and its effect on the user and saved records. | Implemented | When the model times out, the test checks the failure message and status, confirms that the draft rows retain their source links, and verifies that the export still uses the earlier approved version. [Timeout acceptance test](../tests/test_acceptance.py#L48) |
| Run Ruff, mypy, and pytest in GitHub Actions. All three must pass in the latest run on `main`. | Passed with skips | At `1ff0e47`, Ruff passed, mypy passed across 53 source files, and pytest reported 148 passed and 173 skipped. All three acceptance tests were skipped because CI has no database with the required report pages. They passed locally against the project database on December 18 (`uv run pytest tests/test_acceptance.py -q`: 3 passed). A passing run against a seeded test database would verify those outcomes. [Latest main run checked December 18](https://github.com/ac-uhm/drinking-water-results-builder/actions/runs/50278913195) · [Workflow](../.github/workflows/tests.yml) · [Database fixture](../tests/conftest.py#L43) |

### Deployment and spending controls (5 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Package the app with a Dockerfile and deploy it at a public Google Cloud Run URL. | Verified | The public landing page, C22A016 page, Report Search, sign-in, and Dataset returned HTTP 200 on December 18. Export returned a ZIP. [Live app](https://drinking-water-results-builder.cloud.run/) · [Dockerfile](../Dockerfile) · [Deployment guide](deployment.md) |
| Check the public app from another machine. | Complete · iPad test | The project author reports completing all demo steps on an iPad using the public app. [Public app](https://drinking-water-results-builder.cloud.run/) |
| Configure merges to `main` to redeploy the app. | Documented | The Cloud Build trigger on `^main$` builds the Dockerfile and deploys a Cloud Run revision. [Deployment guide](deployment.md#settings) |
| Create a dedicated PostgreSQL login role and grant it only the operations it needs on the tables it uses. Connect as that role from Cloud Run and load its credentials and other secrets from Google Secret Manager. | Implemented and documented | The grants and permission tests cover `results_app`. Deployment settings identify the limited-role database connection and the gateway key, Logfire token, and session secret by Secret Manager reference. [Role grants](../db/migrations/20261209110805_grant_app_role.sql) · [Role tests](../tests/test_app_role.py) · [Secret references](deployment.md#settings) |
| Commit `docs/postgres-role.png` to the project repository as proof that the limited PostgreSQL role has the correct permissions. | File ready · in PR #50 | The screenshot shows all 24 tables, including the specific columns `results_app` can update on `runs`. [Permissions screenshot](postgres-role.png) · [Role grants](../db/migrations/20261209110805_grant_app_role.sql) |
| Set a spending limit on the model key and a maximum number of Cloud Run instances. | Documented | The deployment guide records a spending cap on the app's gateway key and a Cloud Run maximum of one instance. [Deployment settings](deployment.md#settings) |

### Repository (5 points)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Manage dependencies with uv and commit `uv.lock`. | Complete | The lockfile is tracked. CI installs dependencies with `uv sync --locked --dev`. [Project configuration](../pyproject.toml) · [Committed lockfile](../uv.lock) · [CI workflow](../.github/workflows/tests.yml) |
| Build through GitHub pull requests. | PR history with exceptions | Merged PRs cover the application, evaluations, and documentation. GitHub returned no associated PR for the README commit `140a47b` or the walkthrough tooling commit `1ff0e47`. [Merged PRs](https://github.com/ac-uhm/drinking-water-results-builder/pulls?q=is%3Apr+is%3Amerged) · [README commit](https://github.com/ac-uhm/drinking-water-results-builder/commit/140a47b) · [Walkthrough tooling commit](https://github.com/ac-uhm/drinking-water-results-builder/commit/1ff0e47) |
| Update `AGENTS.md` and `docs/proposal.md` to describe the app as built. | Complete | The project instructions describe the shipped app and how to work on it. The proposal records the implemented scope and workflow. [AGENTS.md](../AGENTS.md) · [Updated proposal](proposal.md) · [PR #47](https://github.com/ac-uhm/drinking-water-results-builder/pull/47) |
| Link the live app and recorded demo in the README. | Links ready · in PR #50 | The README links the live site and the presentation walkthrough. [README](../README.md) · [Demo](demo.mp4) |
| Include a README diagram connecting the browser, FastAPI on Cloud Run, the agent, data stores, and external services. | Complete | The components diagram shows these connections, including Neon, the course gateway, Logfire, and Secret Manager. [README diagram](../README.md#how-it-fits-together) · [Full-size diagram](diagrams/img/components.png) |
| Use a public repository or give both instructors and both TAs collaborator access to a private repository. | Verified | GitHub reports the repository is public. [Public repository](https://github.com/ac-uhm/drinking-water-results-builder) |

## Presentation (30 points · p. 3)

The project author reports presenting on December 17.

| Requirement | Points / time | Status | Evidence |
| --- | --- | --- | --- |
| Sign up for one presentation slot. Add the public Cloud Run URL beside your name by **December 14** for a **December 15** talk, or by **December 16** for a **December 17** talk. | Required | December 17 talk reported · sign-up timing unconfirmed | The deck is dated December 17 and includes the live URL. [Presentation PDF](presentation/presentation.pdf) · [Course sign-up sheet](https://docs.google.com/spreadsheets/d/1PuRTl42o-mRbawzLFa_Or2CT1hJGzUnAUgi4KFpZ9-g/edit?usp=sharing) |
| Before the presentation date, record a three-minute demo of the workflow you plan to show. The recording can earn full demo credit if the live demo fails. | Required | Presentation cut selected | The selected narrated demo runs **1:50**. The handout calls for a three-minute recording. [Presentation demo](demo.mp4) · [README](../README.md) |
| Fit the talk and demo into eight minutes, then allow two minutes for Q&A. Going over eight minutes incurs a deduction. | 8 min + 2 min Q&A | Presented · timing unconfirmed | The talk plan uses the handout's time allocations. Actual talk length and Q&A remain to be confirmed. |
| Introduce the user and task. Use the README diagram to trace one browser action through the deployed app. Explain what the agent does, which tools it calls, what data it reads or writes, and what the user sees. | 10 pts · 2½ min | Slides available | Slides 2–4 cover the Registry workflow, the Dataset action through FastAPI and Neon, and the agent's tools, inputs and output. [Presentation PDF](presentation/presentation.pdf#page=2) · [README diagram](../README.md#how-it-fits-together) · [Agent tools](../app/agent.py#L161) |
| Open the public Cloud Run URL, take one realistic input through the workflow, show the result, and explain how it helps the user complete the task they do today. | 15 pts · 3 min | Demo materials available | Slide 5 and the recording use C22A016 from Explore through source-linked Review and the approved Dataset export. [Presentation PDF](presentation/presentation.pdf#page=5) · [Live batch](https://drinking-water-results-builder.cloud.run/batches/C22A016) |
| Describe one challenge and how the coding agent helped or got in the way. Show one saved Pydantic Evals result and explain what it tells you. | 5 pts · 1½ min | Slides and saved results available | Slides 6–7 cover the initial harness failure and the model comparison. The talk notes identify where the coding agent helped diagnose the harness. [Presentation PDF](presentation/presentation.pdf#page=6) · [Saved results](EVALUATIONS.md#results) |
| Close by naming one improvement you would make next. | 30 sec | Slide available | Slide 8 proposes clearer agent instructions, including one fact per sample, followed by a rerun of the same eval. [Presentation PDF](presentation/presentation.pdf#page=8) · [Proposed next change](proposal.md?plain=1#L174) |

## Individual reflection (10 points · p. 3)

| Requirement | Points | Status | Evidence |
| --- | ---: | --- | --- |
| Write about one specific moment from building the app, aiming for about one page. Cover what you were trying to do, what you observed, what you tried, and what happened next. If a coding agent was involved, explain what each of you did. A fix, workaround, or unresolved problem is acceptable. | 5 | In progress | The author reports the reflection is still in progress. It will be committed as `docs/reflection.pdf`. |
| Explain what you learned and how you would use it on another app built with a coding agent. Name what you feel ready to handle yourself and where you would still want help. | 5 | Pending | This portion needs the individual reflection. |

## Submission (p. 3)

| Requirement | Status | Evidence |
| --- | --- | --- |
| Submit all materials by **Friday, December 18, 2026, at 11:59 p.m. HST** for either presentation group. The handout rules out late submissions. | Confirmation needed | Course submission receipt or timestamp. |
| Before the deadline, confirm with the TAs that they can open the submitted files, use the deployed app, and play the video. | TAs away · access confirmation unverified | The project author reports that the instructor said the TAs were already on vacation. |
| Commit the finished code, tests, and evaluation materials to the project repository. Include the evaluation write-up at `docs/EVALUATIONS.md`. | Present on `main` | [Code](../app/) · [Tests](../tests/) · [Eval datasets and results](../evals/) · [Evaluation write-up](EVALUATIONS.md) |
| Include the individual reflection at `docs/reflection.pdf`. | Pending | The required PDF is absent. |
| Include the presentation slides as a PDF, such as `docs/presentation.pdf`. | File ready · in PR #50 | The eight-slide PDF is at `docs/presentation/presentation.pdf`. [Presentation PDF](presentation/presentation.pdf) |
| Link the deployed app and the three-minute video demo from the README. | Links ready · in PR #50 | The README links the live app and the selected **1:50** presentation walkthrough. [Demo](demo.mp4) · [README](../README.md) |
