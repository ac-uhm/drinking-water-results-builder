"""The reviewed names used in Dataset, Review and report search."""

import csv
import re
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Literal, cast

from app.rules import cas_is_valid

DATA = Path(__file__).with_name("analyte_aliases.csv")
Status = Literal["confirmed (page)", "confirmed (ETC)", "suggested"]
CONFIRMED = ("confirmed (page)", "confirmed (ETC)")


@dataclass(frozen=True)
class Alias:
    analyte: str
    alternate: str
    status: Status
    source: str
    cas: str = ""
    pubchem_cid: str = ""


def name_key(name: str) -> str:
    return " ".join(name.casefold().split())


def read_aliases(path: Path) -> tuple[Alias, ...]:
    with path.open(encoding="utf-8", newline="") as file:
        return tuple(Alias(row["analyte"], row["alternate"], cast(Status, row["status"]), row["source"],
                           row["cas"], row["pubchem_cid"]) for row in csv.DictReader(file))


def _names(rows: tuple[Alias, ...]) -> dict[str, tuple[Alias, ...]]:
    by_name: dict[str, list[Alias]] = {}
    for row in rows:
        if row.status not in (*CONFIRMED, "suggested"):
            raise ValueError(f"Unknown alias status: {row.status}")
        if row.status not in CONFIRMED:
            continue
        if not row.source or (row.cas and (not cas_is_valid(row.cas) or not row.pubchem_cid)):
            raise ValueError(f"Missing evidence for {row.alternate}")
        for name in (row.analyte, row.alternate):
            by_name.setdefault(name_key(name), []).append(row)
    for name, matches in by_name.items():
        if len({name_key(row.analyte) for row in matches}) != 1:
            raise ValueError(f"Ambiguous confirmed name: {name}")
    return {name: tuple(matches) for name, matches in by_name.items()}


ALIASES = read_aliases(DATA)
_NAMES = _names(ALIASES)


def names_for(name: str, *, cas: str | None = None) -> tuple[str, ...]:
    """Other confirmed forms of this name. Supply the CAS when matching a Dataset row."""
    key = name_key(name)
    names = (form for row in _NAMES.get(key, ()) if cas is None or not row.cas or row.cas == cas
             for form in (row.analyte, row.alternate) if name_key(form) != key)
    return tuple(dict.fromkeys(names))


def phrase_pattern(phrase: str, suffix: str = "") -> str:
    """A whole phrase, allowing line wraps, including a wrap after a printed hyphen."""
    units = re.split(r"\s+|(?<=-)(?=\S)", phrase.strip())
    body = re.escape(units[0])
    for before, after in pairwise(units):
        body += (r"\s*" if before.endswith("-") else r"\s+") + re.escape(after)
    return rf"(?<![\w-]){body}{suffix}(?![\w-])"


def expand_query(query: str) -> tuple[str, ...]:
    found = (alt for rows in _NAMES.values() for row in rows
             for term, alt in ((row.analyte, row.alternate), (row.alternate, row.analyte))
             if re.search(phrase_pattern(term), query, re.IGNORECASE)
             and not re.search(phrase_pattern(alt), query, re.IGNORECASE))
    return tuple(dict.fromkeys(found))


def aliases_in_query(query: str) -> tuple[str, ...]:
    """Confirmed names in the query and their equivalents, for classifying matching words."""
    return tuple(dict.fromkeys(name for rows in _NAMES.values() for row in rows
                               if any(re.search(phrase_pattern(term), query, re.IGNORECASE)
                                      for term in (row.analyte, row.alternate))
                               for name in (row.analyte, row.alternate)))
