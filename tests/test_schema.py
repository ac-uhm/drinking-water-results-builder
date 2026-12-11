"""The columns and checks the document loader relies on, against the database in .env. Every test is rolled back."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.errors import CheckViolation

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set")


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    with (
        psycopg.connect(os.environ["DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def violates_a_check(conn: psycopg.Connection, sql: str, values: tuple[object, ...]) -> bool:
    try:
        with conn.transaction():  # a savepoint, so the failure doesn't end the test's transaction
            conn.execute(sql, values)
    except CheckViolation:
        return True
    return False


def add_document(conn: psycopg.Connection, date_as_listed: str | None = None) -> int:
    row = conn.execute(
        "INSERT INTO documents (doc_code, title, url, date_as_listed) VALUES (%s, %s, %s, %s) RETURNING id",
        ("DOC-9999", "Test report", "https://example.org/test.pdf", date_as_listed)).fetchone()
    assert row is not None
    return int(row[0])


@pytest.mark.parametrize("listed", ["2022-02-09", "2022-02"])
def test_a_listing_date_can_be_a_day_or_only_a_month(conn: psycopg.Connection, listed: str) -> None:
    add_document(conn, listed)


def test_a_listing_date_in_another_form_is_refused(conn: psycopg.Connection) -> None:
    assert violates_a_check(
        conn, "INSERT INTO documents (doc_code, title, url, date_as_listed) VALUES (%s, %s, %s, %s)",
        ("DOC-9998", "Test report", "https://example.org/test.pdf", "02/09/2022"))


def test_a_hash_must_be_64_lowercase_hex_characters(conn: psycopg.Connection) -> None:
    document = add_document(conn)
    assert violates_a_check(conn, "UPDATE documents SET sha256 = %s WHERE id = %s", ("ABC", document))
    conn.execute("UPDATE documents SET sha256 = %s WHERE id = %s", ("0" * 64, document))


def test_a_document_cannot_be_a_copy_of_itself(conn: psycopg.Connection) -> None:
    document = add_document(conn)
    assert violates_a_check(conn, "UPDATE documents SET duplicate_of = id WHERE id = %s", (document,))


def test_a_page_keeps_its_size_and_words_and_an_image(conn: psycopg.Connection) -> None:
    document = add_document(conn)
    row = conn.execute(
        "INSERT INTO pages (document_id, page_number, text, width, height, has_text, words) "
        "VALUES (%s, 1, 'Benzene', 612, 792, true, %s) RETURNING id",
        (document, '[[72.0, 100.5, 120.2, 110.0, "Benzene", 0, 0]]')).fetchone()
    assert row is not None
    page = int(row[0])
    conn.execute("INSERT INTO page_images (page_id, kind, media_type, width, height, data) "
                 "VALUES (%s, 'page', 'image/jpeg', 1100, 1424, %s)", (page, b"\xff\xd8"))
    assert violates_a_check(conn, "UPDATE pages SET words = %s WHERE id = %s", ('{"word": "Benzene"}', page))
    assert violates_a_check(conn, "UPDATE pages SET width = NULL WHERE id = %s", (page,))


def test_a_batch_can_wait_for_its_lab_name(conn: psycopg.Connection) -> None:
    conn.execute("INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES (%s, NULL, 'DOH', 4)",
                 ("TEST-BATCH",))
