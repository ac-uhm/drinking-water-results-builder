"""The app's database role can do what the app needs and is refused everything else.

Connects as the role (APP_DATABASE_URL, written by scripts/set_app_role_password.py).
Every test is rolled back, and each refused statement is undone on its own.
"""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.errors import InsufficientPrivilege

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("APP_DATABASE_URL"), reason="APP_DATABASE_URL is not set")

TABLES = [
    "users", "documents", "pages", "passages", "batches", "batch_documents", "locations", "samples",
    "analytes", "analyte_aliases", "qualifier_definitions", "screening_levels",
    "runs", "results", "run_steps", "facts", "review_items", "decisions", "page_images",
]


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    with (
        psycopg.connect(os.environ["APP_DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def first_id(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT min(id) FROM {table}").fetchone()  # table names come from this file only
    if row is None or row[0] is None:
        pytest.skip(f"no rows in {table}; load the seed data first")
    return int(row[0])


def refused(conn: psycopg.Connection, statement: str) -> bool:
    try:
        with conn.transaction():  # a savepoint, so the refusal doesn't end the test's transaction
            conn.execute(statement)
    except InsufficientPrivilege:
        return True
    return False


def test_the_role_is_not_the_owner(conn: psycopg.Connection) -> None:
    row = conn.execute("SELECT current_user").fetchone()
    assert row is not None
    assert row[0] == "results_app"


@pytest.mark.parametrize("table", TABLES)
def test_the_role_can_read_every_table(conn: psycopg.Connection, table: str) -> None:
    conn.execute(f"SELECT count(*) FROM {table}")


def test_the_role_can_start_a_run_record_a_step_and_its_usage(conn: psycopg.Connection) -> None:
    batch = first_id(conn, "batches")
    page = first_id(conn, "pages")
    row = conn.execute("INSERT INTO runs (batch_id, model) VALUES (%s, %s) RETURNING id",
                       (batch, "test model")).fetchone()
    assert row is not None
    run = int(row[0])
    conn.execute("INSERT INTO run_steps (run_id, step_number, tool_name, page_id, summary) "
                 "VALUES (%s, 1, 'read_page', %s, 'Test step')", (run, page))
    conn.execute("UPDATE runs SET requests = 1, input_tokens = 10, logfire_trace_id = 'test' WHERE id = %s",
                 (run,))


@pytest.mark.parametrize("statement", [
    "INSERT INTO documents (doc_code, title, url) VALUES ('DOC-9999', 'Test', 'https://example.org')",
    "INSERT INTO samples (sample_code, sample_type, location_status) VALUES ('TEST', 'trip_blank', 'other')",
    "UPDATE runs SET model = 'changed'",
    "UPDATE decisions SET choice = 'confirm'",
    "UPDATE pages SET words = '[]'",
    "UPDATE documents SET sha256 = NULL",
    ("INSERT INTO page_images (page_id, kind, media_type, width, height, data) "
     "SELECT min(id), 'page', 'image/jpeg', 1, 1, '\\x00' FROM pages"),
    "DELETE FROM page_images",
    "DELETE FROM runs",
    "DROP TABLE runs",
    "CREATE TABLE test_table (id integer)",
], ids=["add a document", "add a sample", "change a run's model", "change a decision",
        "change a page's words", "change a document's hash", "add a page image", "delete a page image",
        "delete a run", "drop a table", "create a table"])
def test_the_role_is_refused(conn: psycopg.Connection, statement: str) -> None:
    assert refused(conn, statement)
