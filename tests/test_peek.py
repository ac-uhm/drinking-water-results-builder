"""The peek pop-up (D-156): the boxes it places from a page's stored words, and the route that serves the page with
the value's line boxed. Uses the database in .env with C22A016's documents loaded; every test is rolled back."""

import re
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app, connection
from app.peek import Box, Find, ask_from, boxes_for, crop, peek_url
from db import queries


@pytest.fixture
def client(loaded_db: psycopg.Connection) -> Iterator[TestClient]:
    app.dependency_overrides[connection] = lambda: loaded_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def page(conn: psycopg.Connection, doc: str, number: int) -> queries.StoredPage:
    stored = queries.document_page(conn, doc, number)
    assert stored is not None
    return stored


# ---------- Without the database ----------

def test_the_address_reads_back_what_it_writes() -> None:
    find = Find(sample="220113-I1-IT02", analyte="Total Organic Carbon", terms=("a", "b"), across=True)
    url = peek_url("DOC-0041", 39, "C22A016", find, "Total Organic Carbon, TOC by 415.3")
    assert url.startswith("/peek/DOC-0041/39?batch=C22A016&sample=220113-I1-IT02")
    query = dict[str, list[str]]()
    for pair in url.split("?", 1)[1].split("&"):
        key, value = pair.split("=", 1)
        query.setdefault(key, []).append(value.replace("+", " ").replace("%2C", ","))
    assert ask_from(query) == ("C22A016", find, "Total Organic Carbon, TOC by 415.3")


def test_a_wide_page_is_cropped_around_its_boxes_and_a_tall_one_shows_its_width() -> None:
    """The pop-up never scrolls sideways: a tall page fits its width; a wide table shows the 60% around the boxes."""
    tall = queries.StoredPage(1, 612.0, 792.0, True, [], True)
    wide = queries.StoredPage(1, 1224.0, 792.0, True, [], True)
    column = [Box(42.0, 30.0, 5.0, 2.0), Box(41.0, 36.0, 6.0, 2.0)]
    assert crop(tall, column) == (0.0, 100.0)
    assert crop(wide, column) == (14.0, 60.0)  # centred on the sample's column
    assert crop(wide, [Box(15.0, 50.0, 12.0, 1.0)]) == (0.0, 60.0)  # a level row near the left edge
    assert crop(wide, []) == (0.0, 100.0)


# ---------- Boxes placed from the stored words ----------

def test_a_results_row_and_a_limits_row_are_boxed_as_the_reader_finds_them(loaded_db: psycopg.Connection) -> None:
    [row] = boxes_for("C22A016", page(loaded_db, "DOC-0041", 4), Find(sample="220113-I1-HT01", analyte="Toluene"))
    assert 3 < row.x < 6 and 85 < row.w < 95  # the whole table's width, as on the document page
    assert boxes_for("C22A016", page(loaded_db, "DOC-0041", 4), Find(sample="220113-I1-HT02", analyte="Toluene")) == []
    limits = next(n for n in range(30, 40) if boxes_for("C22A016", page(loaded_db, "DOC-0041", n),
                                                        Find(method="EPA 524.2", analyte="Toluene")))
    assert len(boxes_for("C22A016", page(loaded_db, "DOC-0041", limits),
                         Find(method="EPA 524.2", analyte="Toluene"))) == 1


def test_doc_0005s_level_row_is_boxed_only_where_it_prints_that_name(loaded_db: psycopg.Connection) -> None:
    p2 = page(loaded_db, "DOC-0005", 2)
    [toluene] = boxes_for("C22A016", p2, Find(level="Toluene"))
    assert toluene.x < 20 and toluene.w < 30  # the name, level and basis cells, not the sample columns
    assert len(boxes_for("C22A016", p2, Find(level="Ethylbenzene"))) == 1
    assert boxes_for("C22A016", p2, Find(level="Ethyl benzene")) == []  # C22A016's name is not printed here
    assert len(boxes_for("C22A016", page(loaded_db, "DOC-0005", 1), Find(level="1,1,1-Trichloroethane"))) == 1


def test_terms_box_the_lines_that_print_them_as_whole_words(loaded_db: psycopg.Connection) -> None:
    p3 = page(loaded_db, "DOC-0077", 3)
    assert len(boxes_for("C22A016", p3, Find(terms=("220113-I1-HT02",)))) == 1
    assert boxes_for("C22A016", p3, Find(terms=("220113-I1-HT0",))) == []  # part of a sample ID is not a match
    narrative = page(loaded_db, "DOC-0041", 2)
    assert len(boxes_for("C22A016", narrative, Find(terms=("1.5 mg/L",)))) == 1  # never "15.0 mg/L"
    assert len(boxes_for("C22A016", narrative, Find(terms=("HACH Method 10267",)))) == 3


def test_a_validators_row_runs_through_its_qualifier_and_a_trip_blank_boxes_its_sentence(
        loaded_db: psycopg.Connection) -> None:
    p2 = page(loaded_db, "DOC-0077", 2)
    [cell] = boxes_for("C22A016", p2, Find(terms=("220113-I1-IT01",)))
    [row] = boxes_for("C22A016", p2, Find(terms=("220113-I1-IT01",), across=True))
    assert row.w > 2 * cell.w and row.x + row.w > 85  # from the lab group to the reason code L
    assert abs(row.y - cell.y) < 0.5
    p3 = page(loaded_db, "DOC-0077", 3)
    [sentence] = boxes_for("C22A016", p3, Find(terms=("trip blank",), whole=True))
    [last_line] = boxes_for("C22A016", p3, Find(terms=("trip blank",)))
    assert sentence.h > 2 * last_line.h  # "Samples: 220113-I1-HT01, ... are identified as trip blank samples."


def test_an_address_printed_over_two_lines_is_boxed(loaded_db: psycopg.Connection) -> None:
    """DOC-0005 p. 1 prints "1502 Buttonwood" above "Place"; p. 8 prints "1839 Madrona Place" on one line."""
    [address] = boxes_for("C22A016", page(loaded_db, "DOC-0005", 1), Find(terms=("1502 Buttonwood Place",)))
    [line] = boxes_for("C22A016", page(loaded_db, "DOC-0005", 8), Find(terms=("1839 Madrona Place",)))
    assert address.h > 1.5 * line.h and address.w < 10  # both lines of the cell, and only the address's words
    assert boxes_for("C22A016", page(loaded_db, "DOC-0005", 1), Find(terms=("1502 Buttonwood Lane",))) == []


def test_the_fixed_methods_statement_is_boxed_as_its_heading_and_paragraph(loaded_db: psycopg.Connection) -> None:
    """D-028's p. 2: the heading, and the paragraph that says the samples were analyzed by HACH Method 10267 and that
    it is equally effective to EPA 415.3; not the closing line about how the lab performs it."""
    from app.dataset_page import METHOD_STATEMENTS

    find = Find(terms=METHOD_STATEMENTS[("C22A016", "HACH Method 10267")], whole=True)
    heading, paragraph = boxes_for("C22A016", page(loaded_db, "DOC-0041", 2), find)
    assert heading.y < paragraph.y and paragraph.h > 2 * heading.h


# ---------- The route ----------

def test_the_peek_shows_the_page_with_the_line_boxed_and_opens_the_page(client: TestClient) -> None:
    url = peek_url("DOC-0041", 38, "C22A016", Find(sample="220113-I1-IT01", analyte="Total Organic Carbon"),
                   "Total Organic Carbon, TOC by 415.3")
    response = client.get(url)
    assert response.status_code == 200
    html = response.text
    assert '<span class="peek-code">DOC-0041 p. 38</span>: Total Organic Carbon, TOC by 415.3' in html
    assert 'src="/documents/DOC-0041/pages/38.jpg"' in html and html.count('class="ann box show"') == 1
    assert ('href="/batches/C22A016/documents/DOC-0041?page=38&amp;sample=220113-I1-IT01&amp;'
            'analyte=Total+Organic+Carbon" target="_blank"') in html
    assert "Open the page" in html and "Open the PDF" not in html
    assert "can't place" not in html


def test_a_value_the_app_cant_place_shows_the_page_and_says_so(client: TestClient) -> None:
    html = client.get(peek_url("DOC-0041", 2, "C22A016", Find(terms=("not on this page",)), "x")).text
    assert 'src="/documents/DOC-0041/pages/2.jpg"' in html and 'class="ann box' not in html
    assert "The app can't place this value on the page, so nothing is boxed." in html


def test_a_document_not_read_for_the_batch_opens_its_pdf(client: TestClient, loaded_db: psycopg.Connection) -> None:
    html = client.get(peek_url("DOC-0005", 2, "C22A016", Find(level="Toluene"), "MCL 600 ppb for Toluene")).text
    url = queries.document_urls(loaded_db, ["DOC-0005"])["DOC-0005"]
    assert f'href="{url}#page=2" target="_blank"' in html and "Open the PDF" in html
    assert html.count('class="ann box show"') == 1


def test_a_page_with_no_picture_offers_the_pdf(client: TestClient, loaded_db: psycopg.Connection) -> None:
    loaded_db.execute("DELETE FROM page_images i USING pages p, documents d WHERE i.page_id = p.id "
                      "AND p.document_id = d.id AND d.doc_code = 'DOC-0005' AND p.page_number = 2")
    html = client.get(peek_url("DOC-0005", 2, "C22A016", Find(level="Toluene"), "x")).text
    assert "This page has no picture in the app." in html and "<img" not in html and "Open the PDF" in html
    assert "#page=99" in client.get("/peek/DOC-0005/99?batch=C22A016").text  # a page that isn't stored at all


def test_an_unknown_document_is_not_found_and_labels_are_escaped(client: TestClient) -> None:
    assert client.get("/peek/DOC-9999/1").status_code == 404
    html = client.get("/peek/DOC-0041/4", params={"batch": "C22A016", "label": "<script>x</script>"}).text
    assert "<script>x" not in html and "&lt;script&gt;x" in html
    assert not re.search(r'class="ann box', html)  # nothing asked, nothing boxed


def test_the_page_opens_zoomed_with_zoom_controls_and_fit_width(client: TestClient) -> None:
    """D-163: zoom out, zoom in and Fit width, each with its icon and a label; a wide table opens zoomed on its boxes
    (100% fits the pop-up's width), a tall page at its width."""
    wide = client.get(peek_url("DOC-0005", 2, "C22A016", Find(level="Toluene"), "x")).text
    for label in ("Zoom out", "Zoom in", "Fit width"):
        assert f'aria-label="{label}"' in wide
    assert 'data-zoom-start="1.6667"' in wide and 'style="width: 166.67%"' in wide
    assert '<path d="M8 11h6"></path><path d="M11 8v6"></path>' in wide  # the Zoom in icon: a magnifier with +
    assert 'draggable="false"' in wide
    tall = client.get(peek_url("DOC-0041", 4, "C22A016", Find(sample="220113-I1-HT01", analyte="Toluene"), "x")).text
    assert 'data-zoom-start="1.0"' in tall and 'style="width: 100.0%"' in tall


def test_a_page_with_no_picture_has_no_zoom(client: TestClient, loaded_db: psycopg.Connection) -> None:
    assert "Zoom in" not in client.get("/peek/DOC-0005/99?batch=C22A016").text
