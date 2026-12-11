"""C22A016's rule-read rows with their limits, and the analytes and samples they need."""

import os
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from dotenv import load_dotenv

from app.batch_rows import collected_on, limits_for, read_batch_rows
from app.readers.philis import LimitRow, ResultRow
from loader.batch_entities import load_batch_entities

load_dotenv()

TOC = ResultRow("220113-I1-IT01", "C22A016-06", "TOC by 415.3", "NA", "Total Organic Carbon", "1.88", "mg/L", "1", "",
                (0, 0, 1, 1), "01/13/22")
VINYL = ResultRow("220113-I1-HT01", "C22A016-01", "EPA 524.2", "75-01-4", "Vinyl chloride", "1.00", "ug/L", "1", "U",
                  (0, 0, 1, 1), "01/13/22")
PRINTED = {("EPA 524.2", "Vinyl chloride"): LimitRow("EPA 524.2", "Vinyl chloride", "0.611", "1.00", "ug/L", (0, 0, 1, 1)),
           ("TOC by 415.3", "Total Organic Carbon"): LimitRow("TOC by 415.3", "Total Organic Carbon", "0.200", "1.50",
                                                              "mg/L", (0, 0, 1, 1))}


def test_vocs_take_the_printed_limits_page() -> None:
    assert limits_for("C22A016", VINYL, PRINTED) == (Decimal("0.611"), Decimal("1.00"))


def test_c22a016_toc_takes_the_decided_mrl_and_no_mdl() -> None:
    # HACH 10267's floor of 1.5 mg/L (DOC-0041 p. 2, D-028); the MDL waits for round 3.
    assert limits_for("C22A016", TOC, PRINTED) == (None, Decimal("1.5"))


def test_the_sampled_date_on_a_results_page() -> None:
    assert collected_on("01/13/22") == date(2022, 1, 13)
    assert collected_on("") is None


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url) as conn, conn.transaction(force_rollback=True):
        if not read_batch_rows(conn, "C22A016"):
            pytest.skip("DOC-0041 is not loaded")
        yield conn


def test_c22a016_reads_332_rows_with_their_pages_and_limits(conn: psycopg.Connection) -> None:
    rows = read_batch_rows(conn, "C22A016")
    assert len(rows) == 332
    vinyl = rows[0]
    assert (vinyl.page_number, vinyl.row.analyte_printed, vinyl.mdl, vinyl.mrl) == (
        4, "Vinyl chloride", Decimal("0.611"), Decimal("1.00"))
    assert [(r.page_number, r.mrl) for r in rows if r.row.analyte_printed == "Total Organic Carbon"] == [
        (38, Decimal("1.5")), (39, Decimal("1.5"))]


def test_the_batch_gets_its_analytes_and_jt01_without_a_type(conn: psycopg.Connection) -> None:
    load_batch_entities(conn)
    vinyl = conn.execute("SELECT cas_number FROM analytes WHERE standard_name = 'Vinyl chloride'").fetchone()
    assert vinyl == ("75-01-4",)
    jt01 = conn.execute("SELECT sample_type, location_status, collected_on FROM samples "
                        "WHERE sample_code = '220113-I1-JT01'").fetchone()
    assert jt01 == (None, "not_in_navy_results_table", date(2022, 1, 13))
    missing = conn.execute(
        "SELECT count(*) FROM (SELECT DISTINCT unnest(%s::text[]) AS code) c "
        "WHERE NOT EXISTS (SELECT 1 FROM samples s WHERE s.sample_code = c.code)",
        ([r.row.sample_code for r in read_batch_rows(conn, "C22A016")],)).fetchone()
    assert missing == (0,)
