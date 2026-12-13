"""Prepare a batch: a new draft run with the rule-read rows, then the agent's facts (docs/proposal.md, "Review a batch").

Run from the command line only, as the maintainer, until sign-in exists (D-110):

    uv run python -m app.prepare C22A016 --model claude-haiku-5.5

If the model times out or the run stops, the run is marked timed_out and keeps its rule-read rows and their
page links, so the draft can be reopened; nothing from it is exported (acceptance criterion 3).
"""

import argparse
import os
import random
from dataclasses import dataclass

import logfire
import psycopg
from dotenv import load_dotenv
from opentelemetry import trace
from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models import Model

from app.agent import EVIDENCE, BatchFacts, RunDeps, build_agent, run_deps
from app.batch_rows import read_batch_rows
from app.gateway import MODELS, gateway_model, model_settings
from app.review_items import StoredResult, make_review_items
from app.rules import read_as, stored_value
from app.run_usage import save_totals, totals

BATCH_MESSAGE = "Read the reports for batch {batch_code} and return its facts."
# Set after the first real runs from C22A016's documents (D-098): a run that needs more stops as timed_out.
REQUEST_LIMIT = 40
TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class Prepared:
    run_id: int
    status: str  # draft or timed_out
    results: int
    facts: int
    items: int
    message: str


def create_run(conn: psycopg.Connection, batch_code: str, model_name: str, trace_id: str | None) -> int:
    row = conn.execute(
        "INSERT INTO runs (batch_id, model, logfire_trace_id) SELECT id, %s, %s FROM batches WHERE batch_code = %s "
        "RETURNING id", (model_name, trace_id, batch_code)).fetchone()
    if row is None:
        raise SystemExit(f"No batch {batch_code}.")
    return int(row[0])


def store_results(conn: psycopg.Connection, run_id: int, batch_code: str) -> list[StoredResult]:
    """The reader's rows as the run's results, each linked to its page (R5, R9; R6's final qualifier is the lab's
    until a validator qualifier is confirmed in review)."""
    rows = read_batch_rows(conn, batch_code)
    stored = []
    with conn.transaction():
        for batch_row in rows:
            row = batch_row.row
            qualifier = row.qualifier_printed.strip() or None
            saved = conn.execute(
                """
                INSERT INTO results (run_id, sample_id, analyte_id, page_id, analyte_printed, method_printed, value,
                                     value_printed, unit, mdl, mrl, lab_qualifier, final_qualifier)
                SELECT %s, s.id, a.id, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                FROM samples s, analytes a WHERE s.sample_code = %s AND a.standard_name = %s
                RETURNING id
                """,
                (run_id, batch_row.page_id, row.analyte_printed, row.method_printed,
                 stored_value(row.value_printed, row.qualifier_printed), row.value_printed, row.unit,
                 batch_row.mdl, batch_row.mrl, qualifier, qualifier, row.sample_code, row.analyte_printed)).fetchone()
            if saved is None:
                raise SystemExit("Some rows have no sample or analyte in the database; run python -m loader first.")
            description = (f"Check that {row.sample_code}'s {row.analyte_printed} was read as "
                           f"{read_as(row.value_printed, row.unit, row.qualifier_printed)}")
            stored.append(StoredResult(int(saved[0]), batch_row.layout, batch_row.page_id, description))
    return stored


def save_facts(conn: psycopg.Connection, run_id: int, output: BatchFacts, deps: RunDeps) -> int:
    with conn.transaction():
        for index, fact in enumerate(output.facts):
            match = EVIDENCE.fullmatch(fact.evidence_id.strip())
            read = deps.pages_read.get(f"{match.group(1)}:p{match.group(2)}") if match else None
            if read is None:  # kept only when it failed its checks twice; it can't be shown without a page
                continue
            conn.execute(
                """
                INSERT INTO facts (run_id, page_id, sample_id, kind, analyte_printed, method_printed, value_printed,
                                   qualifier_printed, reason, check_note)
                VALUES (%s, %s, (SELECT id FROM samples WHERE sample_code = %s), %s, %s, %s, %s, %s, %s, %s)
                """,
                (run_id, read[0], fact.sample_id, fact.kind, fact.analyte, fact.method, fact.value_printed,
                 fact.qualifier_printed, fact.reason, deps.check_notes.get(index)))
        saved = conn.execute("SELECT count(*) FROM facts WHERE run_id = %s", (run_id,)).fetchone()
    return int(saved[0]) if saved else 0


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


def prepare(conn: psycopg.Connection, batch_code: str, model_name: str, model: Model | None = None,
            request_limit: int = REQUEST_LIMIT, timeout: float = TIMEOUT_SECONDS,
            rng: random.Random | None = None) -> Prepared:
    """One Prepare or Re-run. model overrides the gateway model, and rng the choice of spot checks, for tests.
    A draft ends with its review items (D-118); a run that timed out has none, since it is run again, not reviewed."""
    with logfire.span("prepare {batch_code}", batch_code=batch_code, model=model_name):
        run_id = create_run(conn, batch_code, model_name, current_trace_id())
        stored = store_results(conn, run_id, batch_code)
        results = len(stored)
        deps = run_deps(conn, run_id, batch_code, model_name)
        try:
            result = build_agent().run_sync(
                BATCH_MESSAGE.format(batch_code=batch_code), model=model or gateway_model(model_name), deps=deps,
                model_settings=model_settings(model_name), usage_limits=UsageLimits(request_limit=request_limit),
                timeout=timeout)
        except AgentRunError:  # a timeout, the request limit or a gateway error; the run_error hook wrote why
            last = conn.execute("SELECT summary FROM run_steps WHERE run_id = %s ORDER BY step_number DESC LIMIT 1",
                                (run_id,)).fetchone()
            return Prepared(run_id, "timed_out", results, 0, 0, str(last[0]) if last else "The run stopped.")
        save_totals(conn, run_id, totals(model_name, list(deps.responses)))
        facts = save_facts(conn, run_id, result.output, deps)
        items = make_review_items(conn, run_id, batch_code, stored, rng)
    return Prepared(run_id, "draft", results, facts, items,
                    f"Draft ready: {results} rows read, {facts} facts, {items} review items.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare a batch: rule-read rows, then the agent's facts.")
    parser.add_argument("batch_code")
    parser.add_argument("--model", choices=MODELS, default=os.getenv("LLM_MODEL", MODELS[0]))
    arguments = parser.parse_args()
    load_dotenv()
    logfire.configure(service_name="results-builder", send_to_logfire="if-token-present")
    logfire.instrument_pydantic_ai()
    logfire.instrument_psycopg()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        outcome = prepare(conn, arguments.batch_code, arguments.model)
    print(f"Run {outcome.run_id} ({outcome.status}): {outcome.message}")


if __name__ == "__main__":
    main()
