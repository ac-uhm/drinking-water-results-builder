"""The harness around the agent: what it may read, what it records, and what it checks (D-090, D-094 to D-099).
No real model is called."""

from typing import Any

import psycopg
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent import RunDeps, build_agent, run_deps
from app.prepare import BATCH_MESSAGE, create_run, prepare
from tests.agent_scripts import TOC_J, call, final, retry_messages, scripted


def new_deps(conn: psycopg.Connection, batch: str) -> RunDeps:
    """A run of its own for a test that drives the agent directly, so its steps have a run to belong to."""
    return run_deps(conn, create_run(conn, batch, "test", None), batch, "test")


def test_the_prompt_starts_the_same_for_every_batch(loaded_db: psycopg.Connection) -> None:
    """D-090: tool definitions and instructions are identical across batches and hold no batch ID or date,
    so a later request can read them from the cache."""
    seen: list[tuple[Any, ...]] = []

    def capture(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        tools = tuple((t.name, t.description, str(t.parameters_json_schema)) for t in info.function_tools)
        seen.append((info.instructions, tools))
        return ModelResponse(parts=[final(info, [])])

    for batch in ("C22A016", "DA40925"):
        deps = new_deps(loaded_db, batch)
        build_agent().run_sync(BATCH_MESSAGE.format(batch_code=batch), model=FunctionModel(capture), deps=deps)

    assert seen[0] == seen[1]
    instructions = str(seen[0][0])
    assert "C22A016" not in instructions and "DA40925" not in instructions and "2026" not in instructions


def test_read_page_serves_only_the_batch_and_doc_0005_and_explains_a_bad_page(loaded_db: psycopg.Connection) -> None:
    """D-095 and D-099: a page outside the batch, or past the end of a document, is refused with a message the
    model can act on, and the run goes on."""
    model = scripted(
        lambda info: [call("read_page", doc_id="DOC-0013", page=1), call("read_page", doc_id="DOC-0041", page=99),
                      call("read_page", doc_id="DOC-0005", page=1)],
        lambda info: [final(info, [])],
    )
    deps = new_deps(loaded_db, "C22A016")
    result = build_agent().run_sync("Read C22A016.", model=model, deps=deps)

    retries = retry_messages(result.all_messages())
    assert any("DOC-0013 is not one of this batch's documents" in text for text in retries)
    assert any("DOC-0041 has 48 pages" in text for text in retries)
    assert list(deps.pages_read) == ["DOC-0005:p1"]  # the shared results table may be read (D-095)


def test_results_pages_and_the_other_lab_copy_are_left_to_the_app(loaded_db: psycopg.Connection) -> None:
    """Run 71 spent its 40 requests browsing DOC-0041's results pages and DOC-0042. The reader reads the results
    pages, and DOC-0042 is the other copy of the lab report (R2), so both are refused and DOC-0042 isn't listed."""
    model = scripted(
        lambda info: [call("list_batch_documents"), call("read_page", doc_id="DOC-0041", page=4),
                      call("read_page", doc_id="DOC-0042", page=2), call("read_page", doc_id="DOC-0041", page=2)],
        lambda info: [final(info, [])],
    )
    deps = new_deps(loaded_db, "C22A016")
    result = build_agent().run_sync("Read C22A016.", model=model, deps=deps)

    replies = retry_messages(result.all_messages())
    assert "DOC-0042" not in replies[0]  # the document list
    assert any("DOC-0041 p. 4 is a results table; the app reads its rows itself" in text for text in replies)
    assert any("DOC-0042 is another copy of the lab report; the app reads DOC-0041" in text for text in replies)
    assert list(deps.pages_read) == ["DOC-0041:p2"]  # the narrative is still served
    assert len(deps.results_pages) == 17  # pp. 4-18 and 38-39


def test_each_tool_call_writes_a_step_with_its_page(loaded_db: psycopg.Connection) -> None:
    model = scripted(lambda info: [call("list_batch_documents")],
                     lambda info: [call("read_page", doc_id="DOC-0077", page=2)],
                     lambda info: [final(info, TOC_J)])
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model)
    steps = loaded_db.execute(
        "SELECT s.step_number, s.tool_name, p.page_number, s.summary FROM run_steps s "
        "LEFT JOIN pages p ON p.id = s.page_id WHERE s.run_id = %s ORDER BY s.step_number", (outcome.run_id,)).fetchall()
    assert steps[0][:2] == (1, "list_batch_documents")
    assert steps[1] == (2, "read_page", 2, "Read DOC-0077 p. 2")


def test_a_fact_that_fails_its_checks_goes_back_once_then_is_kept_with_a_note(loaded_db: psycopg.Connection) -> None:
    """D-094: a fact citing a page the agent didn't read, or a value not on its page, is sent back to the model;
    if the model returns it again, it is kept with a note so it becomes a flagged review item."""
    wrong = [{**TOC_J[0], "value_printed": "9.99"}, {**TOC_J[1], "evidence_id": "DOC-0077:p4"}]
    model = scripted(lambda info: [call("read_page", doc_id="DOC-0077", page=2)],
                     lambda info: [final(info, wrong)])
    deps = new_deps(loaded_db, "C22A016")
    result = build_agent().run_sync("Read C22A016.", model=model, deps=deps)

    assert any("fact 1: the value printed in this fact is not on DOC-0077:p2" in text
               for text in retry_messages(result.all_messages()))
    assert deps.check_notes == {0: "the value printed in this fact is not on DOC-0077:p2",
                                1: "DOC-0077:p4 was not read in this run"}


def test_evidence_from_doc_0005_is_flagged_as_outside_the_batch(loaded_db: psycopg.Connection) -> None:
    fact = {"kind": "above_screening", "sample_id": "220113-I1-IT02", "analyte": "Total Organic Carbon",
            "reason": "Printed above the ISP.", "evidence_id": "DOC-0005:p1"}
    model = scripted(lambda info: [call("read_page", doc_id="DOC-0005", page=1)], lambda info: [final(info, [fact])])
    deps = new_deps(loaded_db, "C22A016")
    build_agent().run_sync("Read C22A016.", model=model, deps=deps)
    assert deps.check_notes == {0: "evidence is outside the batch (DOC-0005)"}


def test_the_request_limit_ends_the_run_like_a_timeout(loaded_db: psycopg.Connection) -> None:
    """D-098: a run that keeps asking for pages stops at its request limit, as timed_out, with its rows kept."""
    model = scripted(lambda info: [call("read_page", doc_id="DOC-0077", page=1)])
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model, request_limit=3)
    assert (outcome.status, outcome.results) == ("timed_out", 332)
    assert outcome.message == "The run reached its request limit while reading DOC-0077."
    run = loaded_db.execute("SELECT status, requests FROM runs WHERE id = %s", (outcome.run_id,)).fetchone()
    assert run == ("timed_out", 3)
