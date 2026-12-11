"""The PHILIS reader, on word positions saved from DOC-0041 (C22A016's Level 2 report, Revision 2).

The last test reads the whole report from the database when it has been loaded: 330 VOC rows on
pp. 4-18 (22 VOCs for each of 15 samples, all U), 2 TOC rows on pp. 38-39, and the limits on p. 35.
"""

import json
import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

from app.readers import LayoutError, Word, as_words
from app.readers.philis import page_kind, read_limits, read_results

FIXTURES = Path(__file__).parent / "fixtures"
load_dotenv()


def page(number: int) -> list[Word]:
    return as_words(json.loads((FIXTURES / f"doc_0041_p{number}_words.json").read_text(encoding="utf-8")))


def test_p4_is_one_samples_22_vocs_all_non_detect() -> None:
    rows = read_results(page(4))
    assert len(rows) == 22
    first, last = rows[0], rows[-1]
    assert (first.sample_code, first.lab_sample_id, first.method_printed) == ("220113-I1-HT01", "C22A016-01", "EPA 524.2")
    assert (first.cas_printed, first.analyte_printed, first.value_printed, first.unit) == (
        "75-01-4", "Vinyl chloride", "1.00", "ug/L")
    assert (first.dilution_printed, first.qualifier_printed, first.sampled_printed) == ("1", "U", "01/13/22")
    assert (last.cas_printed, last.analyte_printed, last.value_printed) == ("120-82-1", "1,2,4-Trichlorobenzene", "0.500")
    assert all(row.qualifier_printed == "U" for row in rows)
    assert next(row for row in rows if row.analyte_printed == "m,p-Xylenes").cas_printed == "179601-23-1"


def test_each_row_has_a_box_around_its_printed_line() -> None:
    first = read_results(page(4))[0]
    x0, y0, x1, y1 = first.box
    assert x0 < 41 and x1 > 550  # from the CAS number to the qualifier
    assert 255 < y0 < y1 < 270


@pytest.mark.parametrize(("number", "sample", "value"), [(38, "220113-I1-IT01", "1.88"), (39, "220113-I1-IT02", "2.28")])
def test_the_toc_pages_have_one_row_with_no_lab_qualifier(number: int, sample: str, value: str) -> None:
    [row] = read_results(page(number))
    assert (row.sample_code, row.analyte_printed, row.value_printed, row.unit) == (
        sample, "Total Organic Carbon", value, "mg/L")
    assert (row.cas_printed, row.method_printed, row.qualifier_printed) == ("NA", "TOC by 415.3", "")


def test_p35_has_every_vocs_mdl_and_mrl() -> None:
    rows = read_limits(page(35))
    assert len(rows) == 23  # the 22 VOCs and Xylenes (total)
    vinyl = rows[0]
    assert (vinyl.method_printed, vinyl.analyte_printed, vinyl.mdl_printed, vinyl.mrl_printed, vinyl.unit) == (
        "EPA 524.2", "Vinyl chloride", "0.611", "1.00", "ug/L")
    assert {row.analyte_printed for row in rows} >= {row.analyte_printed for row in read_results(page(4))}


def test_other_pages_are_not_read() -> None:
    assert page_kind(page(35)) == "limits"
    with pytest.raises(LayoutError):
        read_results(page(35))
    with pytest.raises(LayoutError):
        read_limits(page(4))


def test_the_whole_report_when_loaded() -> None:
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url) as conn:
        stored = conn.execute("SELECT p.page_number, p.words FROM pages p JOIN documents d ON d.id = p.document_id "
                              "WHERE d.doc_code = 'DOC-0041' AND p.words IS NOT NULL ORDER BY p.page_number").fetchall()
    if len(stored) < 48:
        pytest.skip("DOC-0041 has not been loaded")
    by_page = {number: as_words(words) for number, words in stored}
    voc = [row for number in range(4, 19) for row in read_results(by_page[number])]
    assert len(voc) == 330
    assert len({row.sample_code for row in voc}) == 15
    assert all(row.qualifier_printed == "U" and row.cas_printed for row in voc)
    assert [row.value_printed for number in (38, 39) for row in read_results(by_page[number])] == ["1.88", "2.28"]
    assert len(read_limits(by_page[35])) == 23
