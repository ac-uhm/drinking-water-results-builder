"""Tests for db/queries.py against the database in .env. Every test is rolled back."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import load_dotenv

from db.queries import review_progress

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set")


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    with (
        psycopg.connect(os.environ["DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def insert_id(conn: psycopg.Connection, sql: str, values: tuple[object, ...]) -> int:
    row = conn.execute(sql, values).fetchone()
    assert row is not None
    return int(row[0])


def test_review_progress_counts_items_answered_once_however_often_including_a_run_with_none(conn: psycopg.Connection) -> None:
    batch = insert_id(
        conn, "INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES (%s, %s, %s, %s) RETURNING id",
        ("TEST-BATCH", "Test lab", "Navy", 4))
    reviewer = insert_id(conn, "INSERT INTO users (name, role) VALUES (%s, %s) RETURNING id",
                         ("Test reviewer", "reviewer"))
    document = insert_id(conn, "INSERT INTO documents (doc_code, title, url) VALUES (%s, %s, %s) RETURNING id",
                         ("DOC-9999", "Test report", "https://example.org/test.pdf"))
    page = insert_id(conn, "INSERT INTO pages (document_id, page_number, text) VALUES (%s, %s, %s) RETURNING id",
                     (document, 1, "Test page"))
    run_with_items = insert_id(conn, "INSERT INTO runs (batch_id, model) VALUES (%s, %s) RETURNING id",
                               (batch, "test model"))
    run_without_items = insert_id(conn, "INSERT INTO runs (batch_id, model) VALUES (%s, %s) RETURNING id",
                                  (batch, "test model"))
    items = [
        insert_id(conn, "INSERT INTO review_items (run_id, kind, page_id, description) "
                        "VALUES (%s, %s, %s, %s) RETURNING id",
                  (run_with_items, "fact", page, f"Check {n}"))
        for n in range(3)
    ]
    for choice in ("confirm", "cant_tell", "confirm"):  # a changed answer is still one answered item
        conn.execute("INSERT INTO decisions (review_item_id, decided_by, choice) VALUES (%s, %s, %s)",
                     (items[0], reviewer, choice))
    conn.execute("INSERT INTO runs (batch_id, model, practice_of_run_id) VALUES (%s, %s, %s)",
                 (batch, "test model", run_with_items))  # a practice run isn't counted

    assert review_progress(conn, batch) == [
        (run_with_items, "draft", 3, 1),
        (run_without_items, "draft", 0, 0),
    ]
