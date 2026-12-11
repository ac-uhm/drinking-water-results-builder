"""Queries the app runs against its database, one function each, with %s parameters only."""

from dataclasses import dataclass
from typing import Any

import psycopg

# The order of a batch's documents on its pages: lab reports first, then validation and review.
ROLE_ORDER = ["lab_report", "validation_report", "review_report", "validated_table", "other_copy"]


@dataclass(frozen=True)
class BatchDocument:
    doc_code: str
    title: str
    url: str
    role: str
    page_count: int


@dataclass(frozen=True)
class StoredPage:
    page_number: int
    width: float | None
    height: float | None
    has_text: bool | None
    words: list[list[Any]]
    has_image: bool


def batch_documents(conn: psycopg.Connection, batch_code: str) -> list[BatchDocument]:
    """The documents read for a batch, lab reports first, leaving out copies of other documents."""
    rows = conn.execute(
        """
        SELECT d.doc_code, d.title, d.url, bd.role, coalesce(d.page_count, 0)
        FROM batch_documents bd
        JOIN batches b ON b.id = bd.batch_id
        JOIN documents d ON d.id = bd.document_id
        WHERE b.batch_code = %s AND d.duplicate_of IS NULL
        ORDER BY array_position(%s::text[], bd.role), d.doc_code
        """,
        (batch_code, ROLE_ORDER),
    ).fetchall()
    return [BatchDocument(str(code), str(title), str(url), str(role), int(count))
            for code, title, url, role, count in rows]


def document_page(conn: psycopg.Connection, doc_code: str, page_number: int) -> StoredPage | None:
    """One page's size, words and whether it has a full image, or None if the page isn't stored."""
    row = conn.execute(
        """
        SELECT p.page_number, p.width, p.height, p.has_text, coalesce(p.words, '[]'::jsonb),
               EXISTS (SELECT 1 FROM page_images i WHERE i.page_id = p.id AND i.kind = 'page')
        FROM pages p JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND p.page_number = %s
        """,
        (doc_code, page_number),
    ).fetchone()
    if row is None:
        return None
    number, width, height, has_text, words, has_image = row
    return StoredPage(int(number), width, height, has_text, list(words), bool(has_image))


def first_page_containing(conn: psycopg.Connection, doc_code: str, phrase: str) -> int | None:
    """The first page of a document whose text contains a phrase."""
    row = conn.execute(
        """
        SELECT min(p.page_number) FROM pages p JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND strpos(p.text, %s) > 0
        """,
        (doc_code, phrase),
    ).fetchone()
    return None if row is None or row[0] is None else int(row[0])


def page_image(conn: psycopg.Connection, doc_code: str, page_number: int, kind: str) -> bytes | None:
    """The JPEG of one page (kind "page" or "thumbnail"), or None if there is none."""
    row = conn.execute(
        """
        SELECT i.data FROM page_images i
        JOIN pages p ON p.id = i.page_id JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND p.page_number = %s AND i.kind = %s
        """,
        (doc_code, page_number, kind),
    ).fetchone()
    return None if row is None else bytes(row[0])


def review_progress(conn: psycopg.Connection, batch_id: int) -> list[tuple[int, str, int, int]]:
    """Each run of a batch, oldest first: (run id, status, review items, decided items), including runs with none."""
    rows = conn.execute(
        """
        SELECT runs.id, runs.status, count(review_items.id), count(decisions.id)
        FROM runs
        LEFT JOIN review_items ON review_items.run_id = runs.id
        LEFT JOIN decisions ON decisions.review_item_id = review_items.id
        WHERE runs.batch_id = %s
        GROUP BY runs.id
        ORDER BY runs.started_at, runs.id
        """,
        (batch_id,),
    ).fetchall()
    return [(int(run_id), str(status), int(items), int(decided)) for run_id, status, items, decided in rows]
