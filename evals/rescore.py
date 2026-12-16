"""Score a saved run again under the current dataset version's checks, without calling a model.

    uv run python -m evals.rescore evals/results/2026-12-16-0543-claude-haiku-5.5

When a new dataset version changes only how facts are scored, not the cases or what the agent is given, a saved run
can be scored again: the agent's facts and the judge's verdicts stay as saved, and only the deterministic check
(evals/scoring.py) runs. The result goes to a folder beside the run, named for the version, with a summary.json whose
settings say what was rescored and how, and the run's two CSVs for the human comparison.
"""

import argparse
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agent import Fact
from evals.cases import DATASET_PATH, DATASET_VERSION, expected_of, load_dataset
from evals.report import totals
from evals.scoring import score_case

SCORE_FIELDS = ("passed", "required_found", "required", "missing", "qualifiers_to_check", "invented_qualifiers",
                "outside_pages", "must_not")


def rescored_case(saved: dict[str, Any], cases: dict[str, Any]) -> dict[str, Any]:
    """One saved case run with the deterministic fields worked out again; everything else as saved."""
    case = cases[saved["case"]]
    facts = [Fact(**{k: v for k, v in fact.items() if k in Fact.model_fields}) for fact in saved["facts"]]
    score = score_case(case.inputs, expected_of(case.expected_output), facts)
    kept = {k: v for k, v in saved.items() if k not in SCORE_FIELDS}
    return {**kept, "passed": score.passed, "required_found": sum(score.required.values()),
            "required": len(score.required), "missing": score.missing,
            "qualifiers_to_check": score.qualifiers_to_check, "outside_pages": score.outside_pages,
            "must_not": score.must_not}


def rescore(run: Path) -> Path:
    saved = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    cases: dict[str, Any] = {str(case.name): case for case in load_dataset().cases}
    if unknown := sorted({c["case"] for c in saved["cases"]} - set(cases)):
        raise SystemExit(f"The current dataset has no cases {', '.join(unknown)}; this run can't be rescored with it.")
    rescored = [rescored_case(c, cases) for c in saved["cases"]]
    settings = {**saved["settings"], "rescored": {
        "from_run": run.name, "dataset": f"{DATASET_PATH.name} ({DATASET_VERSION})",
        "dataset_sha256": hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest(),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "kept": "the agent's facts, the judge's verdicts, usage and cost, as saved"}}
    out = run.parent / f"{run.name}-rescored-{DATASET_VERSION}"
    out.mkdir(exist_ok=True)
    summary = {"settings": settings, "totals": totals(rescored, len(saved["failures"])), "cases": rescored,
               "failures": saved["failures"]}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    for name in ("human-check.csv", "judge-verdicts.csv"):
        shutil.copyfile(run / name, out / name)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score a saved run again under the current dataset version.")
    parser.add_argument("runs", nargs="+", type=Path, help="Saved run folders, such as evals/results/<run>.")
    for run in parser.parse_args(argv).runs:
        out = rescore(run)
        t = json.loads((out / "summary.json").read_text(encoding="utf-8"))["totals"]
        print(f"{run.name}: cases passed {t['cases_passed']} of {t['cases']} "
              f"({t['cases_passed_per_repeat']}); required facts {t['required_found']} of {t['required']}. "
              f"Saved to {out}")


if __name__ == "__main__":
    main()
