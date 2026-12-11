"""The loader's writes against the database in .env, as the owner role. Every test is rolled back."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import load_dotenv

from loader.catalog import BatchLink, CatalogRow
from loader.pdf import PageImage, PageLayout
from loader.store import (
    delete_page_images,
    link_copies,
    loaded_hash,
    upsert_batch_links,
    upsert_document,
    upsert_image,
    upsert_pages,
)

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set")


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    with (
        psycopg.connect(os.environ["DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def catalog_row(doc_id: str, duplicate_of: str | None = None) -> CatalogRow:
    return CatalogRow(doc_id=doc_id, group="navy_lab_collection", title="Test report", url="https://example.org/t.pdf",
                      paths=("raw/t.pdf",), doc_type="lab_report", date_as_listed="2022-02", zones=("I1",),
                      phase="emergency_response", stage="stage_4", sdg="TEST-BATCH", duplicate_of=duplicate_of,
                      status="done", sha256="a" * 64)


def layout(number: int, text: str) -> PageLayout:
    return PageLayout(number=number, width=612.0, height=792.0, text=text,
                      words=[(72.0, 90.0, 120.0, 102.0, text, 0, 0)])


def test_a_page_already_there_keeps_its_id_and_gets_the_full_text(conn: psycopg.Connection) -> None:
    document = upsert_document(conn, catalog_row("DOC-9999"), "a" * 64, 2)
    row = conn.execute("INSERT INTO pages (document_id, page_number, text) VALUES (%s, 1, 'excerpt') RETURNING id",
                       (document,)).fetchone()
    assert row is not None
    seeded_page = int(row[0])

    ids = upsert_pages(conn, document, [layout(1, "full text"), layout(2, "second")])

    assert ids[1] == seeded_page
    stored = conn.execute("SELECT text, has_text, words -> 0 ->> 4 FROM pages WHERE id = %s", (seeded_page,)).fetchone()
    assert stored == ("full text", True, "full text")
    assert upsert_document(conn, catalog_row("DOC-9999"), "a" * 64, 2) == document  # the document keeps its id too
    assert loaded_hash(conn, "DOC-9999") == ("a" * 64, 2)


def test_a_batch_keeps_a_lab_name_read_from_a_page(conn: psycopg.Connection) -> None:
    conn.execute("INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES ('TEST-BATCH', 'Cited lab', 'Navy', 4)")
    upsert_document(conn, catalog_row("DOC-9999"), None, 1)
    upsert_batch_links(conn, [BatchLink("TEST-BATCH", "Navy", 4, "DOC-9999", "lab_report")])
    upsert_batch_links(conn, [BatchLink("NEW-BATCH", "DOH", 4, "DOC-9999", "validation_report")])
    rows = conn.execute("SELECT b.batch_code, b.lab, bd.role FROM batch_documents bd JOIN batches b ON b.id = bd.batch_id "
                        "JOIN documents d ON d.id = bd.document_id WHERE d.doc_code = 'DOC-9999' ORDER BY 1").fetchall()
    assert rows == [("NEW-BATCH", None, "validation_report"), ("TEST-BATCH", "Cited lab", "lab_report")]


def test_a_copy_points_to_its_original_and_images_replace_in_place(conn: psycopg.Connection) -> None:
    original = upsert_document(conn, catalog_row("DOC-9998"), None, 1)
    upsert_document(conn, catalog_row("DOC-9999", duplicate_of="DOC-9998"), None, 1)
    link_copies(conn, [catalog_row("DOC-9999", duplicate_of="DOC-9998")])
    row = conn.execute("SELECT duplicate_of FROM documents WHERE doc_code = 'DOC-9999'").fetchone()
    assert row == (original,)

    page = upsert_pages(conn, original, [layout(1, "Cover")])[1]
    upsert_image(conn, page, "thumbnail", PageImage(182, 236, b"\xff\xd8first"))
    upsert_image(conn, page, "thumbnail", PageImage(182, 236, b"\xff\xd8second"))
    images = conn.execute("SELECT kind, data FROM page_images WHERE page_id = %s", (page,)).fetchall()
    assert images == [("thumbnail", b"\xff\xd8second")]

    # A document taken off the page-image list loses its full pages but keeps its thumbnails.
    upsert_image(conn, page, "page", PageImage(1100, 1424, b"\xff\xd8full"))
    delete_page_images(conn, original)
    kinds = conn.execute("SELECT kind FROM page_images WHERE page_id = %s", (page,)).fetchall()
    assert kinds == [("thumbnail",)]
