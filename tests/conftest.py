"""Test setup that runs before any test module is imported."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from pydantic_ai.models import override_allow_model_requests

# Tests never send traces to Logfire. The app sends when LOGFIRE_TOKEN is set, and load_dotenv()
# never overwrites a variable that already exists, so blanking it here keeps the token in .env
# out of every test run, locally and in CI.
os.environ["LOGFIRE_TOKEN"] = ""

# Tests check the app as it runs on Cloud Run, with the API docs off, even when a local .env
# turns them on.
os.environ["SHOW_API_DOCS"] = ""

# The sign-in cookie is signed with a test value, never the real SESSION_SECRET.
os.environ["SESSION_SECRET"] = "test-session-secret"

# Prepare opens a Logfire span; a test that doesn't import app.main hasn't configured Logfire, and sends
# nothing either way.
os.environ["LOGFIRE_IGNORE_NO_CONFIG"] = "1"


@pytest.fixture(autouse=True, scope="session")
def close_the_apps_connections() -> Iterator[None]:
    """The app's pool (app/database.py) keeps connections open; close them when the tests end."""
    yield
    from app import database

    database.close_pool()


@pytest.fixture(autouse=True)
def no_real_model_requests() -> Iterator[None]:
    """Tests never call a real model (AGENTS.md): only FunctionModel or TestModel may answer."""
    with override_allow_model_requests(False):
        yield


@pytest.fixture
def loaded_db() -> Iterator[psycopg.Connection]:
    """The database in .env, with C22A016's documents loaded, inside a transaction that is always rolled back."""
    from dotenv import load_dotenv

    load_dotenv()
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(url) as conn, conn.transaction(force_rollback=True):
        row = conn.execute("SELECT count(*) FROM pages p JOIN documents d ON d.id = p.document_id "
                           "WHERE d.doc_code IN ('DOC-0041', 'DOC-0077') AND p.words IS NOT NULL").fetchone()
        if row is None or row[0] < 52:
            pytest.skip("C22A016's documents are not loaded")
        yield conn
