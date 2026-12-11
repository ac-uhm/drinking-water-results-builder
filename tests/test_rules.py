"""R9: a non-detect reads as not detected at its printed limit.

R16: when two sources give different validator qualifiers for the same result,
the result gets a review item and neither qualifier is chosen. A source that
applies no qualifier counts as "none". See docs/rulebook.md and docs/proposal.md.
"""

from decimal import Decimal

from app.rules import (
    QualifierComparison,
    cas_is_valid,
    compare_validator_qualifiers,
    read_as,
    stored_value,
)


def test_cas_numbers_printed_on_doc_0041_p4_pass_their_check_digit() -> None:
    for cas in ("75-01-4", "71-43-2", "179601-23-1", "120-82-1", "91-20-3"):
        assert cas_is_valid(cas), cas


def test_a_cas_number_with_a_wrong_check_digit_or_no_number_fails() -> None:
    assert not cas_is_valid("75-01-5")
    assert not cas_is_valid("NA")


def test_r09_a_non_detect_is_stored_with_no_value_and_a_result_as_printed() -> None:
    assert stored_value("1.00", "U") is None
    assert stored_value("1.88", "") == Decimal("1.88")


def test_r09_a_u_result_reads_as_not_detected_at_its_printed_limit() -> None:
    # 220113-I1-HT01, vinyl chloride: 1.00 U ug/L (DOC-0041 p. 4).
    assert read_as("1.00", "ug/L", "U") == "Not detected (U) at 1.00 µg/L"


def test_r09_a_value_with_no_lab_qualifier_reads_as_printed() -> None:
    # 220113-I1-IT01, TOC: 1.88 mg/L with no lab qualifier (DOC-0041 p. 38).
    assert read_as("1.88", "mg/L", "") == "1.88 mg/L"
    assert read_as("2.28", "mg/L", "J") == "2.28 mg/L (J)"


def test_sources_that_agree_keep_the_shared_qualifier() -> None:
    # 011522-18-02, C8-C44: J+ in the DOH table (DOC-0126 p. 1)
    # and in the validation checklist (DOC-0131 p. 2).
    assert compare_validator_qualifiers("J+", "J+") == QualifierComparison(
        qualifier="J+", needs_review=False
    )


def test_sources_that_disagree_get_a_review_item_and_no_qualifier() -> None:
    # 011822-48-04, C8-C44 = 38: validator U in the DOH table (DOC-0126 p. 2),
    # while the checklist says no results were qualified (DOC-0128 p. 1).
    assert compare_validator_qualifiers("U", None) == QualifierComparison(
        qualifier=None, needs_review=True
    )


def test_no_qualifier_in_either_source_counts_as_agreement() -> None:
    # A source that applies no qualifier counts as "none", whether it is
    # missing or printed as an empty cell.
    assert compare_validator_qualifiers(None, "") == QualifierComparison(
        qualifier=None, needs_review=False
    )
