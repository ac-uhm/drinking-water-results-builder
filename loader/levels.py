"""Load the screening levels DOC-0005 prints beside each analyte into printed_levels (D-140, D-142, D-143).

Reads DOC-0005's stored pages, so the documents must be loaded first. An analyte is matched to the app's analytes by
its exact name (ignoring capitals) or by an alias already in analyte_aliases. Any other name is listed and left out:
a near match, such as "Tetrachloroethene (PCE)" for Tetrachloroethene, waits for the reviewer (D-109, D-143). Each
level cites the first page that prints it; if two pages print different levels for one analyte, nothing is loaded.

Run from the repository root, with DATABASE_URL set to the owner role (never results_app):

    uv run python -m loader.levels           # shows what would be loaded
    uv run python -m loader.levels --apply   # loads it; safe to run again
"""

import os
import sys
from dataclasses import dataclass, field

import psycopg
from dotenv import load_dotenv

from app.readers import LayoutError
from app.readers.levels import PrintedLevel, read_levels

DOCUMENT = "DOC-0005"
# Names DOC-0005 prints that are close to, but not exactly, one of C22A016's analytes. They load only once the
# reviewer confirms each pair and it is added to analyte_aliases (D-143).
WAITING_FOR_REVIEWER = {
    "Ethylbenzene": "Ethyl benzene",
    "Tetrachloroethene (PCE)": "Tetrachloroethene",
    "Trichloroethene (TCE)": "Trichloroethene",
    "m,p-Xylene": "m,p-Xylenes",
}


@dataclass
class Plan:
    rows: list[tuple[int, int, int, PrintedLevel]] = field(default_factory=list)  # (analyte id, page id, page, level)
    unmatched: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    skipped_pages: list[int] = field(default_factory=list)


def _analyte_ids(conn: psycopg.Connection) -> dict[str, int]:
    names = {str(n).lower(): int(i) for i, n in conn.execute("SELECT id, standard_name FROM analytes").fetchall()}
    aliases = {str(a).lower(): int(i) for i, a in conn.execute("SELECT analyte_id, alias FROM analyte_aliases")}
    return {**aliases, **names}


def _pages(conn: psycopg.Connection) -> list[tuple[int, int, str]]:
    return [(int(pid), int(number), str(text)) for pid, number, text in conn.execute(
        "SELECT p.id, p.page_number, p.text FROM pages p JOIN documents d ON d.id = p.document_id "
        "WHERE d.doc_code = %s ORDER BY p.page_number", (DOCUMENT,)).fetchall()]


def plan(conn: psycopg.Connection) -> Plan:
    """What the load would write: one row per analyte with a printed level, citing the first page that prints it."""
    ids = _analyte_ids(conn)
    result = Plan()
    first: dict[str, tuple[int, int, PrintedLevel]] = {}
    for page_id, number, text in _pages(conn):
        try:
            levels = read_levels(text)
        except LayoutError:
            result.skipped_pages.append(number)
            continue
        for level in levels:
            seen = first.get(level.analyte_printed)
            if seen is None:
                first[level.analyte_printed] = (page_id, number, level)
            elif (seen[2].value, seen[2].basis) != (level.value, level.basis):
                result.conflicts.append(f"{level.analyte_printed}: p. {seen[1]} and p. {number} differ")
    for name, (page_id, number, level) in first.items():
        if level.value is None or level.basis is None:
            continue
        if name.lower() in ids:
            result.rows.append((ids[name.lower()], page_id, number, level))
        else:
            result.unmatched.append(name)
    return result


def apply(conn: psycopg.Connection, planned: Plan) -> int:
    """Write the planned rows; a row already there is left as it is. Returns how many were added."""
    if planned.conflicts:
        raise ValueError("Pages disagree; nothing loaded: " + "; ".join(planned.conflicts))
    added = 0
    with conn.transaction():
        for analyte_id, page_id, _, level in planned.rows:
            cursor = conn.execute(
                "INSERT INTO printed_levels (analyte_id, page_id, analyte_printed, value, unit, basis) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (analyte_id, page_id, basis) DO NOTHING",
                (analyte_id, page_id, level.analyte_printed, level.value, level.unit, level.basis))
            added += cursor.rowcount
    return added


def main(argv: list[str]) -> None:
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        planned = plan(conn)
        for _, _, number, level in planned.rows:
            print(f"{level.analyte_printed}: {level.value} {level.unit} {level.basis}, {DOCUMENT} p. {number}")
        for name in planned.unmatched:
            note = f" (waits for the reviewer: {WAITING_FOR_REVIEWER[name]}?)" if name in WAITING_FOR_REVIEWER else ""
            print(f"Not matched: {name}{note}")
        for problem in planned.conflicts:
            print(f"Conflict: {problem}")
        if planned.skipped_pages:
            print(f"Pages not in the level layout: {planned.skipped_pages}")
        if "--apply" in argv:
            print(f"Added {apply(conn, planned)} levels.")
        else:
            print(f"{len(planned.rows)} levels would be loaded. Run again with --apply to load them.")


if __name__ == "__main__":
    main(sys.argv[1:])
