# Cloud Run deployment

Cloud Run hosts the app at <https://drinking-water-results-builder.cloud.run/>, a
custom URL. The service's own URL,
<https://drinking-water-results-builder-155392235576.us-central1.run.app/>,
serves the same app.
Every push to `main` starts a build in Cloud Build from the repository's
`Dockerfile`. When the build succeeds, Cloud Run serves the new image as a new
revision at the same URL. Code changes reach `main` through a feature branch and
a pull request.

## Settings

- Project: `pelagic-quanta-517115-n8`
- Cloud Run region: `us-central1`
- Cloud Run service: `drinking-water-results-builder`
- Cloud Build location: `global` (trigger on branch `^main$`, build type Dockerfile)
- Service account: `155392235576-compute@developer.gserviceaccount.com`, with
  Secret Manager Secret Accessor on each secret below
- Instances: min 0, max 1; CPU only during requests; port 8080
- Environment variables:
  - `LLM_BASE_URL`: the course model gateway
  - `LOGFIRE_ENVIRONMENT=production`: labels traces from the live app
- Secret Manager references, pinned to version `1`:

  | Variable | Secret | Holds |
  | --- | --- | --- |
  | `DATABASE_URL` | `results-builder-db-connection` | the connection string of `results_app`, the limited database role, never the owner's |
  | `LLM_API_KEY` | `results-builder-llm-api-key` | the app's own gateway key, with a spending cap |
  | `LOGFIRE_TOKEN` | `drinking-water-results-builder-logfire-token` | a Logfire write token used only by Cloud Run |
  | `SESSION_SECRET` | `results-builder-session-secret` | the key that signs the sign-in cookie (`app/sessions.py`); without it nobody can sign in |

  Because the references are pinned, a new secret version (for example after
  `scripts/set_app_role_password.py` changes the database password) is used
  only after the service is updated to that version.

## Read-only commands

Each command names the project explicitly.

| What to check | Command |
| --- | --- |
| Service URL, image, traffic, variables, and secret references | `gcloud run services describe drinking-water-results-builder --project pelagic-quanta-517115-n8 --region us-central1` |
| Revision history | `gcloud run revisions list --service drinking-water-results-builder --project pelagic-quanta-517115-n8 --region us-central1` |
| Recent errors | `gcloud run services logs read drinking-water-results-builder --project pelagic-quanta-517115-n8 --region us-central1 --limit 50 --log-filter='severity>=ERROR'` |
| Recent builds | `gcloud builds list --project pelagic-quanta-517115-n8 --limit 5` |

To see recent logs of any severity, remove `--log-filter` and add
`--freshness=10m`. Request traces, database queries and agent runs are in
Logfire, under the environment `production`.

## Known failure: a revision that never starts

If a new secret is referenced before the service account can read it, the
revision fails with "Permission denied on secret" and the previous revision
keeps serving. This happened to revision `00008-mq8` on 2026-12-09, while the
`DATABASE_URL` and `LOGFIRE_TOKEN` secrets were being added. Granting Secret
Accessor on each secret and redeploying fixed it.

## Command approvals and credentials

- Ask before running any command that deploys, updates, deletes, or changes
  access. Deployments follow the build workflow above.
- Never print or save passwords, keys, connection strings, or other
  credentials from logs or settings. Refer to secrets by name. Avoid commands
  that expose values, such as `gcloud secrets versions access` and
  `gcloud auth print-access-token`.
- Report account or project errors and stop. Leave `gcloud auth` and
  `gcloud config set` to the operator.
