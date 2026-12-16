"""The pool that lends each request a database connection (app/database.py)."""

import os

import pytest

from app import database
from app.main import connection


def test_without_a_database_url_there_is_no_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database.pool() is None


def test_requests_reuse_open_connections_that_commit_each_statement() -> None:
    """APC's note on lag across the app: each request used to open its own connection, about 0.3 s from Cloud Run.
    Two requests in a row now get a connection that was already open."""
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL is not set")
    database.close_pool()
    started = database.pool()
    assert started is not None
    started.wait()  # the connections it opens at the start
    opened = started.get_stats()["connections_num"]
    pids = set()
    for _ in range(6):
        lent = connection()
        conn = next(lent)
        try:
            assert conn.autocommit
            row = conn.execute("SELECT pg_backend_pid()").fetchone()
            assert row is not None
            pids.add(row[0])
        finally:
            lent.close()
    assert database.pool() is started  # one pool for the process
    # Six requests, one after another, were served by the connections opened at the start, not six new ones.
    assert len(pids) <= database.MIN_CONNECTIONS
    assert started.get_stats()["connections_num"] == opened
    database.close_pool()


def test_a_new_database_url_gets_its_own_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    first = database.pool()
    monkeypatch.setenv("DATABASE_URL", url + ("&" if "?" in url else "?") + "application_name=another")
    second = database.pool()
    assert second is not None and second is not first and first is not None and first.closed
    monkeypatch.setenv("DATABASE_URL", url)
    database.close_pool()
