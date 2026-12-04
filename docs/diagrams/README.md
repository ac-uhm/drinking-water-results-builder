# Planning diagrams

Stepped (Back / Next) diagrams of the app's plan, in the shape of the ICS 603 notebook
"5.0 Ideas to Requirements": the big-picture sketch, main blocks, feature tree, flow, components,
sequence and building order.
Drafted 2026-12-03, before any code; update them when a decision changes.

| Diagram | What it answers |
| --- | --- |
| `big-picture-review` | The automatically prepared queue, optional Re-run, and batch review (areas 1–7) |
| `big-picture-dataset` | Search, source checks, and the approved CSV export (areas 8–12) |
| `main-blocks` | The main blocks, in the order the work happens, and where their data comes from |
| `feature-tree` | What belongs in version one, and what is later work |
| `review-flow` | The steps and decisions from a batch to approved rows, including failure paths |
| `components` | Which part owns the work, and what each arrow carries |
| [`batch-sequence`](embeds/batch-sequence.embed.html) | What happens during the optional C22A016 re-run, including a validation timeout |
| [`building-order`](embeds/building-order.embed.html) | What to build and check each day through the Dec 18 submission |

**Folders:**
- `specs/`: the source of each diagram
- `embeds/`: the Back / Next players
- `pngs/`: still images
- `svgs/`: editable in VS Code's Excalidraw extension

**Rebuild:** the drawing uses the archive pipeline's builder. The helper scripts are in
`docs/_internal/diagram-tools/`:
- `gen_specs.py` writes the specs
- `build_to.py` draws them

Run both from PowerShell using the archive pipeline's existing virtual environment. The renderer
uses Playwright Chromium and loads Excalidraw from `esm.sh`.

```powershell
$project = 'F:\ac-uhm\red-hill-drinking-water-results-builder'
$helpers = Join-Path $project 'docs\_internal\diagram-tools'
$diagrams = Join-Path $project 'docs\diagrams'
Set-Location 'F:\projects\red_hill_registry_projects\jbphh-dw-archive-pipeline'

& .\.venv\Scripts\python.exe -I "$helpers\gen_specs.py" "$diagrams\specs"
$specs = @(
    "$diagrams\specs\big-picture-review.toml"
    "$diagrams\specs\big-picture-dataset.toml"
    "$diagrams\specs\main-blocks.toml"
    "$diagrams\specs\feature-tree.toml"
    "$diagrams\specs\review-flow.toml"
    "$diagrams\specs\components.toml"
    "$diagrams\specs\batch-sequence.toml"
    "$diagrams\specs\building-order.toml"
)
& .\.venv\Scripts\python.exe -B "$helpers\build_to.py" $diagrams @specs
```

Colors carry the same meaning as in the archive's diagrams (see that repo's `docs/diagrams/README.md`).
Each diagram has its own legend. Dashed grey boxes are open questions (?) or later work.
