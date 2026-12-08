"""R16: when two sources give different validator qualifiers for the same result,
the result gets a review item and neither qualifier is chosen. A source that
applies no qualifier counts as "none". See docs/rulebook.md and docs/proposal.md.
"""

from app.rules import QualifierComparison, compare_validator_qualifiers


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
