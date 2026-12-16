"""Save a run's report: the rendered table, a summary with the settings, and the two CSVs for the human comparison.

- report.txt: Pydantic Evals' table, with each evaluator's reasons.
- summary.json: the settings, then per case the deterministic score, the judge's share, the run's usage and cost,
  and every fact with its judge verdict.
- human-check.csv: one row per fact, for ETC, AKV or APC to mark against its page. It has no judge column, so the
  person marks without seeing the judge's verdict (D-160).
- judge-verdicts.csv: the judge's verdict on the same rows. `python -m evals.compare_judge` sets the two side by side.
"""

import csv
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic_evals.reporting import EvaluationReport, ReportCase

from evals.cases import CaseInput, CaseMeta, CaseResult, expected_of, output_of
from evals.scoring import page_of, score_case

Report = EvaluationReport[CaseInput, CaseResult, CaseMeta]
Case = ReportCase[CaseInput, CaseResult, CaseMeta]

HUMAN_COLUMNS = ["run", "case", "fact", "kind", "sample_id", "analyte", "value_printed", "qualifier_printed",
                 "evidence_id", "page_link", "reason", "supported", "checked_by", "note"]
JUDGE_COLUMNS = ["run", "case", "fact", "judge_supported", "judge_explanation"]


def judge_verdict(case: Case, number: int) -> tuple[str, str]:
    label = case.labels.get(f"judge fact {number:02d}")
    if label is None:
        return "", ""
    return ("yes" if label.value == "supported" else "no"), label.reason or ""


def page_link(case: Case, evidence_id: str) -> str:
    page = page_of(evidence_id, case.inputs.doc_code)
    return f"{case.inputs.source_url}#page={page}" if page else ""


def repeat_number(case: Case) -> int:
    """Which repeat a case is: Pydantic Evals names repeats "E01 [2/3]"."""
    match = re.search(r"\[(\d+)/\d+\]$", case.name)
    return int(match.group(1)) if match else 1


def case_summary(case: Case) -> dict[str, Any]:
    output = output_of(case.output)
    score = score_case(case.inputs, expected_of(case.expected_output), output.facts)
    share = case.scores.get("judge supported share")
    return {
        "case": case.source_case_name or case.name,
        "repeat": repeat_number(case),
        "passed": score.passed,
        "required_found": sum(score.required.values()),
        "required": len(score.required),
        "missing": score.missing,
        "qualifiers_to_check": score.qualifiers_to_check,
        "outside_pages": score.outside_pages,
        "must_not": score.must_not,
        "judge_supported_share": share.value if share else None,
        "status": output.status,
        "message": output.message,
        "requests": output.requests,
        "input_tokens": output.input_tokens,
        "output_tokens": output.output_tokens,
        "cache_read_tokens": output.cache_read_tokens,
        "cache_write_tokens": output.cache_write_tokens,
        "cost_usd": output.cost_usd,
        "trace_id": case.trace_id,
        "page_sha256": output.page_sha256,
        "steps": output.steps,
        "facts": [{**fact.model_dump(), "number": n, "check_note": output.check_notes.get(n - 1),
                   "judge": judge_verdict(case, n)[0], "judge_explanation": judge_verdict(case, n)[1]}
                  for n, fact in enumerate(output.facts, 1)],
    }


def totals(cases: list[dict[str, Any]], failures: int) -> dict[str, Any]:
    costs = [case["cost_usd"] for case in cases]
    repeats = sorted({case["repeat"] for case in cases})
    return {
        "cases": len(cases) + failures,
        "cases_passed": sum(case["passed"] for case in cases),
        # The same 18 cases run once per repeat; each repeat's passes show how much the model varies
        "cases_passed_per_repeat": {r: sum(c["passed"] for c in cases if c["repeat"] == r) for r in repeats},
        "cases_failed_to_run": failures,
        "required_found": sum(case["required_found"] for case in cases),
        "required": sum(case["required"] for case in cases),
        "facts": sum(len(case["facts"]) for case in cases),
        "facts_judged_supported": sum(fact["judge"] == "yes" for case in cases for fact in case["facts"]),
        # Facts that failed the app's own checks twice (D-094) and were kept with a note, as the app keeps them
        "facts_with_check_note": sum(bool(fact["check_note"]) for case in cases for fact in case["facts"]),
        "requests": sum(case["requests"] for case in cases),
        "cost_usd": None if None in costs else str(sum((Decimal(c) for c in costs), Decimal(0))),
    }


def write_csvs(out: Path, run: str, report: Report) -> None:
    with (open(out / "human-check.csv", "w", newline="", encoding="utf-8") as human_file,
          open(out / "judge-verdicts.csv", "w", newline="", encoding="utf-8") as judge_file):
        human, judge = csv.writer(human_file), csv.writer(judge_file)
        human.writerow(HUMAN_COLUMNS)
        judge.writerow(JUDGE_COLUMNS)
        for case in report.cases:
            for n, fact in enumerate(output_of(case.output).facts, 1):
                human.writerow([run, case.name, n, fact.kind, fact.sample_id or "", fact.analyte or "",
                                fact.value_printed or "", fact.qualifier_printed or "", fact.evidence_id,
                                page_link(case, fact.evidence_id), fact.reason, "", "", ""])
                judge.writerow([run, case.name, n, *judge_verdict(case, n)])


def save_report(out: Path, report: Report, settings: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.txt").write_text(report.render(include_reasons=True, width=160), encoding="utf-8")
    cases = [case_summary(case) for case in report.cases]
    failures = [{"case": f.name, "error": f.error_message} for f in report.failures]
    summary = {"settings": settings, "totals": totals(cases, len(failures)), "cases": cases, "failures": failures}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    write_csvs(out, out.name, report)
