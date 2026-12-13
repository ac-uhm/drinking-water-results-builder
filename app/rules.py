"""Business rules in plain Python, as listed in docs/rulebook.md. No FastAPI, no LLM client."""

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class QualifierComparison:
    """The validator qualifier to keep for one result, or a review item when sources disagree."""

    qualifier: str | None
    needs_review: bool


UNIT_SYMBOLS = {"ug/L": "µg/L"}
CAS_PATTERN = re.compile(r"(\d{2,7})-(\d{2})-(\d)")


def cas_is_valid(cas: str) -> bool:
    """A CAS registry number's own check digit: the other digits, read from the right, times 1, 2, 3 ...,
    summed, modulo 10 (data design rule: CAS numbers are validated, starting with the check digit)."""
    match = CAS_PATTERN.fullmatch(cas.strip())
    if match is None:
        return False
    digits = (match.group(1) + match.group(2))[::-1]
    return sum(int(d) * position for position, d in enumerate(digits, start=1)) % 10 == int(match.group(3))


def stored_value(value_printed: str, qualifier_printed: str) -> Decimal | None:
    """R9: a non-detect (U) is stored with no value; its printed number is the limit it was reported at.
    Any other printed number is stored as printed."""
    if qualifier_printed.strip() == "U":
        return None
    try:
        return Decimal(value_printed.strip())
    except InvalidOperation:
        return None


def read_as(value_printed: str, unit: str, qualifier_printed: str) -> str:
    """R9: how a value read from a lab page is shown beside its page. A U result is a non-detect, and
    the value printed beside it is the limit it was reported at; any other qualifier stays beside the value.
    For example "Not detected (U) at 1.00 µg/L" or "1.88 mg/L"."""
    shown_unit = UNIT_SYMBOLS.get(unit, unit)
    qualifier = qualifier_printed.strip()
    if qualifier == "U":
        return f"Not detected (U) at {value_printed} {shown_unit}"
    return f"{value_printed} {shown_unit}" + (f" ({qualifier})" if qualifier else "")


def _qualifier_or_none(printed: str | None) -> str | None:
    """A source that applies no qualifier, missing or an empty cell, counts as "none"."""
    if printed is None or not printed.strip():
        return None
    return printed.strip()


def compare_validator_qualifiers(first: str | None, second: str | None) -> QualifierComparison:
    """R16: when two sources give different validator qualifiers for the same result, the
    result gets a review item and neither qualifier is chosen."""
    first_qualifier = _qualifier_or_none(first)
    second_qualifier = _qualifier_or_none(second)
    if first_qualifier != second_qualifier:
        return QualifierComparison(qualifier=None, needs_review=True)
    return QualifierComparison(qualifier=first_qualifier, needs_review=False)


# ---------- Review items: which facts become items, and which results are spot-checked (D-076, D-118) ----------

# One review item per kind of fact that changes the data. The other kinds (limit notes, coverage, recommendations
# and facts above a screening level) show in the Facts tab and need no decision (D-118).
ITEM_FACT_KINDS = ("sample_type", "method_used", "qualifier")
ITEM_TITLES = {
    "sample_type": "Sample types the reports state",
    "method_used": "The method the reports say was used",
    "qualifier": "Validator qualifiers the reports apply",
}
# Five spot checks per batch, at least one per results layout, until the reviewer answers round 3 (D-076).
SPOT_CHECK_COUNT = 5


@dataclass(frozen=True)
class FactItem:
    """One review item covering every fact of one kind."""

    fact_kind: str
    fact_ids: tuple[int, ...]
    description: str


def group_facts(facts: Sequence[tuple[int, str]]) -> list[FactItem]:
    """The review items for a run's facts, given (fact id, kind) in the order saved: one per kind that changes
    the data, in the order of ITEM_FACT_KINDS. A fact that failed its checks is a fact like any other here; its
    note shows inside the item (D-094, D-118)."""
    items = []
    for kind in ITEM_FACT_KINDS:
        ids = tuple(fact_id for fact_id, fact_kind in facts if fact_kind == kind)
        if ids:
            count = f"{len(ids)} fact" + ("" if len(ids) == 1 else "s")
            items.append(FactItem(kind, ids, f"{ITEM_TITLES[kind]}: {count}"))
    return items


def choose_spot_checks(candidates: Sequence[tuple[int, str]], rng: random.Random,
                       count: int = SPOT_CHECK_COUNT) -> list[int]:
    """Which results to spot-check, given (result id, results layout): one random result from each layout first,
    then random results from the rest, up to count. The ids come back in the order of the candidates, so the
    items always read in page order. A batch with fewer results than count gets them all."""
    chosen: list[int] = []
    for layout in sorted({layout for _, layout in candidates}):
        if len(chosen) < count:
            chosen.append(rng.choice([result_id for result_id, same in candidates if same == layout]))
    rest = [result_id for result_id, _ in candidates if result_id not in chosen]
    chosen.extend(rng.sample(rest, min(count - len(chosen), len(rest))))
    return [result_id for result_id, _ in candidates if result_id in chosen]


# ---------- Answers: what may be saved, and what blocks approval (D-052, D-053, D-055, D-075) ----------

CHOICES = ("confirm", "correct", "cant_tell")


@dataclass(frozen=True)
class Answer:
    choice: str
    decided_at: datetime


@dataclass(frozen=True)
class ItemState:
    """A review item's answers, as the rules see them."""

    item_id: int
    latest: Answer | None  # the most recent answer, or None if unanswered
    latest_context_at: datetime | None  # when the maintainer last added context, or None


def _blank(text: str | None) -> bool:
    return text is None or not text.strip()


def needs_context(state: ItemState) -> bool:
    """The latest answer is Can't tell and the maintainer hasn't added context since (D-055)."""
    if state.latest is None or state.latest.choice != "cant_tell":
        return False
    return state.latest_context_at is None or state.latest_context_at <= state.latest.decided_at


def answer_problem(run_status: str, run_is_practice: bool, user_role: str, choice: str,
                   corrected_value: str | None, note: str | None, state: ItemState) -> str | None:
    """Why an answer can't be saved, or None if it can. Answers lock once the run is approved (D-052); "Fix the
    value" needs a corrected value and a note (D-050), and "Can't tell" a note saying what is missing, so the maintainer
    knows what context to add (the canvas V1Review board); a Can't tell item takes no new answer until the maintainer
    has added context (D-055); the practice reviewer answers practice runs only, and only the reviewer or the
    practice reviewer answers at all (D-075, D-120)."""
    if user_role not in ("reviewer", "practice"):
        return "Only a reviewer can answer review items."
    if user_role == "practice" and not run_is_practice:
        return "The practice reviewer answers practice runs only."
    if user_role == "reviewer" and run_is_practice:
        return "A practice run takes answers from the practice reviewer only."
    if run_status == "approved":
        return "This run is approved, so its answers are locked."
    if choice not in CHOICES:
        return f"{choice!r} is not an answer."
    if choice == "correct" and (_blank(corrected_value) or _blank(note)):
        return "Fixing a value needs the corrected value and a note."
    if choice == "cant_tell" and _blank(note):
        return "Say what you would need to decide."
    if needs_context(state):
        return "This item is waiting for the maintainer's context before it can be answered again."
    return None


def context_problem(run_status: str, user_role: str, note: str | None, state: ItemState) -> str | None:
    """Why the maintainer can't add context to an item, or None if they can: only on an item whose latest answer
    is Can't tell, only before approval, and never from a reviewer (the maintainer never answers items, D-055)."""
    if user_role != "maintainer":
        return "Only the maintainer adds context."
    if run_status == "approved":
        return "This run is approved, so its notes are locked."
    if state.latest is None or state.latest.choice != "cant_tell":
        return "Context can be added only to an item whose latest answer is Can't tell."
    if _blank(note):
        return "Add the note."
    return None


def approval_blockers(run_status: str, run_is_practice: bool, items: Sequence[ItemState]) -> list[str]:
    """What stops a run from being approved; an empty list means it can be. A practice run is never approved."""
    if run_is_practice:
        return ["A practice run is never approved."]
    if run_status != "draft":
        return [f"A run that is {run_status.replace('_', ' ')} can't be approved."]
    blockers = []
    unanswered = sum(1 for state in items if state.latest is None)
    if unanswered:
        blockers.append(f"{unanswered} item{'s' if unanswered != 1 else ''} not answered.")
    waiting = sum(1 for state in items if needs_context(state))
    answered_again = sum(1 for state in items if state.latest is not None
                         and state.latest.choice == "cant_tell" and not needs_context(state))
    if waiting:
        blockers.append(f"{waiting} item{'s' if waiting != 1 else ''} waiting for the maintainer's context.")
    if answered_again:
        blockers.append(f"{answered_again} item{'s' if answered_again != 1 else ''} with context, "
                        "waiting for the reviewer to answer again.")
    return blockers
