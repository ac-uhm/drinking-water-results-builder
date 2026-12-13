"""Scripted stand-ins for the model, for the agent tests. Each is a FunctionModel; none calls a real model."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

Turn = Callable[[AgentInfo], list[ToolCallPart]]


def call(tool: str, **args: Any) -> ToolCallPart:
    return ToolCallPart(tool, json.dumps(args))


def final(info: AgentInfo, facts: list[dict[str, Any]], batch: str = "C22A016") -> ToolCallPart:
    assert info.output_tools
    return ToolCallPart(info.output_tools[0].name, json.dumps({"batch_id": batch, "facts": facts}))


def scripted(*turns: Turn) -> FunctionModel:
    """A model that plays one turn per request, in order, then repeats its last turn."""
    played = {"n": 0}

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        turn = turns[min(played["n"], len(turns) - 1)]
        played["n"] += 1
        return ModelResponse(parts=list(turn(info)))

    return FunctionModel(respond)


def slow_after(first: Turn, seconds: float) -> FunctionModel:
    """A model that plays one turn, then takes longer to answer than the run allows."""
    played = {"n": 0}

    async def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        played["n"] += 1
        if played["n"] > 1:
            await asyncio.sleep(seconds)
        return ModelResponse(parts=list(first(info)))

    return FunctionModel(respond)


def retry_messages(messages: list[ModelMessage]) -> list[str]:
    """What the harness sent back to the model after its tool calls: retry prompts and tool replies."""
    return [str(part.content) for message in messages if isinstance(message, ModelRequest)
            for part in message.parts if isinstance(part, RetryPromptPart | ToolReturnPart)]


TRIP_BLANKS = [
    {"kind": "sample_type", "sample_id": sample, "reason": "Identified as a trip blank sample.",
     "evidence_id": "DOC-0077:p3"}
    for sample in ("220113-I1-HT01", "220113-I1-IT05", "220113-I1-JT02")
]
TOC_J = [
    {"kind": "qualifier", "sample_id": sample, "analyte": "Total Organic Carbon", "value_printed": value,
     "qualifier_printed": "J", "reason": "The validator qualified the TOC result J, reason L.",
     "evidence_id": "DOC-0077:p2"}
    for sample, value in (("220113-I1-IT01", "1.88"), ("220113-I1-IT02", "2.28"))
]
METHOD_USED = [
    {"kind": "method_used", "analyte": "Total Organic Carbon", "method": "HACH 10267",
     "reason": "The TOC was run by HACH 10267, with a floor of 1.5 mg/L.", "evidence_id": "DOC-0041:p2"},
]
