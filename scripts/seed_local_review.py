"""Prepare C22A016 for review in a local database, so the screenshot script has pages to capture.

Local only: it refuses any DATABASE_URL whose host isn't this computer, and it refuses the database the tests
use (named postgres in the test container), because the tests make their own runs and accounts and would then
see two. Copy the test database first, inside the container:

    docker exec rhwr-pg-test sh -c "createdb -U postgres rhwr_screens && pg_dump -U postgres postgres | psql -q -U postgres rhwr_screens"

No model is called: a scripted model (tests/agent_scripts.py) returns the same facts the tests use, and the run is
committed. It also makes a local reviewer, tsr, and a local maintainer, tsm, with the password in
SCREENSHOT_PASSWORD (read from the environment, never written to a file), and the practice reviewer.
Running it again changes nothing that is already there.

Run, in a shell where DATABASE_URL points at the copy and SCREENSHOT_PASSWORD is set:
    uv run python -m scripts.seed_local_review
"""

import os
import random
import sys
from urllib.parse import urlsplit

import psycopg
from pydantic_ai.models.function import FunctionModel

from app.passwords import hash_password
from app.prepare import prepare
from db.queries import review_queue
from tests.agent_scripts import METHOD_USED, TOC_J, TRIP_BLANKS, call, final, scripted

BATCH = "C22A016"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
TEST_DATABASE = "postgres"  # the tests' database in the container; never seeded
ACCOUNTS = (("tsr", "reviewer"), ("tsm", "maintainer"))
PRACTICE = "Practice reviewer"
PREPARED_ITEMS = 9  # the scripted run's review items, as on Neon's run 127


def refusal(url: str) -> str | None:
    """Why this database must not be seeded, or None if it may be."""
    parts = urlsplit(url)
    if parts.hostname not in LOCAL_HOSTS:
        return "DATABASE_URL must point at this computer (localhost). Nothing was changed."
    if parts.path.lstrip("/") in ("", TEST_DATABASE):
        return (f"DATABASE_URL points at the tests' database ({TEST_DATABASE}). Seed a copy instead, such as "
                "rhwr_screens (see this script's docstring). Nothing was changed.")
    return None


def scripted_model() -> FunctionModel:
    """The same scripted run as tests/test_review_items.py::prepared."""
    coverage = [{"kind": "coverage", "reason": "All 15 samples were reported.", "evidence_id": "DOC-0077:p1"}]
    return scripted(
        lambda info: [call("list_batch_documents")],
        lambda info: [call("read_page", doc_id="DOC-0077", page=1), call("read_page", doc_id="DOC-0077", page=2),
                      call("read_page", doc_id="DOC-0077", page=3), call("read_page", doc_id="DOC-0041", page=2)],
        lambda info: [final(info, TRIP_BLANKS + TOC_J + METHOD_USED + coverage)],
    )


def ensure_accounts(conn: psycopg.Connection, password: str) -> None:
    for name, role in ACCOUNTS:
        conn.execute("INSERT INTO users (name, role, password_hash) VALUES (%s, %s, %s) "
                     "ON CONFLICT DO NOTHING", (name, role, hash_password(password)))
    if conn.execute("SELECT count(*) FROM users WHERE role = 'practice'").fetchone() == (0,):
        conn.execute("INSERT INTO users (name, role) VALUES (%s, 'practice')", (PRACTICE,))


def main() -> None:
    url = os.getenv("DATABASE_URL", "")
    password = os.getenv("SCREENSHOT_PASSWORD", "")
    problem = refusal(url) if url else "DATABASE_URL is not set. Nothing was changed."
    if problem is None and len(password) < 12:
        problem = "Set SCREENSHOT_PASSWORD (12 characters or more) in this shell. Nothing was changed."
    if problem:
        sys.exit(problem)
    os.environ.setdefault("LOGFIRE_IGNORE_NO_CONFIG", "1")  # Prepare opens a Logfire span; nothing is sent
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    with psycopg.connect(url, autocommit=True) as conn:
        ensure_accounts(conn, password)
        # The sample run from db/seed.py also has review items (3); the scripted run has 9.
        queued = [e for e in review_queue(conn) if e.batch_code == BATCH]
        if queued and queued[0].items == PREPARED_ITEMS:
            print(f"{BATCH} already has a prepared run to review. Accounts tsr and tsm are ready.")
            return
        outcome = prepare(conn, BATCH, "claude-haiku-5.5", model=scripted_model(), rng=random.Random(1))
    print(f"{BATCH}: {outcome.message} Accounts tsr and tsm are ready; no model was called.")


if __name__ == "__main__":
    main()
