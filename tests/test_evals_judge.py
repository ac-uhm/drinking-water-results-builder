"""The LLM judge and its comparison with a person's verdicts. The judge is a FunctionModel: no real model is called."""

import asyncio
import csv
import json
from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_evals import Case

from app.agent import Fact
from evals.cases import CaseExpected, CaseInput, CaseOutput, CaseResult, EvalDataset
from evals.compare_judge import agreement, describe, read_verdicts
from evals.evaluators import ReasonsMatchPages
from evals.judge import NO_PAGE, judge_fact

PAGE = "DOC-0101 p. 2\nThe MDLs for hexachlorobenzene (0.0096-0.0099 ug/L) also exceeded the screening level (0.0003 ug/L)."
FAITHFUL = Fact(kind="limit_note", analyte="hexachlorobenzene", reason="The MDLs (0.0096-0.0099 ug/L) exceeded 0.0003 ug/L.",
                evidence_id="DOC-0101:p2")
READING_IN = FAITHFUL.model_copy(update={"reason": "The validation report missed that the MDLs exceeded 0.0003 ug/L."})


def prompts(messages: list[ModelMessage]) -> str:
    return "\n".join(str(part.content) for message in messages if isinstance(message, ModelRequest)
                     for part in message.parts if isinstance(part, UserPromptPart))


def strict_judge(seen: list[str]) -> FunctionModel:
    """Calls a reason unsupported when it mentions the validation report, which the page doesn't."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = prompts(messages)
        seen.append(prompt)
        supported = "validation report" not in prompt.split("Fact:")[1]
        verdict = {"supported": supported, "explanation": "checked against the page"}
        assert info.output_tools
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, json.dumps(verdict))])

    return FunctionModel(respond)


def test_the_judge_sees_the_cited_page_and_the_fact() -> None:
    seen: list[str] = []
    verdict = asyncio.run(judge_fact(strict_judge(seen), FAITHFUL, {"DOC-0101:p2": PAGE}))
    assert verdict.supported
    assert PAGE in seen[0] and FAITHFUL.reason in seen[0]


def test_a_fact_citing_a_page_not_read_is_unsupported_without_a_model_call() -> None:
    seen: list[str] = []
    verdict = asyncio.run(judge_fact(strict_judge(seen), FAITHFUL, {}))
    assert not verdict.supported and verdict.explanation == NO_PAGE and seen == []


def test_the_evaluator_gives_one_label_per_fact_and_the_share_supported() -> None:
    inputs = CaseInput(doc_code="DOC-0101", batch_code="810-12264-1", pages=[1, 2], source_url="https://example.org")
    dataset = EvalDataset(name="judge", cases=[Case(name="E09", inputs=inputs, expected_output=CaseExpected())],
                          evaluators=[ReasonsMatchPages(model=strict_judge([]))])

    def task(case_inputs: CaseInput) -> CaseResult:
        return CaseOutput(status="finished", facts=[FAITHFUL, READING_IN], check_notes={},
                          pages_read={"DOC-0101:p2": PAGE}, page_sha256={}, steps=[], requests=0, input_tokens=0,
                          output_tokens=0, cache_read_tokens=0, cache_write_tokens=0, cost_usd=None)

    case = dataset.evaluate_sync(task, progress=False).cases[0]
    assert case.labels["judge fact 01"].value == "supported"
    assert case.labels["judge fact 02"].value == "not supported"
    assert case.scores["judge supported share"].value == 0.5


def write(path: Path, columns: list[str], rows: list[list[str]]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)
    return path


def test_judge_and_person_are_compared_on_the_facts_both_marked(tmp_path: Path) -> None:
    human = write(tmp_path / "human.csv", ["run", "case", "fact", "supported", "checked_by"],
                  [["r", "E01", "1", "yes", "ETC"], ["r", "E01", "2", "no", "ETC"], ["r", "E01", "3", "yes", "AKV"],
                   ["r", "E01", "4", "yes", "AKV"], ["r", "E01", "5", "", ""]])
    judge = write(tmp_path / "judge.csv", ["run", "case", "fact", "judge_supported"],
                  [["r", "E01", str(n), verdict] for n, verdict in enumerate(["yes", "no", "no", "yes", "yes"], 1)])
    result = agreement(read_verdicts(human, "supported"), read_verdicts(judge, "judge_supported"))
    assert (result.both_yes, result.both_no, result.judge_only, result.human_only) == (2, 1, 0, 1)
    assert result.total == 4  # the blank row is skipped
    assert result.observed == 0.75
    # chance agreement: judge yes 2/4, person yes 3/4 -> 0.5*0.75 + 0.5*0.25 = 0.5; kappa = (0.75-0.5)/0.5
    assert result.kappa == pytest.approx(0.5)
    assert "E01 fact 3" in describe(result)
