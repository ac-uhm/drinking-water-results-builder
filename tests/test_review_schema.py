"""The columns and checks the review records rely on, against the database in .env. Every test is rolled back."""

import os
from collections.abc import Callable, Iterator

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.errors import CheckViolation

from app.accounts import PRACTICE, ask_account, ask_twice, create_accounts
from app.passwords import verify_password

load_dotenv()
pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set")


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    with (
        psycopg.connect(os.environ["DATABASE_URL"]) as conn,
        conn.transaction(force_rollback=True),  # undo everything the test writes
    ):
        yield conn


def violates_a_check(conn: psycopg.Connection, sql: str, values: tuple[object, ...] = ()) -> bool:
    try:
        with conn.transaction():
            conn.execute(sql, values)
    except CheckViolation:
        return True
    return False


def test_the_practice_reviewer_has_no_password_and_nobody_else_has_another_role(conn: psycopg.Connection) -> None:
    conn.execute("INSERT INTO users (name, role) VALUES ('Practice', 'practice')")
    assert violates_a_check(conn, "INSERT INTO users (name, role, password_hash) VALUES ('P2', 'practice', 'x')")
    assert violates_a_check(conn, "INSERT INTO users (name, role) VALUES ('Admin', 'admin')")


def test_an_item_that_covers_a_spot_check_or_an_unstated_value_must_name_it(conn: psycopg.Connection) -> None:
    run = conn.execute("INSERT INTO runs (batch_id, model) SELECT min(id), 'm' FROM batches RETURNING id").fetchone()
    page = conn.execute("SELECT min(id) FROM pages").fetchone()
    assert run is not None and page is not None
    for kind in ("transcription_check", "unstated_value"):
        assert violates_a_check(conn, "INSERT INTO review_items (run_id, kind, page_id, description) "
                                      "VALUES (%s, %s, %s, 'Test')", (run[0], kind, page[0]))


def test_a_run_cannot_be_a_practice_of_itself_or_be_approved_as_a_practice(conn: psycopg.Connection) -> None:
    assert violates_a_check(conn, "INSERT INTO runs (batch_id, model, practice_of_run_id, status, approved_by, "
                                  "approved_at) SELECT b.id, 'm', r.id, 'approved', u.id, now() "
                                  "FROM batches b, runs r, users u LIMIT 1")


# ---------- Accounts (D-119, D-120, D-127) ----------

def typing(*answers: str) -> Callable[[str], str]:
    """A stand-in for input and getpass that types the given answers in order, so no test ever prompts."""
    remaining = iter(answers)
    return lambda prompt: next(remaining)


def test_accounts_are_saved_by_initials_with_hashes_and_the_practice_reviewer_with_none(
        conn: psycopg.Connection) -> None:
    names = create_accounts(conn, typing("tsa", "maintainer", "tsb", "reviewer", ""),
                            typing("maintainer password 1", "maintainer password 1",
                                   "reviewer password 22", "reviewer password 22"))
    assert names == ["tsa", "tsb", PRACTICE]
    saved = {name: (role, hash_) for name, role, hash_ in conn.execute(
        "SELECT name, role, password_hash FROM users WHERE name = ANY(%s)", (names,)).fetchall()}
    assert (saved["tsa"][0], saved["tsb"][0]) == ("maintainer", "reviewer")
    assert saved[PRACTICE] == ("practice", None)
    assert verify_password("maintainer password 1", saved["tsa"][1])
    assert verify_password("reviewer password 22", saved["tsb"][1])
    assert not verify_password("reviewer password 22", saved["tsa"][1])
    assert "password" not in str(saved)


def test_running_it_again_changes_a_password_and_adds_no_second_account(conn: psycopg.Connection) -> None:
    create_accounts(conn, typing("tsa", "reviewer", ""), typing("first password 1", "first password 1"))
    create_accounts(conn, typing("TSA", "reviewer", ""), typing("new password 123", "new password 123"))
    rows = conn.execute("SELECT password_hash FROM users WHERE name = 'tsa'").fetchall()
    assert len(rows) == 1 and verify_password("new password 123", rows[0][0])
    assert conn.execute("SELECT count(*) FROM users WHERE name = %s", (PRACTICE,)).fetchone() == (1,)


def test_a_username_must_be_initials_and_the_role_one_of_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert ask_account(typing("A. Ceria", "a1", "apc", "admin", "Reviewer")) == ("apc", "reviewer")
    assert ask_account(typing("")) is None


def test_a_short_password_or_two_that_differ_are_asked_for_again() -> None:
    answers = typing("short", "a long enough one", "a different one!!", "a long enough one", "a long enough one")
    assert ask_twice("apc", answers) == "a long enough one"
