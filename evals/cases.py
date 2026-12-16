"""The eval cases: what each case gives the agent, the facts it should return, and who has checked them.

The Pydantic Evals datasets live in `datasets/zone_i1_prose_<version>.yaml`. A change to an expected fact makes a
new version: copy the file to the next version, change it there, and set DATASET_VERSION, so every saved report
names the version it was scored against.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_evals import Dataset

from app.agent import Fact, FactKind

DATASET_VERSION = "v6"
DATASET_PATH = Path(__file__).parent / "datasets" / f"zone_i1_prose_{DATASET_VERSION}.yaml"

# Who has checked an expected fact against its page:
# - etc-right: ETC marked it right in round 1.
# - etc-rewrite: ETC marked the draft wrong or unsure in round 1; this is the rewrite from the page-image check
#   of 2026-12-08, which APC still has to confirm.
# - waiting: not checked by ETC yet (version 1).
# - apc-right: APC marked the fact Right in the December 15 review.
# - etc-rewrite-apc-confirmed: APC marked the round 1 rewrite Right.
# - source-rechecked: the source page clarified an optional fact marked Unsure in the workbook.
CheckStatus = Literal[
    "etc-right", "etc-rewrite", "waiting", "apc-right", "etc-rewrite-apc-confirmed", "source-rechecked"
]


class CaseInput(BaseModel):
    """What the agent gets: one public document of one batch, and the pages it may read."""

    doc_code: str
    batch_code: str
    pages: list[int]
    source_url: str = Field(description="The public PDF; add #page=N to open a page.")


class FactPattern(BaseModel):
    # An unknown key is an error, never dropped: in a YAML flow mapping an unquoted comma starts a new key, which
    # silently cut E15-o1's accepted spellings from v2 to v4 ("J|J B|B J|B,J|JB" lost "B,J" and "JB").
    model_config = ConfigDict(extra="forbid")

    """A description of facts, matched field by field. An empty field matches anything.

    Text is compared without case, with every dash read as a hyphen and runs of spaces read as one. Where a
    field allows alternatives they are separated by `|`.
    """

    kind: FactKind | None = None
    sample: str | None = Field(default=None, description="Must equal the fact's sample ID.")
    analyte: list[str] = Field(default_factory=list, description="Accepted spellings; one must be in the fact's analyte.")
    qualifier: str | None = Field(default=None, description="Must equal the fact's printed qualifier; `|` separates alternatives.")
    value: str | None = Field(default=None, description="Must be in the fact's printed value or its reason.")
    keywords: list[str] = Field(default_factory=list, description="Each must be in the fact's text; `|` separates alternatives.")


class ExpectedFact(FactPattern):
    id: str
    pages: list[int] = Field(description="The pages a correct fact may cite.")
    what: str = Field(description="What the page says, for the reviewer and the judge; not used by the deterministic check.")
    check: CheckStatus = "waiting"


class MustNot(FactPattern):
    why: str


class CaseExpected(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: list[ExpectedFact] = Field(default_factory=list)
    optional: list[ExpectedFact] = Field(default_factory=list)
    must_not: list[MustNot] = Field(default_factory=list)
    samples: list[str] | None = Field(default=None, description="When set, a fact about any other sample fails the case.")


class CaseMeta(BaseModel):
    group: str
    title: str
    tests: str = ""
    etc_check: Literal["marked", "waiting"]
    notes: list[str] = Field(default_factory=list)


class CaseOutput(BaseModel):
    """What one run of the agent on one case returned and used (evals/task.py)."""

    status: Literal["finished", "stopped"]
    message: str = ""
    facts: list[Fact]
    check_notes: dict[int, str]  # fact index -> why it failed the app's checks (D-094)
    pages_read: dict[str, str]  # "DOC-0077:p2" -> the page's text, for the judge
    page_sha256: dict[str, str]  # the same pages' text hashes, so a report shows which text was read
    steps: list[str]
    requests: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: str | None  # None for a model with no price in app/costs.py


# Pydantic Evals gives a case's expected output and the task's output one type. Here they differ (the expected
# facts, and a run's facts with its usage), so the type is either, and these two narrow it.
CaseResult = CaseExpected | CaseOutput


def expected_of(value: CaseResult | None) -> CaseExpected:
    if value is None:
        return CaseExpected()
    if not isinstance(value, CaseExpected):
        raise TypeError("a case's expected output must be a CaseExpected")
    return value


def output_of(value: CaseResult) -> CaseOutput:
    if not isinstance(value, CaseOutput):
        raise TypeError("the task's output must be a CaseOutput")
    return value


EvalDataset = Dataset[CaseInput, CaseResult, CaseMeta]


def load_dataset(path: Path = DATASET_PATH) -> EvalDataset:
    from evals.evaluators import FactsCheck

    return EvalDataset.from_file(path, custom_evaluator_types=[FactsCheck])
