"""Writes documents, pages, batches and page images as the owner role.

Every write is an upsert on the table's natural key, so a row already there (such as one the seed
added, which results and review items point to) keeps its id and is updated in place. Running the
load again changes nothing that is already right.
"""

import json

import psycopg

from loader.catalog import BatchLink, CatalogRow
from loader.pdf import PageImage, PageLayout


def _one_id(conn: psycopg.Connection, sql: str, values: tuple[object, ...]) -> int:
    row = conn.execute(sql, values).fetchone()
    assert row is not None
    return int(row[0])


def upsert_document(conn: psycopg.Connection, row: CatalogRow, sha256: str | None, page_count: int) -> int:
    """The document's catalog details. A copy's link to its original is set by link_copies."""
    return _one_id(
        conn,
        """
        INSERT INTO documents (doc_code, title, url, catalog_group, doc_type, stage, date_as_listed, sha256, page_count)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (doc_code) DO UPDATE SET
            title = EXCLUDED.title, url = EXCLUDED.url, catalog_group = EXCLUDED.catalog_group,
            doc_type = EXCLUDED.doc_type, stage = EXCLUDED.stage, date_as_listed = EXCLUDED.date_as_listed,
            sha256 = EXCLUDED.sha256, page_count = EXCLUDED.page_count
        RETURNING id
        """,
        (row.doc_id, row.title, row.url, row.group, row.doc_type, row.stage, row.date_as_listed, sha256, page_count),
    )


def link_copies(conn: psycopg.Connection, rows: list[CatalogRow]) -> None:
    for row in rows:
        if row.duplicate_of:
            conn.execute(
                "UPDATE documents SET duplicate_of = (SELECT id FROM documents WHERE doc_code = %s) WHERE doc_code = %s",
                (row.duplicate_of, row.doc_id),
            )


def upsert_pages(conn: psycopg.Connection, document_id: int, pages: list[PageLayout]) -> dict[int, int]:
    """Each page's text, size and words, sent in one batch. Returns page ids by page number."""
    if not pages:
        return {}
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO pages (document_id, page_number, text, width, height, has_text, words)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (document_id, page_number) DO UPDATE SET
                text = EXCLUDED.text, width = EXCLUDED.width, height = EXCLUDED.height,
                has_text = EXCLUDED.has_text, words = EXCLUDED.words
            RETURNING page_number, id
            """,
            [(document_id, page.number, page.text, page.width, page.height, page.has_text,
              json.dumps(page.words, ensure_ascii=False)) for page in pages],
            returning=True,
        )
        ids = {}
        for _ in cur.results():
            row = cur.fetchone()
            assert row is not None
            ids[int(row[0])] = int(row[1])
    return ids


def upsert_batch_links(conn: psycopg.Connection, links: list[BatchLink]) -> None:
    """Batches and their documents. A lab name already there is kept: it was read from a cited page (D-086)."""
    for link in links:
        batch_id = _one_id(
            conn,
            """
            INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES (%s, NULL, %s, %s)
            ON CONFLICT (batch_code) DO UPDATE SET agency = EXCLUDED.agency, flushing_stage = EXCLUDED.flushing_stage
            RETURNING id
            """,
            (link.batch_code, link.agency, link.flushing_stage),
        )
        conn.execute(
            """
            INSERT INTO batch_documents (batch_id, document_id, role)
            SELECT %s, id, %s FROM documents WHERE doc_code = %s
            ON CONFLICT (batch_id, document_id) DO UPDATE SET role = EXCLUDED.role
            """,
            (batch_id, link.role, link.doc_id),
        )


def upsert_image(conn: psycopg.Connection, page_id: int, kind: str, image: PageImage) -> None:
    conn.execute(
        """
        INSERT INTO page_images (page_id, kind, media_type, width, height, data)
        VALUES (%s, %s, 'image/jpeg', %s, %s, %s)
        ON CONFLICT (page_id, kind) DO UPDATE SET
            width = EXCLUDED.width, height = EXCLUDED.height, data = EXCLUDED.data
        """,
        (page_id, kind, image.width, image.height, image.jpeg),
    )


def delete_page_images(conn: psycopg.Connection, document_id: int) -> None:
    """Remove a document's full page images, keeping its thumbnails."""
    conn.execute(
        "DELETE FROM page_images WHERE kind = 'page' AND page_id IN (SELECT id FROM pages WHERE document_id = %s)",
        (document_id,),
    )


def loaded_hash(conn: psycopg.Connection, doc_code: str) -> tuple[str | None, int | None] | None:
    """The hash and page count stored for a document, or None if it has no row yet."""
    row = conn.execute("SELECT sha256, page_count FROM documents WHERE doc_code = %s", (doc_code,)).fetchone()
    return None if row is None else (row[0], row[1])
