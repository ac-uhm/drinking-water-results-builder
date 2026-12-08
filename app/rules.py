"""Business rules in plain Python, as listed in docs/rulebook.md. No FastAPI, no LLM client."""

from dataclasses import dataclass


@dataclass(frozen=True)
class QualifierComparison:
    """The validator qualifier to keep for one result, or a review item when sources disagree."""

    qualifier: str | None
    needs_review: bool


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
