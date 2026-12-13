"""The review items made at the end of Prepare (D-112, D-118), and the practice copy of a run (D-075).

What becomes an item, and which results are spot-checked, is decided by plain rules in app/rules.py; this module
only reads the run and writes the items. Coverage, limit and recommendation facts get no item: they show in the
Facts tab (D-118).
"""

import random
from dataclasses import dataclass

import psycopg

from app.batch_rows import READ_COPY
from app.rules import SPOT_CHECK_COUNT, choose_spot_checks, group_facts


@dataclass(frozen=True)
class StoredResult:
    """A result saved for a run, with what a spot check needs to say about it."""

    result_id: int
    layout: str
    page_id: int
    description: str


def _insert_item(conn: psycopg.Connection, run_id: int, kind: str, page_id: int, description: str,
                 result_id: int | None = None, sample_id: int | None = None) -> int:
    row = conn.execute(
        "INSERT INTO review_items (run_id, kind, result_id, sample_id, page_id, description) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (run_id, kind, result_id, sample_id, page_id, description)).fetchone()
    assert row is not None
    return int(row[0])


def make_fact_items(conn: psycopg.Connection, run_id: int) -> int:
    """One item per kind of fact that changes the data, linked to its facts and shown beside the first one's page."""
    facts = [(int(fact_id), str(kind)) for fact_id, kind in conn.execute(
        "SELECT id, kind FROM facts WHERE run_id = %s ORDER BY id", (run_id,)).fetchall()]
    items = group_facts(facts)
    for item in items:
        first = conn.execute("SELECT page_id FROM facts WHERE id = %s", (item.fact_ids[0],)).fetchone()
        assert first is not None
        item_id = _insert_item(conn, run_id, "fact", int(first[0]), item.description)
        for fact_id in item.fact_ids:
            conn.execute("INSERT INTO review_item_facts (review_item_id, fact_id) VALUES (%s, %s)", (item_id, fact_id))
    return len(items)


def make_unstated_type_items(conn: psycopg.Connection, run_id: int, batch_code: str) -> int:
    """An item for each sample the batch's lab report lists but no report gives a type (JT01, D-108, D-112).
    The item shows the page that lists it."""
    doc_code = READ_COPY.get(batch_code)
    if doc_code is None:
        return 0
    rows = conn.execute(
        """
        SELECT DISTINCT ON (s.id) s.id, s.sample_code, p.id
        FROM samples s
        JOIN pages p ON strpos(p.text, s.sample_code) > 0
        JOIN documents d ON d.id = p.document_id AND d.doc_code = %s
        WHERE s.sample_type IS NULL
        ORDER BY s.id, p.page_number
        """, (doc_code,)).fetchall()
    for sample_id, sample_code, page_id in rows:
        _insert_item(conn, run_id, "unstated_value", int(page_id),
                     f"{sample_code} is listed, but no report states its sample type", sample_id=int(sample_id))
    return len(rows)


def make_spot_checks(conn: psycopg.Connection, run_id: int, results: list[StoredResult], rng: random.Random,
                     count: int = SPOT_CHECK_COUNT) -> int:
    """Random spot checks of the rule-read rows, at least one per results layout (D-076)."""
    by_id = {result.result_id: result for result in results}
    chosen = choose_spot_checks([(result.result_id, result.layout) for result in results], rng, count)
    for result_id in chosen:
        result = by_id[result_id]
        _insert_item(conn, run_id, "transcription_check", result.page_id, result.description, result_id=result_id)
    return len(chosen)


def make_review_items(conn: psycopg.Connection, run_id: int, batch_code: str, results: list[StoredResult],
                      rng: random.Random | None = None, spot_checks: int = SPOT_CHECK_COUNT) -> int:
    """All of a run's review items, in the order Review shows them. Returns how many were made."""
    with conn.transaction():
        return (make_fact_items(conn, run_id) + make_unstated_type_items(conn, run_id, batch_code)
                + make_spot_checks(conn, run_id, results, rng or random.Random(), spot_checks))


def practice_source(conn: psycopg.Connection, batch_code: str) -> int | None:
    """The batch's latest real run that has review items, or None."""
    row = conn.execute(
        """
        SELECT r.id FROM runs r JOIN batches b ON b.id = r.batch_id
        WHERE b.batch_code = %s AND r.practice_of_run_id IS NULL AND r.status <> 'timed_out'
          AND EXISTS (SELECT 1 FROM review_items i WHERE i.run_id = r.id)
        ORDER BY r.started_at DESC, r.id DESC LIMIT 1
        """, (batch_code,)).fetchone()
    return None if row is None else int(row[0])


def copy_for_practice(conn: psycopg.Connection, source_run_id: int) -> int:
    """A practice run: the source run's review items, with their links to its facts, results and pages, and no
    answers. It points back to the source's facts and results instead of copying them, makes no model call and
    is never approved, so it can never reach the Dataset or an export (D-075)."""
    with conn.transaction():
        row = conn.execute(
            "INSERT INTO runs (batch_id, model, practice_of_run_id) "
            "SELECT batch_id, model, id FROM runs WHERE id = %s AND practice_of_run_id IS NULL RETURNING id",
            (source_run_id,)).fetchone()
        if row is None:
            raise ValueError(f"Run {source_run_id} isn't a real run, so it can't be practised on.")
        practice_id = int(row[0])
        for item_id, kind, result_id, sample_id, page_id, other_page_id, description in conn.execute(
                "SELECT id, kind, result_id, sample_id, page_id, other_page_id, description FROM review_items "
                "WHERE run_id = %s ORDER BY id", (source_run_id,)).fetchall():
            copy = conn.execute(
                "INSERT INTO review_items (run_id, kind, result_id, sample_id, page_id, other_page_id, description) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (practice_id, kind, result_id, sample_id, page_id, other_page_id, description)).fetchone()
            assert copy is not None
            conn.execute("INSERT INTO review_item_facts (review_item_id, fact_id) "
                         "SELECT %s, fact_id FROM review_item_facts WHERE review_item_id = %s", (copy[0], item_id))
    return practice_id
