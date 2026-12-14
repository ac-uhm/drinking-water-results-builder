"""What the document page shows for a page, from saved DOC-0041 word positions. No database."""

import json
from pathlib import Path

from app.document_view import (
    document_context,
    rows_on_page,
    selected_row,
    start_heading,
    tab_label,
)
from db.queries import BatchDocument, StoredPage

FIXTURES = Path(__file__).parent / "fixtures"
LEVEL_2 = BatchDocument("DOC-0041", "Laboratory Report, SDG C22A016, Level 2, Revision 2",
                        "https://example.org/lib?ID=2956", "lab_report", 48)
VALIDATION = BatchDocument("DOC-0077", "Data Validation Report, Level S2AVEM, SDG C22A016",
                           "https://example.org/lib?ID=2992", "validation_report", 4)


def stored(number: int, has_image: bool = True) -> StoredPage:
    words = json.loads((FIXTURES / f"doc_0041_p{number}_words.json").read_text(encoding="utf-8"))
    return StoredPage(number, 612.0, 792.0, True, words, has_image)


def test_tabs_name_the_role_and_a_lab_reports_level() -> None:
    assert tab_label(LEVEL_2) == "Lab report (Level 2)"
    assert tab_label(VALIDATION) == "Validation report"  # "Level S2AVEM" is a validation level, not a package level


def test_a_read_lab_report_opens_at_its_results_and_other_documents_at_page_1() -> None:
    assert start_heading("C22A016", LEVEL_2) == "ORGANIC ANALYSIS"
    assert start_heading("C22A016", VALIDATION) is None
    assert start_heading("810-12264-1", LEVEL_2) is None


def test_only_batches_with_a_reader_get_rows() -> None:
    assert len(rows_on_page("C22A016", stored(4))) == 22
    assert rows_on_page("810-12264-1", stored(4)) == []
    assert rows_on_page("C22A016", stored(35)) == []  # the limits page is not a results page


def test_a_results_page_shows_its_rows_with_numbered_boxes_in_percent_of_the_page() -> None:
    page = stored(4)
    context = document_context("C22A016", [LEVEL_2, VALIDATION], LEVEL_2, page, rows_on_page("C22A016", page))
    rows = context["rows"]
    assert isinstance(rows, list) and len(rows) == 22
    first, second = rows[0], rows[1]
    assert (first.n, first.side, first.analyte, first.read_as) == (1, "", "Vinyl chloride", "Not detected (U) at 1.00 µg/L")
    # Not "rt": Review's rows table owns that class (width 100%), which stretched every even badge across its row
    assert second.side == "nb-right"
    assert 3 < first.x < 6 and 30 < first.y < 34 and 85 < first.w < 95  # the board draws this row at 4.4, 32.6, 86.1
    assert (context["section"], context["heading"]) == ("EPA 524.2", "Results for 220113-I1-HT01")
    assert context["row_count"] == "22 rows read from this page"
    assert context["pdf_url"] == "https://example.org/lib?ID=2956#page=4"
    assert context["img_url"] == "/documents/DOC-0041/pages/4.jpg"
    assert context["prev_href"] == "/batches/C22A016/documents/DOC-0041?page=3"
    assert [tab["selected"] for tab in context["tabs"]] == [True, False]


def test_a_page_with_no_picture_links_to_the_pdf_instead() -> None:
    page = stored(35, has_image=False)
    context = document_context("C22A016", [LEVEL_2], LEVEL_2, page, [])
    assert context["img_url"] is None
    assert context["is_empty"] is True
    assert context["heading"] == "p. 35"


def test_a_row_named_by_its_sample_and_analyte_is_selected() -> None:
    rows = rows_on_page("C22A016", stored(4))
    assert selected_row(rows, "220113-I1-HT01", "Vinyl chloride") == 1
    assert selected_row(rows, "220113-I1-HT01", "Toluene") == 12
    assert selected_row(rows, "220113-I1-HT02", "Toluene") is None
    assert selected_row(rows, "", "") is None
