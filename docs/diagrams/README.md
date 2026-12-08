# Planning diagrams

Excalidraw diagrams of the app's plan, drawn as still PNGs for [`docs/proposal.md`](../proposal.md).
Redrawn 2026-12-08 for the reviewed design; update them when a decision changes.

| Diagram | What it answers |
| --- | --- |
| `big-picture-dataset` | Dataset, the landing page: analyte search, filters, the approved table, one value with its sources, export (areas 1–4) |
| `big-picture-review` | Review, for reviewers: the batch, how the agent read it, review items, approval (areas 5–8) |
| `big-picture-explore` | Explore: report passage search, batch timelines and copies, sample locations (areas 9–11) |
| `review-flow` | The steps and decisions from a batch to approved rows, including failure paths |
| `components` | Which part owns the work, and what each arrow carries |
| `batch-sequence` | What happens during a re-run of C22A016, including a model timeout |
| `feature-tree` | What belongs in version one, and what is later work |

`main-blocks.png` and `building-order.png` are older stills from 2026-12-03. They were not redrawn and the
proposal doesn't use them.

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
are open questions (?) or later work.
