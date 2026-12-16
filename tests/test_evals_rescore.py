"""Scoring a saved run again under the current dataset version (evals/rescore.py). No model, no database."""

import json
from pathlib import Path
from typing import Any

from evals.cases import DATASET_VERSION, expected_of, load_dataset
from evals.rescore import rescore


def fact(**fields: Any) -> dict[str, Any]:
    return {"kind": "qualifier", "reason": "", "evidence_id": "DOC-0077:p2", "sample_id": None, "analyte": None,
            "value_printed": None, "qualifier_printed": None, "number": 1, "judge": "yes", "check_note": None,
            **fields}


def test_a_saved_run_is_scored_again_and_keeps_what_the_model_and_judge_did(tmp_path: Path) -> None:
    """E01 with its five expected facts, plus "TOC results were flagged J" with no sample: v3 and v4 don't check
    that, and the run's own facts, judge verdicts and cost stay as saved."""
    e01 = next(c for c in load_dataset().cases if c.name == "E01")
    expected = expected_of(e01.expected_output)
    facts = [fact(kind=e.kind, sample_id=e.sample, analyte=(e.analyte or [None])[0], value_printed=e.value,
                  qualifier_printed=e.qualifier, reason=f"{e.what} {' '.join(e.keywords)}",
                  evidence_id=f"DOC-0077:p{e.pages[0]}", number=n)
             for n, e in enumerate(expected.required, 1)]
    facts.append(fact(analyte="TOC", qualifier_printed="J", reason="TOC results were flagged J.", number=6))
    run = tmp_path / "2026-12-16-0000-test"
    run.mkdir()
    saved = {"settings": {"dataset": "zone_i1_prose_v3.yaml (v3)"}, "failures": [],
             "cases": [{"case": "E01", "repeat": 1, "passed": False, "required_found": 0, "required": 5,
                        "missing": [], "invented_qualifiers": [6], "outside_pages": [], "must_not": [],
                        "facts": facts, "requests": 3, "cost_usd": "0.01", "trace_id": "abc"}]}
    (run / "summary.json").write_text(json.dumps(saved), encoding="utf-8")
    for name in ("human-check.csv", "judge-verdicts.csv"):
        (run / name).write_text("run,case\n", encoding="utf-8")

    out = rescore(run)

    assert out.name == f"2026-12-16-0000-test-rescored-{DATASET_VERSION}"
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    case = summary["cases"][0]
    assert case["passed"] is True and case["required_found"] == 5 and case["qualifiers_to_check"] == []
    assert "invented_qualifiers" not in case and case["trace_id"] == "abc" and case["cost_usd"] == "0.01"
    assert summary["totals"]["cases_passed"] == 1 and summary["totals"]["facts_judged_supported"] == 6
    assert summary["settings"]["rescored"]["from_run"] == run.name
    assert summary["settings"]["dataset"] == "zone_i1_prose_v3.yaml (v3)"  # what the run itself used
    assert (out / "human-check.csv").exists() and (out / "judge-verdicts.csv").exists()
