"""Queries the app runs against its database, one function each, with %s parameters only."""

import psycopg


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
