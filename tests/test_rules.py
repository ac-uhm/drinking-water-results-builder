"""R9: a non-detect reads as not detected at its printed limit.

R16: when two sources give different validator qualifiers for the same result,
the result gets a review item and neither qualifier is chosen. A source that
applies no qualifier counts as "none". See docs/rulebook.md and docs/proposal.md.
"""

import random
from datetime import datetime, timedelta
from decimal import Decimal

from app.rules import (
    Answer,
    ItemState,
    QualifierComparison,
    answer_problem,
    approval_blockers,
    cas_is_valid,
    choose_spot_checks,
    compare_validator_qualifiers,
    context_problem,
    group_facts,
    needs_context,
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


# ---------- Review items (D-076, D-118) ----------

def test_facts_group_into_one_item_per_kind_that_changes_the_data() -> None:
    facts = [(1, "sample_type"), (2, "coverage"), (3, "sample_type"), (4, "qualifier"), (5, "limit_note"),
             (6, "sample_type"), (7, "method_used"), (8, "recommendation"), (9, "above_screening")]
    items = group_facts(facts)
    assert [(i.fact_kind, i.fact_ids) for i in items] == [
        ("sample_type", (1, 3, 6)), ("method_used", (7,)), ("qualifier", (4,))]
    assert items[0].description == "Sample types the reports state: 3 facts"
    assert items[1].description == "The method the reports say was used: 1 fact"


def test_no_facts_make_no_items() -> None:
    assert group_facts([]) == []
    assert group_facts([(1, "coverage")]) == []


def test_spot_checks_take_one_from_each_layout_and_fill_up_to_five() -> None:
    candidates = [(n, "organic") for n in range(1, 331)] + [(331, "inorganic"), (332, "inorganic")]
    for seed in range(50):
        chosen = choose_spot_checks(candidates, random.Random(seed))
        assert len(chosen) == 5 and len(set(chosen)) == 5
        assert chosen == sorted(chosen)
        assert any(result_id > 330 for result_id in chosen)  # the TOC layout is always covered
        assert any(result_id <= 330 for result_id in chosen)


def test_spot_checks_are_the_same_for_the_same_seed_and_a_small_batch_gets_all_it_has() -> None:
    candidates = [(n, "organic") for n in range(1, 40)]
    assert choose_spot_checks(candidates, random.Random(7)) == choose_spot_checks(candidates, random.Random(7))
    assert choose_spot_checks([(1, "organic"), (2, "inorganic")], random.Random(1)) == [1, 2]
    assert choose_spot_checks([], random.Random(1)) == []


def test_with_more_layouts_than_checks_each_check_covers_a_different_layout() -> None:
    candidates = [(n, f"layout {n}") for n in range(1, 8)]
    chosen = choose_spot_checks(candidates, random.Random(3), count=3)
    assert len(chosen) == 3


# ---------- Answers (D-052, D-053, D-055, D-075) ----------

T0 = datetime(2026, 12, 12, 9, 0)
UNANSWERED = ItemState(1, None, None)


def answered(choice: str, context_after: int | None = None) -> ItemState:
    context = None if context_after is None else T0 + timedelta(minutes=context_after)
    return ItemState(1, Answer(choice, T0), context)


def test_an_answer_can_be_saved_and_changed_before_approval() -> None:
    assert answer_problem("draft", False, "reviewer", "confirm", None, None, UNANSWERED) is None
    assert answer_problem("draft", False, "reviewer", "correct", None, None, answered("confirm")) is not None
    assert answer_problem("draft", False, "reviewer", "correct", "1.9", "p. 4 prints 1.9", answered("confirm")) is None


def test_answers_lock_once_the_run_is_approved() -> None:
    problem = answer_problem("approved", False, "reviewer", "confirm", None, None, answered("confirm"))
    assert problem == "This run is approved, so its answers are locked."


def test_fix_the_value_needs_the_corrected_value_and_a_note() -> None:
    for value, note in [(None, "p. 4"), ("1.9", None), ("  ", "p. 4"), ("1.9", " ")]:
        assert answer_problem("draft", False, "reviewer", "correct", value, note, UNANSWERED) is not None


def test_cant_tell_needs_a_note_saying_what_is_missing() -> None:
    assert answer_problem("draft", False, "reviewer", "cant_tell", None, " ", UNANSWERED) is not None
    assert answer_problem("draft", False, "reviewer", "cant_tell", None, "Which page lists JT02?", UNANSWERED) is None


def test_an_unknown_answer_is_refused() -> None:
    assert answer_problem("draft", False, "reviewer", "approve", None, None, UNANSWERED) is not None


def test_a_cant_tell_item_takes_no_new_answer_until_the_maintainer_adds_context() -> None:
    assert needs_context(answered("cant_tell"))
    assert needs_context(answered("cant_tell", context_after=-5))  # context from before the answer doesn't count
    assert not needs_context(answered("cant_tell", context_after=5))
    assert not needs_context(answered("confirm"))
    assert answer_problem("draft", False, "reviewer", "confirm", None, None, answered("cant_tell")) is not None
    assert answer_problem("draft", False, "reviewer", "confirm", None, None, answered("cant_tell", 5)) is None
    assert answer_problem("draft", False, "reviewer", "cant_tell", None, "Still unsure", answered("cant_tell", 5)) is None


def test_only_the_reviewer_answers_and_the_practice_reviewer_only_practises() -> None:
    assert answer_problem("draft", False, "maintainer", "confirm", None, None, UNANSWERED) is not None
    assert answer_problem("draft", False, "practice", "confirm", None, None, UNANSWERED) is not None
    assert answer_problem("draft", True, "reviewer", "confirm", None, None, UNANSWERED) is not None
    assert answer_problem("draft", True, "practice", "confirm", None, None, UNANSWERED) is None


def test_only_the_maintainer_adds_context_and_only_to_a_cant_tell_item_before_approval() -> None:
    cant_tell = answered("cant_tell")
    assert context_problem("draft", "maintainer", "See p. 7.", cant_tell) is None
    assert context_problem("draft", "reviewer", "See p. 7.", cant_tell) is not None
    assert context_problem("draft", "maintainer", "  ", cant_tell) is not None
    assert context_problem("draft", "maintainer", "See p. 7.", answered("confirm")) is not None
    assert context_problem("draft", "maintainer", "See p. 7.", UNANSWERED) is not None
    assert context_problem("approved", "maintainer", "See p. 7.", cant_tell) is not None


def test_approval_waits_for_every_item_and_for_every_cant_tell_to_be_answered_again() -> None:
    assert approval_blockers("draft", False, [answered("confirm"), answered("correct")]) == []
    assert approval_blockers("draft", False, [answered("confirm"), UNANSWERED]) == ["1 item not answered."]
    waiting = approval_blockers("draft", False, [answered("cant_tell"), answered("cant_tell", 5)])
    assert waiting == ["1 item waiting for the maintainer's context.",
                       "1 item with context, waiting for the reviewer to answer again."]


def test_a_practice_run_or_a_run_that_timed_out_is_never_approved() -> None:
    assert approval_blockers("draft", True, []) == ["A practice run is never approved."]
    assert approval_blockers("timed_out", False, []) == ["A run that is timed out can't be approved."]
