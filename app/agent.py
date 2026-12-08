"""The agent's output model, from the proposal's LLM role.

The Pydantic AI agent that fills it comes later; nothing here calls a model.
"""

from typing import Literal

from pydantic import BaseModel

FactKind = Literal[
    "sample_type",
    "qualifier",
    "method_used",
    "limit_note",
    "above_screening",
    "coverage",
    "recommendation",
]


class Fact(BaseModel):
    """One statement the agent read on a report page, with the page it came from."""

    kind: FactKind
    sample_id: str | None = None
    analyte: str | None = None
    method: str | None = None
    value_printed: str | None = None
    qualifier_printed: str | None = None
    reason: str
    evidence_id: str  # document and page, for example "DOC-0077:p2"


class BatchFacts(BaseModel):
    """Everything the agent proposes for one batch. Each fact becomes a review item."""

    batch_id: str
    facts: list[Fact]
