"""The document page and page pictures, served from the database in .env once C22A016's documents are loaded."""

import os
import re

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from app.main import app

load_dotenv()


def loaded() -> bool:
    url = os.getenv("DATABASE_URL")
    if not url:
        return False
    try:
        with psycopg.connect(url) as conn:
            row = conn.execute("SELECT count(*) FROM page_images i JOIN pages p ON p.id = i.page_id "
                               "JOIN documents d ON d.id = p.document_id WHERE d.doc_code = 'DOC-0041'").fetchone()
    except psycopg.Error:
        return False
    return row is not None and row[0] > 0


pytestmark = pytest.mark.skipif(not loaded(), reason="C22A016's documents are not loaded in DATABASE_URL")
client = TestClient(app)


def test_the_lab_report_opens_at_the_first_results_page_with_its_rows() -> None:
    response = client.get("/batches/C22A016/documents/DOC-0041")
    assert response.status_code == 200
    page = response.text
    assert "Results for 220113-I1-HT01" in page
    assert "22 rows read from this page" in page
    assert "Not detected (U) at 1.00 µg/L" in page
    assert 'src="/documents/DOC-0041/pages/4.jpg"' in page
    assert "#page=4" in page  # every value's page links to the public PDF at that page
    assert "Validation report" in page and "Data review report" in page


def test_the_toc_page_and_a_page_with_no_rows() -> None:
    toc = client.get("/batches/C22A016/documents/DOC-0041?page=38")
    assert "TOC result for 220113-I1-IT01" in toc.text and "1.88 mg/L" in toc.text
    narrative = client.get("/batches/C22A016/documents/DOC-0041?page=2")
    assert "No rows are read from this page." in narrative.text


def test_a_page_picture_is_a_jpeg_and_missing_ones_are_not_found() -> None:
    picture = client.get("/documents/DOC-0041/pages/4.jpg")
    assert picture.status_code == 200
    assert picture.headers["content-type"] == "image/jpeg"
    assert picture.content[:2] == b"\xff\xd8"
    assert client.get("/documents/DOC-0013/pages/1.jpg").status_code == 404  # not one of the pages the app shows


def test_a_document_outside_the_batch_or_a_page_outside_the_document_is_not_found() -> None:
    assert client.get("/batches/C22A016/documents/DOC-0005").status_code == 404
    assert client.get("/batches/C22A016/documents/DOC-0041?page=99").status_code == 404


def test_rows_find_their_boxes_on_click_never_on_hover() -> None:
    """D-159: the page moves on click or Enter only, with a hint above the table; the clicked box pulses green."""
    page = client.get("/batches/C22A016/documents/DOC-0041?page=4").text
    assert "Select a row to find it on the page" in page and 'class="nm pick"' in page
    assert "mouseenter" not in page and "mouseleave" not in page
    assert 'row.addEventListener("click"' in page and 'e.key === "Enter"' in page
    assert 'data-tip="Select to find it on the page"' in page  # a hover label nudges to the rows, too
    assert 'class="nb nb-right"' in page and 'class="nb rt"' not in page  # even badges stay badge-sized


def test_a_link_that_names_a_row_opens_with_it_found() -> None:
    page = client.get("/batches/C22A016/documents/DOC-0041",
                      params={"page": 4, "sample": "220113-I1-HT01", "analyte": "Toluene"}).text
    assert re.search(r'class="nm pick" data-selected="\d+"', page)
    toluene = re.search(r'<tr data-n="(\d+)"[^>]*><td><span class="nb">\d+</span></td><td>Toluene</td>', page)
    assert toluene and f'data-selected="{toluene.group(1)}"' in page
    other = client.get("/batches/C22A016/documents/DOC-0041",
                       params={"page": 4, "sample": "220113-I1-HT02", "analyte": "Toluene"}).text
    assert 'data-selected="' not in other  # that sample's row isn't on this page
