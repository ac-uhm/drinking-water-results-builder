"""The deterministic check of the eval cases (evals/scoring.py and the FactsCheck evaluator). No model, no database."""

from typing import Any

import pytest
import yaml
from pydantic import ValidationError
from pydantic_evals import Case

from app.agent import Fact
from evals.cases import (
    CaseExpected,
    CaseInput,
    CaseOutput,
    CaseResult,
    EvalDataset,
    ExpectedFact,
    MustNot,
)
from evals.evaluators import FactsCheck
from evals.scoring import matches, normalize, qualifier_matches, score_case

E01 = CaseInput(doc_code="DOC-0077", batch_code="C22A016", pages=[1, 2, 3, 4], source_url="https://example.org/2992")
TRIP_BLANK = ExpectedFact(id="E01-1", kind="sample_type", sample="220113-I1-HT01", keywords=["trip blank"], pages=[3],
                          what="HT01 is a trip blank.")
TOC_J = ExpectedFact(id="E01-4", kind="qualifier", sample="220113-I1-IT01", analyte=["Total Organic Carbon", "TOC"],
                     qualifier="J", value="1.88", pages=[2], what="TOC 1.88 J, reason L.")
EXPECTED = CaseExpected(required=[TRIP_BLANK, TOC_J])


def fact(**fields: Any) -> Fact:
    return Fact(**{"kind": "coverage", "reason": "", "evidence_id": "DOC-0077:p1", **fields})


RIGHT = [
    fact(kind="sample_type", sample_id="220113-I1-HT01", reason="Identified as a trip blank sample.",
         evidence_id="DOC-0077:p3"),
    fact(kind="qualifier", sample_id="220113-I1-IT01", analyte="Total Organic Carbon", value_printed="1.88",
         qualifier_printed="J", reason="Final result 1.88 mg/L, J, reason code L.", evidence_id="DOC-0077:p2"),
]


def test_right_facts_on_their_pages_pass() -> None:
    score = score_case(E01, EXPECTED, RIGHT)
    assert score.passed and score.recall == 1.0


def test_a_right_fact_on_the_wrong_page_is_not_found() -> None:
    moved = [RIGHT[0].model_copy(update={"evidence_id": "DOC-0077:p1"}), RIGHT[1]]
    score = score_case(E01, EXPECTED, moved)
    assert score.missing == ["E01-1"] and score.recall == 0.5


def test_the_date_prefix_of_a_sample_matters() -> None:
    """E04: 220114-I1-HT03 and 220113-I1-HT03 are different samples."""
    pattern = ExpectedFact(id="x", kind="coverage", sample="220114-I1-HT03", pages=[2], what="")
    assert not matches(fact(sample_id="220113-I1-HT03"), pattern)
    assert matches(fact(sample_id="220114‐I1‐HT03"), pattern)  # the hyphens of DOC-0061 p. 2 (U+2010) read as hyphens


def test_an_analyte_is_matched_as_a_whole_word() -> None:
    """E09: naphthalene must not be found in 1-methylnaphthalene."""
    naphthalene = ExpectedFact(id="x", analyte=["naphthalene"], pages=[1], what="")
    assert not matches(fact(analyte="1-methylnaphthalene"), naphthalene)
    assert matches(fact(analyte="Naphthalene"), naphthalene)
    assert normalize("1,1- dichloroethene") == "1,1-dichloroethene"  # a line break after a hyphen


def test_a_qualifier_the_answer_key_doesnt_list_is_a_qualifier_to_check() -> None:
    """A VOC in a named sample qualified J, when the page says no VOC needed qualification: a person checks it."""
    voc = fact(kind="qualifier", sample_id="220113-I1-HT02", analyte="Benzene", qualifier_printed="J",
               reason="Qualified J.", evidence_id="DOC-0077:p1")
    score = score_case(E01, EXPECTED, [*RIGHT, voc])
    assert score.qualifiers_to_check == [3] and not score.passed


def test_a_faithful_qualifier_without_its_value_or_its_sample_is_not_to_check() -> None:
    """E01: the J on IT01's TOC with no value printed, and p. 1's "results were flagged J" for the TOC samples, which
    names no sample (the optional fact E01-o2)."""
    flagged = ExpectedFact(id="E01-o2", analyte=["Total Organic Carbon", "TOC"], qualifier="J", pages=[1, 4],
                           what="TOC results were flagged J.")
    expected = CaseExpected(required=[TRIP_BLANK, TOC_J], optional=[flagged])
    no_value = RIGHT[1].model_copy(update={"value_printed": None, "reason": "The TOC result was qualified J."})
    no_sample = fact(kind="qualifier", qualifier_printed="J",
                     reason="A method blank was not prepped with the TOC samples; results were flagged J.")
    assert score_case(E01, expected, [RIGHT[0], no_value, no_sample]).qualifiers_to_check == []


def test_a_qualifier_that_names_no_sample_is_never_to_check_and_the_fact_stays_missing() -> None:
    """v4 (APC, Dec 16): only a fact that names a sample can change a row, so only it is checked. "C8-C44 qualified
    J+" with the sample left out, or "TOC results were flagged J", isn't a qualifier to check, whatever the
    qualifier; the expected fact still needs its sample, so it stays missing. The same J on another sample is
    still to check."""
    no_sample = RIGHT[1].model_copy(update={"sample_id": None})
    score = score_case(E01, EXPECTED, [RIGHT[0], no_sample])
    assert score.qualifiers_to_check == [] and score.missing == [TOC_J.id] and not score.passed
    other_sample = RIGHT[1].model_copy(update={"sample_id": "220113-I1-HT02"})
    other_qualifier = no_sample.model_copy(update={"qualifier_printed": "UJ"})
    assert score_case(E01, EXPECTED, [*RIGHT, other_sample, other_qualifier]).qualifiers_to_check == [3]


def test_a_qualifier_matches_by_its_flags_whatever_the_brackets_commas_and_order() -> None:
    """v5, APC's page check of E15: DOC-0129 p. 5 prints "90J (J B)", and the model wrote "J (J B)". It carries the
    same flags as the accepted "J B"; a different set of flags, or one flag written as two, still doesn't match."""
    accepted = "J|J B|B J|B,J|JB"
    for printed in ("J (J B)", "J B", "B J", "B,J", "b, j", "JB", "J"):
        assert qualifier_matches(fact(qualifier_printed=printed), accepted), printed
    for printed in ("J+", "UJ", "J B U", "", "U"):
        assert not qualifier_matches(fact(qualifier_printed=printed), accepted), printed
    assert qualifier_matches(fact(qualifier_printed="J+"), "J+") and not qualifier_matches(fact(qualifier_printed="J"), "J+")
    assert not qualifier_matches(fact(qualifier_printed="U J"), "UJ")


def test_an_unknown_key_in_an_expected_fact_is_an_error_never_dropped() -> None:
    """v2 to v4 wrote E15-o1's spellings unquoted inside { }, where a comma starts a new key: YAML read
    "J|J B|B J|B" and a key "J|JB", and the model silently dropped it with "B,J" and "JB"."""
    raw = yaml.safe_load("{id: E15-o1, pages: [5], what: x, qualifier: J|J B|B J|B,J|JB}")
    assert raw["qualifier"] == "J|J B|B J|B" and "J|JB" in raw  # how YAML reads it
    with pytest.raises(ValidationError):
        ExpectedFact.model_validate(raw)
    quoted = yaml.safe_load('{id: E15-o1, pages: [5], what: x, qualifier: "J|J B|B J|B,J|JB"}')
    assert ExpectedFact.model_validate(quoted).qualifier == "J|J B|B J|B,J|JB"


def test_the_expected_qualifier_under_another_kind_is_not_to_check_but_a_different_one_is() -> None:
    as_note = RIGHT[1].model_copy(update={"kind": "limit_note"})
    other = RIGHT[1].model_copy(update={"qualifier_printed": "UJ"})
    assert score_case(E01, EXPECTED, [RIGHT[0], RIGHT[1], as_note]).qualifiers_to_check == []
    assert score_case(E01, EXPECTED, [*RIGHT, other]).qualifiers_to_check == [3]


def test_a_fact_citing_a_page_outside_the_case_fails() -> None:
    elsewhere = [fact(evidence_id="DOC-0041:p2"), fact(evidence_id="DOC-0077:p9"), fact(evidence_id="p. 2")]
    assert score_case(E01, EXPECTED, [*RIGHT, *elsewhere]).outside_pages == [3, 4, 5]


def test_must_not_patterns_and_the_case_samples() -> None:
    """E05: no TOC limit said to be above the requirement, and no sample outside 2A14029."""
    expected = CaseExpected(
        samples=["220113-I1-HT02", "220113-I1-HT03"],
        must_not=[MustNot(kind="limit_note", analyte=["TOC"], keywords=["exceed|above"], why="below the QAPP's")])
    below = fact(kind="limit_note", analyte="TOC", reason="The lab RL 0.3 and MDL 0.19 mg/L are below the QAPP MDL.")
    above = fact(kind="limit_note", analyte="TOC", reason="The MDL exceeds the QAPP MDL.")
    other_batch = fact(sample_id="220113-I1-FT02")
    hits = score_case(E01, expected, [below, above, other_batch]).must_not
    assert hits == ["fact 2: below the QAPP's", "fact 3: 220113-I1-FT02 is not one of the case's samples"]


def test_a_case_with_nothing_required_passes_with_no_facts() -> None:
    assert score_case(E01, CaseExpected(), []).passed


def output(facts: list[Fact]) -> CaseOutput:
    return CaseOutput(status="finished", facts=facts, check_notes={}, pages_read={}, page_sha256={}, steps=[],
                      requests=0, input_tokens=0, output_tokens=0, cache_read_tokens=0, cache_write_tokens=0,
                      cost_usd=None)


def test_the_evaluator_reports_each_check_with_its_reason() -> None:
    dataset = EvalDataset(name="one case", cases=[Case(name="E01", inputs=E01, expected_output=EXPECTED)],
                          evaluators=[FactsCheck()])

    def task(inputs: CaseInput) -> CaseResult:
        return output(RIGHT[:1])

    case = dataset.evaluate_sync(task, progress=False).cases[0]
    assert case.scores["required recall"].value == 0.5
    assert case.assertions["case passed"].value is False
    assert case.assertions["required facts found"].reason == "missing: E01-4"
    assert case.assertions["no qualifier to check"].value is True
