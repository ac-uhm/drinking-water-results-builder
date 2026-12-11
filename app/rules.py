"""Business rules in plain Python, as listed in docs/rulebook.md. No FastAPI, no LLM client."""

import re
from dataclasses import dataclass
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
