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


# ---------- The Dataset: what a run's answers do to its rows (D-136) ----------
#
# Approval rewrites no stored row. The Dataset and the export work out each row when it is read, from the row as the
# code read it, the run's facts and each item's latest answer. Only "Matches the report" and "Fix the value" change a
# row; an unanswered item, or one answered Can't tell, leaves the row as read.

SAMPLE_TYPES = {"normal": "normal", "field duplicate": "field_duplicate", "trip blank": "trip_blank"}
APPLIED_CHOICES = ("confirm", "correct")


@dataclass(frozen=True)
class Source:
    """The page a value comes from."""

    doc_code: str
    page_number: int


@dataclass(frozen=True)
class Reviewed:
    """A value an answer set, with the page it comes from and whether the reviewer fixed it."""

    value: str | None
    source: Source | None
    fixed: bool = False
    item: int | None = None  # the review item (from 1) whose answer set it, so the Dataset links to the decision


@dataclass(frozen=True)
class FactRef:
    """One fact an item covers, as the Dataset needs it."""

    kind: str
    sample_code: str | None
    analyte: str | None
    method: str | None
    qualifier: str | None
    reason: str
    source: Source


@dataclass(frozen=True)
class ItemAnswer:
    """One review item with its latest answer: what it covers and what the reviewer said."""

    kind: str  # fact, unstated_value or transcription_check
    choice: str | None  # the latest answer, or None
    corrected_value: str | None  # "label: old → new" lines, from Fix the value
    facts: tuple[FactRef, ...] = ()
    sample_code: str | None = None  # unstated_value: the sample whose value no page states
    result_id: int | None = None  # transcription_check: the result checked
    source: Source | None = None  # the page the item is shown beside
    n: int | None = None  # the item's number in its run, from 1


@dataclass
class Changes:
    """What a run's answers change, keyed the way rows are matched."""

    sample_types: dict[str, Reviewed]  # by sample code
    methods: dict[str, Reviewed]  # by analyte, lower case
    validator_qualifiers: dict[tuple[str, str], Reviewed]  # by (sample code, analyte lower case)
    values: dict[int, Reviewed]  # by result id: a spot check's fixed value


def parse_fix(corrected_value: str | None) -> dict[str, str]:
    """The rows a Fix the value answer changed, by label: each saved line reads "label: old → new"."""
    fixes: dict[str, str] = {}
    for line in (corrected_value or "").splitlines():
        before, arrow, new = line.rpartition(" → ")
        label = before.split(": ", 1)[0].strip()
        if arrow and label and new.strip():
            fixes[label] = new.strip()
    return fixes


def sample_type_code(text: str | None) -> str | None:
    """R4: "Trip blank", or a fact's "Identified as a trip blank sample.", as the stored code trip_blank. Text that
    names no type is kept as typed, so a reviewer's fix is never lost."""
    if text is None or not text.strip():
        return None
    lowered = text.lower()
    for words, code in SAMPLE_TYPES.items():
        if words in lowered:
            return code
    return text.strip()


def qualifier_from_fix(text: str) -> str:
    """The qualifier in a fixed qualifier row, such as "1.88 mg/L, final qualifier UJ"; the whole text if it names none."""
    match = re.search(r"final qualifier\s+(\S+)", text)
    return match.group(1).rstrip(".,") if match else text.strip()


def _sample_type_changes(item: ItemAnswer, fixes: dict[str, str], changes: Changes) -> None:
    for fact in item.facts:
        if fact.sample_code:
            fixed = fact.sample_code in fixes
            value = sample_type_code(fixes[fact.sample_code] if fixed else fact.reason)
            changes.sample_types[fact.sample_code] = Reviewed(value, fact.source, fixed, item.n)


def _method_changes(item: ItemAnswer, fixes: dict[str, str], changes: Changes) -> None:
    for fact in item.facts:
        if fact.analyte:
            fixed = "Method used" in fixes
            changes.methods[fact.analyte.lower()] = Reviewed(fixes.get("Method used", fact.method), fact.source,
                                                          fixed, item.n)


def _qualifier_changes(item: ItemAnswer, fixes: dict[str, str], changes: Changes) -> None:
    for fact in item.facts:
        if fact.sample_code and fact.analyte:
            label = f"{fact.sample_code}, {fact.analyte}"
            fixed = label in fixes
            value = qualifier_from_fix(fixes[label]) if fixed else fact.qualifier
            changes.validator_qualifiers[(fact.sample_code, fact.analyte.lower())] = Reviewed(
                value, fact.source, fixed, item.n)


FACT_CHANGES = {"sample_type": _sample_type_changes, "method_used": _method_changes, "qualifier": _qualifier_changes}


def _unstated_changes(item: ItemAnswer, fixes: dict[str, str], changes: Changes) -> None:
    """JT01's item (D-108, D-112): Matches leaves the type blank; Fix the value sets the type the reviewer gives."""
    if item.sample_code:
        fixed = "Sample type" in fixes
        changes.sample_types[item.sample_code] = Reviewed(sample_type_code(fixes.get("Sample type")),
                                                           item.source, fixed, item.n)


def _spot_check_changes(item: ItemAnswer, fixes: dict[str, str], changes: Changes) -> None:
    """A spot check changes its result only when fixed: the value the reviewer reads on the page."""
    value = fixes.get("Read by the code") or fixes.get("Printed on the page")
    if item.result_id is not None and value:
        changes.values[item.result_id] = Reviewed(value, item.source, True, item.n)


def changes_from_answers(items: Sequence[ItemAnswer]) -> Changes:
    """What a run's answered items change (D-136). Matches the report applies what the item showed; Fix the value
    applies the reviewer's value; any other answer, or none, changes nothing."""
    changes = Changes({}, {}, {}, {})
    for item in items:
        if item.choice not in APPLIED_CHOICES:
            continue
        fixes = parse_fix(item.corrected_value) if item.choice == "correct" else {}
        if item.kind == "fact":
            kinds = {fact.kind for fact in item.facts}
            for kind in kinds & FACT_CHANGES.keys():
                FACT_CHANGES[kind](item, fixes, changes)
        elif item.kind == "unstated_value":
            _unstated_changes(item, fixes, changes)
        elif item.kind == "transcription_check":
            _spot_check_changes(item, fixes, changes)
    return changes


@dataclass(frozen=True)
class FixedReading:
    """A spot check's fixed value, read the way read_as writes one (R9)."""

    value: Decimal | None
    value_printed: str | None
    qualifier: str | None


def read_fixed_value(text: str) -> FixedReading:
    """The reviewer's reading of a lab page in a fixed spot check, written as Review shows values (read_as):
    "Not detected (U) at 1.00 µg/L" is a non-detect at 1.00; "0.82 µg/L (J)" is 0.82 qualified J; "0.82" is 0.82 with
    no qualifier. A non-detect keeps no value (R9)."""
    numbers = re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))
    printed = numbers[-1] if numbers else None
    marked = re.search(r"\(([A-Z][A-Z+\-−]*)\)", text)
    if "not detected" in text.lower():
        return FixedReading(None, printed, marked.group(1) if marked else "U")
    return FixedReading(None if printed is None else Decimal(printed), printed, marked.group(1) if marked else None)


def final_qualifier(lab: str | None, validator: str | None) -> str | None:
    """R6: the validator's qualifier when there is one, otherwise the lab's."""
    return _qualifier_or_none(validator) or _qualifier_or_none(lab)


def bias(qualifier: str | None) -> str | None:
    """R6 (D-064): J+ is high, J− (or J-) is low; any other qualifier has no bias."""
    text = (qualifier or "").strip()
    if text.endswith("+"):
        return "high"
    if text.endswith(("-", "−")):
        return "low"
    return None


def detected(qualifier: str | None, value: Decimal | None) -> str:
    """R8, R9: a result qualified U (alone or as UJ) is not detected; a result with a value and no U is detected; R is
    rejected and left out of detected counts; anything else is unknown."""
    text = (qualifier or "").strip().upper()
    if text.startswith("R"):
        return "rejected"
    if text.startswith("U"):
        return "no"
    return "yes" if value is not None else "unknown"


# ---------- Screening levels (R11, R15) ----------

UG_PER_L = {"ug/L": Decimal(1), "µg/L": Decimal(1), "ppb": Decimal(1), "mg/L": Decimal(1000), "ppm": Decimal(1000)}


def in_ug_per_l(value: Decimal | None, unit: str) -> Decimal | None:
    """A value in µg/L, so results in mg/L compare with levels in ppb; None for a unit not listed."""
    factor = UG_PER_L.get(unit.strip())
    return None if value is None or factor is None else value * factor


@dataclass(frozen=True)
class Level:
    """One screening level a result is compared with: printed for it on a page, or a row of the dated table."""

    value: Decimal
    unit: str
    basis: str
    source: Source
    effective_from: str | None = None
    effective_to: str | None = None


@dataclass(frozen=True)
class Comparison:
    level: Level
    above: bool  # the result is above the level (R11); never for a non-detect
    limit_above: bool  # the MDL, or a non-detect's reported limit, is above the level (R15)


def compare(value: Decimal | None, unit: str, is_detected: bool, limit: Decimal | None,
            levels: Sequence[Level]) -> list[Comparison]:
    """R11 and R15: the result compared with every level, each kept. A non-detect is never above a level; its
    reported limit is R15's concern. A level in a unit that can't be converted is kept, compared with nothing."""
    result = in_ug_per_l(value, unit) if is_detected else None
    limit_ug = in_ug_per_l(limit, unit)
    comparisons = []
    for level in levels:
        level_ug = in_ug_per_l(level.value, level.unit)
        above = result is not None and level_ug is not None and result > level_ug
        limit_above = limit_ug is not None and level_ug is not None and limit_ug > level_ug
        comparisons.append(Comparison(level, above, limit_above))
    return comparisons
