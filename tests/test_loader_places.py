"""Each sample's location from DOC-0005, and the locations snapshot."""

import csv
import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

from app.readers.navy_results_table import SampleColumn
from loader.places import (
    SNAPSHOT,
    Placement,
    placements,
    sample_type,
    upsert_locations,
    upsert_samples,
)

load_dotenv()


def column(number: int, sample: str | None, location: str, printed: str = "N (Normal)") -> SampleColumn:
    return SampleColumn(column=number, location_code=location, sample_code=sample, date_printed="2022-01-13",
                        type_printed=printed)


def test_the_legend_gives_the_sample_type() -> None:
    assert sample_type("N (Normal)") == "normal"
    assert sample_type("N (72 Hour Stagnation)") == "normal"
    assert sample_type("FD (Field Duplicate)") == "field_duplicate"
    with pytest.raises(ValueError):
        sample_type("TB")


def test_a_sample_on_two_pages_under_one_location_is_located_on_the_first() -> None:
    found, unread = placements([
        (101, 1, [column(1, "220113-I1-IT02", "I1-BUTT1502"), column(5, "220115-I1-ET03", "I1-COWS1614",
                                                                     "N (72 Hour Stagnation)")]),
        (102, 2, [column(1, "220113-I1-IT02", "I1-BUTT1502")]),
    ])
    assert unread == 0
    assert found[0] == Placement("220113-I1-IT02", "I1-BUTT1502", 101, "located", None, "normal", None)
    assert found[1].sampling_condition == "72_hour_stagnation"


def test_a_sample_under_two_locations_is_not_placed_and_an_unread_column_is_counted() -> None:
    found, unread = placements([(103, 3, [column(2, "220118-I1-WT07", "I1-FH1324"),
                                          column(4, "220118-I1-WT07", "I1-HYD1324A"),
                                          column(6, None, "I1-HYD1324A")])])
    assert unread == 1
    [wt07] = found
    assert (wt07.location_code, wt07.status) == (None, "conflicting_sources")
    assert wt07.note == "DOC-0005 prints it under I1-FH1324 and I1-HYD1324A (p. 3)"


def test_the_snapshot_has_every_place_once_with_coordinates_and_a_source() -> None:
    with SNAPSHOT.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    codes = [row["location_code"] for row in rows]
    assert len(codes) == len(set(codes)) == 20  # 17 Navy places in DOC-0005 and 3 DOH intersections
    assert all(row["latitude"] and row["longitude"] and row["source"] for row in rows)
    assert "DOH-ICARUS-WAY-FORWARD-AVE" in codes  # the seed's code for the same place


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL is not set")
    with (
        psycopg.connect(os.environ["DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def test_a_sample_already_there_keeps_its_type_and_gets_its_location_and_page(conn: psycopg.Connection,
                                                                               tmp_path: Path) -> None:
    snapshot = tmp_path / "locations.csv"
    snapshot.write_text("location_code,address,latitude,longitude,location_type,coordinate_source,source\n"
                        "TEST-PLACE,1 Test Lane,21.37,-157.90,residential,safe_waters_dashboard,test\n",
                        encoding="utf-8")
    assert upsert_locations(conn, snapshot) == 1
    document = conn.execute("INSERT INTO documents (doc_code, title, url) VALUES ('DOC-9999', 'T', 'https://e.org') "
                            "RETURNING id").fetchone()
    assert document is not None
    page = conn.execute("INSERT INTO pages (document_id, page_number, text) VALUES (%s, 1, 'p') RETURNING id",
                        (document[0],)).fetchone()
    assert page is not None
    conn.execute("INSERT INTO samples (sample_code, sample_type, location_status, location_note) "
                 "VALUES ('TEST-SAMPLE', 'trip_blank', 'other', 'pending')")

    upsert_samples(conn, [Placement("TEST-SAMPLE", "TEST-PLACE", int(page[0]), "located", None, "normal", None),
                          Placement("TEST-NEW", "TEST-PLACE", int(page[0]), "located", None, "normal", None)])

    row = conn.execute("SELECT s.sample_type, l.location_code, s.location_status, s.location_note, s.location_page_id "
                       "FROM samples s JOIN locations l ON l.id = s.location_id WHERE s.sample_code = 'TEST-SAMPLE'"
                       ).fetchone()
    assert row == ("trip_blank", "TEST-PLACE", "located", None, int(page[0]))
    # DOC-0005 places a new sample but doesn't date it: the date comes from its lab report (D-105).
    new = conn.execute("SELECT collected_on FROM samples WHERE sample_code = 'TEST-NEW'").fetchone()
    assert new == (None,)
