"""Locations from the committed snapshot, and each sample's location as DOC-0005 prints it (D-046, D-047, R13).

A sample printed under one location is located, citing the first page that shows it. A sample
printed under two locations is conflicting_sources: no location is picked, and the note names both
(R16). Columns whose sample ID couldn't be read are counted, not guessed.

DOC-0005 is a summary made in March 2022, so it places samples but doesn't date them (D-105): a
sample's collection date comes from its lab report. DOC-0005 p. 3 prints 2021-01-28 for
I1-DWS-I1-1324-122821-A, where its lab report prints 12/28/21 (DOC-0003 p. 71).
"""

import csv
from dataclasses import dataclass
from pathlib import Path

import psycopg

from app.readers import as_words
from app.readers.navy_results_table import SampleColumn, read_sample_columns

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "locations_I1.csv"
RESULTS_TABLE = "DOC-0005"


@dataclass(frozen=True)
class Placement:
    sample_code: str
    location_code: str | None
    page_id: int
    status: str  # located or conflicting_sources
    note: str | None
    sample_type: str
    sampling_condition: str | None


def sample_type(printed: str) -> str:
    """The legend on every page: "N (Normal)" and its variants are normal samples, "FD (Field Duplicate)" duplicates."""
    if printed.startswith("FD"):
        return "field_duplicate"
    if printed.startswith("N"):
        return "normal"
    raise ValueError(f'sample type "{printed}" is not in the table\'s legend')


def placements(pages: list[tuple[int, int, list[SampleColumn]]]) -> tuple[list[Placement], int]:
    """Each sample's placement from (page id, page number, columns) in page order, and the number of unread columns."""
    seen: dict[str, list[tuple[int, int, SampleColumn]]] = {}
    unread = 0
    for page_id, number, columns in pages:
        for column in columns:
            if column.sample_code is None:
                unread += 1
            else:
                seen.setdefault(column.sample_code, []).append((page_id, number, column))
    result = []
    for code, prints in seen.items():
        page_id, _, first = prints[0]
        locations = sorted({column.location_code for _, _, column in prints})
        conflict = len(locations) > 1
        pages_named = sorted({number for _, number, _ in prints})
        result.append(Placement(
            sample_code=code, location_code=None if conflict else locations[0], page_id=page_id,
            status="conflicting_sources" if conflict else "located",
            note=(f"{RESULTS_TABLE} prints it under {' and '.join(locations)} "
                  f"(p. {', '.join(map(str, pages_named))})") if conflict else None,
            sample_type=sample_type(first.type_printed),
            sampling_condition="72_hour_stagnation" if "72 Hour Stagnation" in first.type_printed else None))
    return result, unread


def upsert_locations(conn: psycopg.Connection, snapshot: Path = SNAPSHOT) -> int:
    with snapshot.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        conn.execute(
            """
            INSERT INTO locations (location_code, address, latitude, longitude, location_type, coordinate_source)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (location_code) DO UPDATE SET
                address = EXCLUDED.address, latitude = EXCLUDED.latitude, longitude = EXCLUDED.longitude,
                location_type = EXCLUDED.location_type, coordinate_source = EXCLUDED.coordinate_source
            """,
            (row["location_code"], row["address"] or None, float(row["latitude"]), float(row["longitude"]),
             row["location_type"], row["coordinate_source"]),
        )
    return len(rows)


def read_results_table(conn: psycopg.Connection) -> list[tuple[int, int, list[SampleColumn]]]:
    rows = conn.execute(
        "SELECT p.id, p.page_number, p.words FROM pages p JOIN documents d ON d.id = p.document_id "
        "WHERE d.doc_code = %s ORDER BY p.page_number", (RESULTS_TABLE,)).fetchall()
    return [(int(page_id), int(number), read_sample_columns(as_words(words))) for page_id, number, words in rows]


def upsert_samples(conn: psycopg.Connection, found: list[Placement]) -> None:
    """A sample already there keeps its type and date; its location, status, note and page are set from DOC-0005.
    A new sample has no collection date until its lab report is read (D-105)."""
    for placement in found:
        conn.execute(
            """
            INSERT INTO samples (sample_code, location_id, sample_type, sampling_condition,
                                 location_status, location_note, location_page_id)
            VALUES (%s, (SELECT id FROM locations WHERE location_code = %s), %s, %s, %s, %s, %s)
            ON CONFLICT (sample_code) DO UPDATE SET
                location_id = EXCLUDED.location_id, location_status = EXCLUDED.location_status,
                location_note = EXCLUDED.location_note, location_page_id = EXCLUDED.location_page_id,
                sampling_condition = COALESCE(EXCLUDED.sampling_condition, samples.sampling_condition)
            """,
            (placement.sample_code, placement.location_code, placement.sample_type, placement.sampling_condition,
             placement.status, placement.note, placement.page_id),
        )


def load_places(conn: psycopg.Connection) -> str:
    with conn.transaction():
        locations = upsert_locations(conn)
        found, unread = placements(read_results_table(conn))
        missing = sorted({p.location_code for p in found if p.location_code} -
                         {row[0] for row in conn.execute("SELECT location_code FROM locations").fetchall()})
        if missing:
            raise SystemExit(f"{RESULTS_TABLE} names locations not in the snapshot: {', '.join(missing)}")
        upsert_samples(conn, found)
    conflicts = ", ".join(p.sample_code for p in found if p.status == "conflicting_sources")
    summary = f"{locations} locations; {len(found)} samples placed from {RESULTS_TABLE}"
    if conflicts:
        summary += f"; printed under two locations: {conflicts}"
    if unread:
        summary += f"; {unread} columns with a sample ID that could not be read"
    return summary
