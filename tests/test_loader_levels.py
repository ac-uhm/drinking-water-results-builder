"""Loading DOC-0005's printed screening levels (D-140, D-142, D-143), then comparing C22A016 with them (R11, R15).
Rolled back; needs DOC-0005's pages loaded."""

from decimal import Decimal

import psycopg

from app.dataset import run_dataset_rows
from loader.levels import WAITING_FOR_REVIEWER, apply, plan
from tests.test_dataset import approved_run


def test_doc_0005_levels_are_read_from_every_page_and_agree(loaded_db: psycopg.Connection) -> None:
    planned = plan(loaded_db)
    assert planned.conflicts == [] and planned.skipped_pages == []
    by_name = {level.analyte_printed: (level.value, level.basis, page) for _, _, page, level in planned.rows}
    assert by_name["Total Organic Carbon"] == (Decimal(2000), "ISP", 1)
    assert by_name["Benzene"] == (Decimal(5), "MCL", 2)
    assert by_name["Vinyl chloride"] == (Decimal(2), "MCL", 2)
    # Near matches are left out until the reviewer confirms them (D-143); "--" rows have no level to load.
    assert set(WAITING_FOR_REVIEWER) - {"m,p-Xylene"} <= set(planned.unmatched)
    assert "1,1,1-Trichloroethane" not in by_name and "o-Xylene" not in by_name


def test_loading_twice_adds_nothing_the_second_time(loaded_db: psycopg.Connection) -> None:
    apply(loaded_db, plan(loaded_db))
    assert apply(loaded_db, plan(loaded_db)) == 0
    row = loaded_db.execute("SELECT l.value, l.unit, l.basis FROM printed_levels l JOIN analytes a ON a.id = l.analyte_id "
                            "WHERE a.standard_name = 'Total Organic Carbon'").fetchone()
    assert row == (Decimal(2000), "ppb", "ISP")


def test_c22a016_is_compared_with_the_loaded_levels(loaded_db: psycopg.Connection) -> None:
    """D-079: IT02's TOC (2.28 mg/L, 2,280 ppb) is above the 2,000 ppb ISP; the VOC non-detects never exceed, and their
    reported limits (0.5 to 5 ug/L) are not above their MCLs."""
    apply(loaded_db, plan(loaded_db))
    rows = run_dataset_rows(loaded_db, approved_run(loaded_db), "approved")
    toc = {r.sample_id: r.exceeds_any_level for r in rows if r.analyte == "Total Organic Carbon"}
    assert toc == {"220113-I1-IT01": "no", "220113-I1-IT02": "yes"}
    benzene = [r for r in rows if r.analyte == "Benzene"]
    assert {(r.exceeds_any_level, r.limit_above_any_level) for r in benzene} == {("no", "no")}
    assert all(c.level.source.doc_code == "DOC-0005" for r in benzene for c in r.comparisons)
    assert {r.exceeds_any_level for r in rows if r.analyte == "1,1,1-Trichloroethane"} == {None}  # "--" in DOC-0005
