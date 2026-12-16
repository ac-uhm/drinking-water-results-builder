"""The app's database connections: a few kept open and lent to each request, instead of a new one per request.

Opening a connection to the remote database takes several round trips (TLS and sign-in), about 0.3 s from Cloud Run
in the Dec 9-15 Logfire traces, on every page and every page image. A pool opens them once. Each connection commits
every statement as it runs, as before. A connection the database has closed meanwhile (the database may suspend
when idle) is found by a quick check when it is lent, and replaced.
"""

import os
import threading

from psycopg_pool import ConnectionPool

MIN_CONNECTIONS = 2  # kept open between requests
MAX_CONNECTIONS = 10  # Cloud Run runs one instance; a page with many thumbnails asks for several at once

_pool: ConnectionPool | None = None
_pool_url = ""
_lock = threading.Lock()


def pool() -> ConnectionPool | None:
    """The pool for DATABASE_URL, opened on first use; None when the database is not configured. A different
    DATABASE_URL (a test's database) gets a new pool."""
    global _pool, _pool_url
    url = os.getenv("DATABASE_URL", "")
    if not url:
        return None
    with _lock:
        if _pool is not None and _pool_url != url:
            _pool.close()
            _pool = None
        if _pool is None:
            _pool = ConnectionPool(url, min_size=MIN_CONNECTIONS, max_size=MAX_CONNECTIONS, open=True,
                                   kwargs={"autocommit": True}, check=ConnectionPool.check_connection,
                                   name="results-builder")
            _pool_url = url
        return _pool


def close_pool() -> None:
    """Close every connection; the app calls this when it stops."""
    global _pool
    with _lock:
        if _pool is not None:
            _pool.close()
            _pool = None
