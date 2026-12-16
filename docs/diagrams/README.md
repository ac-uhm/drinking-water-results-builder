# Diagrams

Excalidraw diagrams of the app as built, drawn as still PNGs for [`docs/proposal.md`](../proposal.md).
First drawn 2026-12-08 for the plan; redrawn 2026-12-16 to match the shipped app. Update them when the app changes.

| Diagram | What it answers |
| --- | --- |
| `big-picture-explore` | Explore, the landing page: the batch catalog, one batch's page, a document at a page (areas 1–3) |
| `big-picture-search` | Report Search, from Explore: words and meaning, filters, passages linked to their pages (areas 4–5) |
| `big-picture-review` | Review, after signing in: the batch, the recorded run replayed, items beside their pages, answers, approval (areas 6–9) |
| `big-picture-dataset` | Dataset: search, filters, the reviewed table, a value's page in a pop-up, export (areas 10–13) |
| `review-flow` | The steps and decisions from Prepare to reviewed rows, including the failure paths |
| `components` | Which part owns the work, and what each arrow carries |
| `batch-sequence` | Preparing C22A016 on the command line and reviewing it in the browser, including a model timeout |
| `feature-tree` | What version one has, and what is later work |

The README's architecture diagram is Mermaid, so GitHub draws it from the text.

**Rebuild:** the helper scripts are in `docs/_internal/diagram-tools/`:
- `proposal_gen_specs.py` writes one single-step spec per diagram to `proposal-specs/`
- `build_pngs.py` draws each spec as a PNG with the archive pipeline's Excalidraw builder

Run them from PowerShell using the archive pipeline's existing virtual environment. The renderer uses
Playwright Chromium and loads Excalidraw from `esm.sh`.

```powershell
$project = 'F:\ac-uhm\red-hill-drinking-water-results-builder'
$helpers = Join-Path $project 'docs\_internal\diagram-tools'
python -I "$helpers\proposal_gen_specs.py" "$helpers\proposal-specs"
Set-Location 'F:\projects\red_hill_registry_projects\jbphh-dw-archive-pipeline'
& .\.venv\Scripts\python.exe -B "$helpers\build_pngs.py" "$project\docs\diagrams\pngs" (Get-ChildItem "$helpers\proposal-specs\*.toml")
```

Colors carry the same meaning in every diagram, and each diagram has its own legend. Dashed grey boxes
are later work.
