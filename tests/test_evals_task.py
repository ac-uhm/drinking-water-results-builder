"""The eval dataset, and the app's agent run on a case (evals/task.py). Only FunctionModels answer; the database
tests skip without a database holding the cases' documents."""

import asyncio
import json
from pathlib import Path
from typing import Any

import psycopg
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent import build_agent
from app.prepare import BATCH_MESSAGE, create_run
from evals.cases import (
    DATASET_PATH,
    DATASET_VERSION,
    CaseInput,
    EvalDataset,
    expected_of,
    load_dataset,
)
from evals.evaluators import ReasonsMatchPages
from evals.oracle import agreeable_judge, oracle_model
from evals.report import save_report
from evals.task import (
    CaseDeps,
    build_case_agent,
    case_document,
    case_model_settings,
    run_case,
)
from tests.agent_scripts import call, final, retry_messages


def test_the_dataset_has_18_real_cases_with_pages_inside_each_case() -> None:
    dataset = load_dataset()
    assert dataset.name == f"zone-i1-prose-{DATASET_VERSION}" and DATASET_VERSION in DATASET_PATH.name
    assert len(dataset.cases) == 18  # the requirement is at least 15
    assert len({case.inputs.doc_code for case in dataset.cases}) == 18  # one document per case (the dry run keys on it)
    for case in dataset.cases:
        expected = expected_of(case.expected_output)
        for fact in expected.required + expected.optional:
            assert set(fact.pages) <= set(case.inputs.pages), fact.id
        assert case.inputs.source_url.startswith("https://jbphh-safewaters.org/")
    assert sum(len(expected_of(case.expected_output).required) for case in dataset.cases) == 69


def test_the_frozen_dataset_carries_the_expected_fact_review_marks() -> None:
    cases = load_dataset().cases
    marked = [case.name for case in cases if case.metadata and case.metadata.etc_check == "marked"]
    assert marked == ["E01", "E02", "E07", "E09", "E12", "E15"]
    expected = [expected_of(case.expected_output) for case in cases]
    required = [fact.check for case in expected for fact in case.required]
    assert required.count("etc-right") == 7
    assert required.count("etc-rewrite-apc-confirmed") == 10
    assert required.count("apc-right") == 52
    for case in expected:
        for fact in case.optional:
            assert fact.check not in ("etc-rewrite", "waiting"), fact.id


def test_every_case_page_is_stored_with_text(loaded_db: psycopg.Connection) -> None:
    for case in load_dataset().cases:
        document = case_document(loaded_db, case.inputs)
        assert max(case.inputs.pages) <= document.page_count


def test_the_model_sees_the_apps_instructions_and_tools(loaded_db: psycopg.Connection) -> None:
    """The case agent is the app's agent: same instructions and tool definitions (D-090), so a result says
    something about the app."""
    seen: list[tuple[Any, ...]] = []

    def capture(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        tools = tuple((t.name, t.description, str(t.parameters_json_schema)) for t in info.function_tools)
        seen.append((info.instructions, tools))
        return ModelResponse(parts=[final(info, [])])

    run_id = create_run(loaded_db, "C22A016", "test", None)
    for agent in (build_agent(), build_case_agent()):
        deps = CaseDeps(loaded_db, run_id, "C22A016", "test", {}, case_pages=(1,))
        agent.run_sync(BATCH_MESSAGE.format(batch_code="C22A016"), model=FunctionModel(capture), deps=deps)
    assert seen[0] == seen[1]


def test_a_page_outside_the_case_is_refused_with_the_pages_it_may_read(loaded_db: psycopg.Connection) -> None:
    inputs = CaseInput(doc_code="DOC-0041", batch_code="C22A016", pages=[2], source_url="https://example.org")
    replies: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(messages) == 1:
            return ModelResponse(parts=[call("list_batch_documents"), call("read_page", doc_id="DOC-0041", page=3),
                                        call("read_page", doc_id="DOC-0077", page=1),
                                        call("read_page", doc_id="DOC-0041", page=2)])
        replies.extend(retry_messages(messages))
        return ModelResponse(parts=[final(info, [])])

    output = asyncio.run(run_case(loaded_db, inputs, "test", FunctionModel(respond)))

    assert output.status == "finished"
    assert list(output.pages_read) == ["DOC-0041:p2"]
    assert "Listed 1 documents" in output.steps  # only the case's document
    assert any("This case gives you DOC-0041 p. 2 only. Read one of those pages." in text for text in replies)
    assert any("DOC-0077 is not one of this batch's documents" in text for text in replies)
    rows = loaded_db.execute("SELECT count(*) FROM runs WHERE model = 'test'").fetchone()
    assert rows is not None and rows[0] == 0  # the run was rolled back


def test_asking_again_for_pages_outside_the_case_never_ends_the_run(loaded_db: psycopg.Connection) -> None:
    """v3: in v2 a second refusal used up read_page's one retry and stopped 16 of Claude Haiku 5.5's case runs
    (2 more ran out of requests). The refusal is now an ordinary reply, so the model can go on to the case's pages."""
    inputs = CaseInput(doc_code="DOC-0041", batch_code="C22A016", pages=[2], source_url="https://example.org")

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = sum(isinstance(m, ModelResponse) for m in messages)
        if asked < 3:  # p. 3, then p. 4: both outside the case
            return ModelResponse(parts=[call("read_page", doc_id="DOC-0041", page=3 + asked)])
        if asked == 3:
            return ModelResponse(parts=[call("read_page", doc_id="DOC-0041", page=2)])
        return ModelResponse(parts=[final(info, [])])

    output = asyncio.run(run_case(loaded_db, inputs, "test", FunctionModel(respond)))
    assert output.status == "finished", output.message
    assert list(output.pages_read) == ["DOC-0041:p2"]


def test_a_setting_the_api_ignores_is_saved_as_ignored() -> None:
    """The first runs saved the judge's temperature as 0, but the Anthropic API ignored it; v3's settings say so."""
    from evals.run import record_ignored_settings

    settings: dict[str, Any] = {"judge_settings": {"temperature": 0}}
    warning = ("Sampling parameters ['temperature'] are rejected by Anthropic API version '2026-10-21'; send "
               "`anthropic-version: 2023-06-01` via the client's `default_headers`. These settings will be ignored.")
    record_ignored_settings(settings, [warning, warning, "Some other warning"])
    assert settings["ignored_by_api"] == ["temperature"]
    assert settings["judge_settings"]["temperature"] == "0 requested, ignored by the API (its default was used)"
    unchanged: dict[str, Any] = {"judge_settings": {"temperature": 0}}
    record_ignored_settings(unchanged, ["Some other warning"])
    assert unchanged == {"judge_settings": {"temperature": 0}}


def test_a_dry_run_scores_and_saves_one_case_run_twice(loaded_db: psycopg.Connection, tmp_path: Path) -> None:
    """The whole pipe on E01 with FunctionModels: the oracle returns the expected facts, so all are found."""
    full = load_dataset()
    case = next(c for c in full.cases if c.name == "E01")
    dataset = EvalDataset(name=full.name, cases=[case], evaluators=list(full.evaluators))
    dataset.add_evaluator(ReasonsMatchPages(model=agreeable_judge()))

    async def task(inputs: CaseInput) -> Any:
        return await run_case(loaded_db, inputs, "dry-run", oracle_model(inputs, expected_of(case.expected_output)))

    report = dataset.evaluate_sync(task, progress=False, max_concurrency=1, repeat=2)
    save_report(tmp_path, report, {"model": "dry-run"})

    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["totals"]["cases_passed_per_repeat"] == {"1": 1, "2": 1}
    assert summary["totals"]["required_found"] == summary["totals"]["required"] == 10
    assert [(case["case"], case["repeat"]) for case in summary["cases"]] == [("E01", 1), ("E01", 2)]
    assert summary["cases"][0]["page_sha256"].keys() == {"DOC-0077:p1", "DOC-0077:p2", "DOC-0077:p3", "DOC-0077:p4"}
    human = (tmp_path / "human-check.csv").read_text(encoding="utf-8").splitlines()
    assert len(human) == 11 and "judge" not in human[0]  # the person marks without the judge's verdict
    assert human[1].count("#page=3") == 1 and ",E01 [1/2],1," in human[1]


def test_gpt_6_runs_with_reasoning_off_and_claude_keeps_the_apps_settings() -> None:
    """A test request on 2026-12-14: tools over Chat Completions are refused for gpt-6-luna with reasoning on."""
    assert dict(case_model_settings("gpt-6-luna")) == {"openai_reasoning_effort": "none"}
    assert dict(case_model_settings("claude-haiku-5.5")) == {"anthropic_cache": True}
