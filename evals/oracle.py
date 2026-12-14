"""Stand-in models for a dry run and for the tests: FunctionModels, so no real model is called.

The oracle agent reads every page of its case, then returns the case's required facts, so a dry run should
score every required fact found. The agreeable judge calls every fact supported. Both check the plumbing, not
the cases.
"""

import json

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from evals.cases import CaseExpected, CaseInput, ExpectedFact


def first(alternatives: str) -> str:
    return alternatives.split("|")[0]


def oracle_fact(doc_code: str, expected: ExpectedFact) -> dict[str, str | None]:
    words = " ".join(first(keyword) for keyword in expected.keywords)
    return {
        "kind": expected.kind or "coverage",
        "sample_id": expected.sample,
        "analyte": expected.analyte[0] if expected.analyte else None,
        "value_printed": expected.value,
        "qualifier_printed": first(expected.qualifier) if expected.qualifier else None,
        "reason": f"{expected.what} {words}".strip(),
        "evidence_id": f"{doc_code}:p{expected.pages[0]}",
    }


def has_read(messages: list[ModelMessage]) -> bool:
    return any(isinstance(part, ToolReturnPart) for message in messages if isinstance(message, ModelRequest)
               for part in message.parts)


def oracle_model(inputs: CaseInput, expected: CaseExpected) -> FunctionModel:
    """Reads the case's pages in one turn, then returns the required facts (and again, if the app's checks
    send them back)."""
    facts = [oracle_fact(inputs.doc_code, fact) for fact in expected.required]

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not has_read(messages):
            return ModelResponse(parts=[ToolCallPart("read_page", json.dumps({"doc_id": inputs.doc_code, "page": page}))
                                        for page in inputs.pages])
        assert info.output_tools
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name,
                                                 json.dumps({"batch_id": inputs.batch_code, "facts": facts}))])

    return FunctionModel(respond)


def agreeable_judge(supported: bool = True) -> FunctionModel:
    """A judge that gives every fact the same verdict."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        assert info.output_tools
        verdict = {"supported": supported, "explanation": "Dry run: no model was asked."}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, json.dumps(verdict))])

    return FunctionModel(respond)
