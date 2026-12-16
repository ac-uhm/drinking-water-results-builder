"""Run the eval cases on one model and save the report with its settings (docs/EVALUATIONS.md).

    uv run python -m evals.run --model claude-haiku-5.5 --database-url postgres://...@localhost:55432/rhwr_test_evals
    uv run python -m evals.run --dry-run --cases E01 --database-url ...   # FunctionModels only, no model call

The database must be local and hold the cases' documents and pages: each case runs inside a transaction that is
rolled back, so nothing is kept there. The model key comes from LLM_BASE_URL and LLM_API_KEY, and traces go to
Logfire when LOGFIRE_TOKEN is set (never in a dry run).
"""

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import logfire
import psycopg
from dotenv import load_dotenv
from pydantic_ai.models import Model

from app.agent import INSTRUCTIONS
from app.costs import PRICES_AS_OF
from app.gateway import gateway_model
from app.prepare import REQUEST_LIMIT, TIMEOUT_SECONDS
from evals.cases import (
    DATASET_PATH,
    DATASET_VERSION,
    CaseInput,
    CaseOutput,
    EvalDataset,
    expected_of,
    load_dataset,
)
from evals.evaluators import ReasonsMatchPages
from evals.oracle import agreeable_judge, oracle_model
from evals.report import save_report
from evals.task import case_model_settings, run_case

RESULTS = Path(__file__).parent / "results"
DRY_RUN = "dry-run"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the eval cases on one model and save the report.")
    parser.add_argument("--model", help="The agent's model, as the gateway names it (baseline: claude-haiku-5.5).")
    parser.add_argument("--judge", default="claude-haiku-5.5", help="The judge's model; keep it the same across runs.")
    parser.add_argument("--cases", help="Case names to run, such as E01,E02 (default: all).")
    parser.add_argument("--database-url", default=os.getenv("EVALS_DATABASE_URL"),
                        help="A local database with the cases' pages (default: EVALS_DATABASE_URL).")
    parser.add_argument("--repeat", type=int, default=3,
                        help="Runs of every case (default 3), so the results show how much the model varies.")
    parser.add_argument("--dry-run", action="store_true", help="Use FunctionModels: no model is called.")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    if not args.dry_run and not args.model:
        parser.error("--model is required unless --dry-run is given")
    if not args.database_url:
        parser.error("--database-url (or EVALS_DATABASE_URL) is required")
    if urlparse(args.database_url).hostname not in LOCAL_HOSTS:
        parser.error("use a local database: each case writes a run and rolls it back")
    return args


def selected(dataset: EvalDataset, names: str | None) -> EvalDataset:
    if not names:
        return dataset
    wanted = {name.strip() for name in names.split(",")}
    unknown = wanted - {case.name for case in dataset.cases}
    if unknown:
        raise SystemExit(f"No such cases: {', '.join(sorted(unknown))}")
    return EvalDataset(name=dataset.name, cases=[c for c in dataset.cases if c.name in wanted],
                       evaluators=list(dataset.evaluators))


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def settings(args: argparse.Namespace, model_name: str, judge_name: str, cases: list[str]) -> dict[str, Any]:
    """Everything that defines the run, saved beside its results."""
    return {
        "dataset": f"{DATASET_PATH.name} ({DATASET_VERSION})",
        "dataset_sha256": hashlib.sha256(DATASET_PATH.read_bytes()).hexdigest(),
        "cases": cases,
        "model": model_name,
        "model_settings": dict(case_model_settings(model_name)),
        "repeat": args.repeat,
        "judge": judge_name,
        "judge_settings": {"temperature": 0},
        "request_limit": REQUEST_LIMIT,
        "timeout_seconds": TIMEOUT_SECONDS,
        "instructions_sha256": hashlib.sha256(INSTRUCTIONS.encode()).hexdigest(),
        "tools": ["list_batch_documents", "read_page"],
        "prices_as_of": PRICES_AS_OF.isoformat(),
        "pydantic_ai": importlib.metadata.version("pydantic-ai-slim"),
        "pydantic_evals": importlib.metadata.version("pydantic-evals"),
        "commit": git_commit(),
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "dry_run": bool(args.dry_run),
    }


IGNORED = re.compile(r"Sampling parameters \[(.*?)\] are rejected")


def record_ignored_settings(run_settings: dict[str, Any], messages: list[str]) -> None:
    """Saved settings say what the API applied: a sampling setting the API refused (the Anthropic API ignores the
    judge's temperature, warning once per request) is marked as ignored, so no report claims a setting that
    wasn't used."""
    ignored = sorted({name.strip(" '\"") for m in messages if (found := IGNORED.search(m))
                      for name in found.group(1).split(",")})
    if ignored:
        run_settings["ignored_by_api"] = ignored
        for name in ignored:
            if name in run_settings["judge_settings"]:
                run_settings["judge_settings"][name] = (f"{run_settings['judge_settings'][name]} requested, "
                                                        "ignored by the API (its default was used)")


async def evaluate(args: argparse.Namespace) -> Path:
    dataset = selected(load_dataset(), args.cases)
    expected = {case.inputs.doc_code: expected_of(case.expected_output) for case in dataset.cases}
    model_name = DRY_RUN if args.dry_run else args.model
    judge_name = DRY_RUN if args.dry_run else args.judge
    judge: Model | str = agreeable_judge() if args.dry_run else gateway_model(judge_name)
    dataset.add_evaluator(ReasonsMatchPages(model=judge))
    run_settings = settings(args, model_name, judge_name, [case.name or "" for case in dataset.cases])

    with psycopg.connect(args.database_url, autocommit=True) as conn:
        async def read_case(inputs: CaseInput) -> CaseOutput:
            model = oracle_model(inputs, expected[inputs.doc_code]) if args.dry_run else gateway_model(model_name)
            return await run_case(conn, inputs, model_name, model)

        # One case at a time: the cases share one connection, and the app's hooks write on it.
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            report = await dataset.evaluate(read_case, name=f"{model_name} on {dataset.name}", task_name="read_case",
                                            max_concurrency=1, metadata=run_settings, repeat=args.repeat)
    record_ignored_settings(run_settings, [str(w.message) for w in caught])
    stamp = datetime.now(UTC).strftime("%Y-%m-%d-%H%M")
    out = args.out / f"{stamp}-{model_name.replace('/', '-')}"
    save_report(out, report, run_settings)
    return out


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    load_dotenv()  # LLM_BASE_URL, LLM_API_KEY and LOGFIRE_TOKEN; never overrides what is already set
    logfire.configure(service_name="results-builder-evals", environment="evals",
                      send_to_logfire=False if args.dry_run else "if-token-present", console=False)
    logfire.instrument_pydantic_ai()
    out = asyncio.run(evaluate(args))
    totals = json.loads((out / "summary.json").read_text(encoding="utf-8"))["totals"]
    print(f"Cases passed in each repeat: {totals['cases_passed_per_repeat']}. Over all repeats, cases passed: "
          f"{totals['cases_passed']} of {totals['cases']}. Required facts found: "
          f"{totals['required_found']} of {totals['required']}. Facts the judge found supported: "
          f"{totals['facts_judged_supported']} of {totals['facts']}. Cost: {totals['cost_usd'] or 'no price'} USD.")
    print(f"Saved to {out} (the full table is in report.txt)")


if __name__ == "__main__":
    main()
