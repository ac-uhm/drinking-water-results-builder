"""Queries the app runs against its database, one function each, with %s parameters only."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import psycopg

from app.costs import CostLine, cost_line
from app.rules import Answer, ItemState

# The order of a batch's documents on its pages: lab reports first, then validation and review.
ROLE_ORDER = ["lab_report", "validation_report", "review_report", "validated_table", "other_copy"]


@dataclass(frozen=True)
class BatchDocument:
    doc_code: str
    title: str
    url: str
    role: str
    page_count: int


@dataclass(frozen=True)
class StoredPage:
    page_number: int
    width: float | None
    height: float | None
    has_text: bool | None
    words: list[list[Any]]
    has_image: bool


def batch_documents(conn: psycopg.Connection, batch_code: str) -> list[BatchDocument]:
    """The documents read for a batch, lab reports first, leaving out copies of other documents."""
    rows = conn.execute(
        """
        SELECT d.doc_code, d.title, d.url, bd.role, coalesce(d.page_count, 0)
        FROM batch_documents bd
        JOIN batches b ON b.id = bd.batch_id
        JOIN documents d ON d.id = bd.document_id
        WHERE b.batch_code = %s AND d.duplicate_of IS NULL
        ORDER BY array_position(%s::text[], bd.role), d.doc_code
        """,
        (batch_code, ROLE_ORDER),
    ).fetchall()
    return [BatchDocument(str(code), str(title), str(url), str(role), int(count))
            for code, title, url, role, count in rows]


def document_page(conn: psycopg.Connection, doc_code: str, page_number: int) -> StoredPage | None:
    """One page's size, words and whether it has a full image, or None if the page isn't stored."""
    row = conn.execute(
        """
        SELECT p.page_number, p.width, p.height, p.has_text, coalesce(p.words, '[]'::jsonb),
               EXISTS (SELECT 1 FROM page_images i WHERE i.page_id = p.id AND i.kind = 'page')
        FROM pages p JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND p.page_number = %s
        """,
        (doc_code, page_number),
    ).fetchone()
    if row is None:
        return None
    number, width, height, has_text, words, has_image = row
    return StoredPage(int(number), width, height, has_text, list(words), bool(has_image))


def first_page_containing(conn: psycopg.Connection, doc_code: str, phrase: str) -> int | None:
    """The first page of a document whose text contains a phrase."""
    row = conn.execute(
        """
        SELECT min(p.page_number) FROM pages p JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND strpos(p.text, %s) > 0
        """,
        (doc_code, phrase),
    ).fetchone()
    return None if row is None or row[0] is None else int(row[0])


def page_image(conn: psycopg.Connection, doc_code: str, page_number: int, kind: str) -> bytes | None:
    """The JPEG of one page (kind "page" or "thumbnail"), or None if there is none."""
    row = conn.execute(
        """
        SELECT i.data FROM page_images i
        JOIN pages p ON p.id = i.page_id JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND p.page_number = %s AND i.kind = %s
        """,
        (doc_code, page_number, kind),
    ).fetchone()
    return None if row is None else bytes(row[0])


# A practice run is a copy of another run for the practice reviewer (D-075). Every query that counts, lists or
# exports real work leaves practice runs out; the queries for one run take its id and work for either kind.
REAL_RUN = "runs.practice_of_run_id IS NULL"


def review_progress(conn: psycopg.Connection, batch_id: int) -> list[tuple[int, str, int, int]]:
    """Each real run of a batch, oldest first: (run id, status, review items, items answered), including runs
    with none. An item is answered once it has any answer; the latest one counts for approval (D-052)."""
    rows = conn.execute(
        f"""
        SELECT runs.id, runs.status, count(DISTINCT review_items.id), count(DISTINCT decisions.review_item_id)
        FROM runs
        LEFT JOIN review_items ON review_items.run_id = runs.id
        LEFT JOIN decisions ON decisions.review_item_id = review_items.id
        WHERE runs.batch_id = %s AND {REAL_RUN}
        GROUP BY runs.id
        ORDER BY runs.started_at, runs.id
        """,
        (batch_id,),
    ).fetchall()
    return [(int(run_id), str(status), int(items), int(decided)) for run_id, status, items, decided in rows]


@dataclass(frozen=True)
class QueueEntry:
    batch_code: str
    lab: str | None
    run_id: int
    status: str
    items: int
    answered: int
    cant_tell: int  # items whose latest answer is Can't tell


def review_queue(conn: psycopg.Connection) -> list[QueueEntry]:
    """Each batch's latest real run that has review items and didn't time out, newest first: the Waiting tab is
    the drafts, the Approved tab the approved ones."""
    rows = conn.execute(
        f"""
        WITH latest AS (
            SELECT DISTINCT ON (runs.batch_id) runs.id, runs.batch_id, runs.status
            FROM runs
            WHERE {REAL_RUN} AND runs.status <> 'timed_out'
              AND EXISTS (SELECT 1 FROM review_items i WHERE i.run_id = runs.id)
            ORDER BY runs.batch_id, runs.started_at DESC, runs.id DESC
        ), newest AS (
            SELECT DISTINCT ON (review_item_id) review_item_id, choice FROM decisions ORDER BY review_item_id, id DESC
        )
        SELECT b.batch_code, b.lab, latest.id, latest.status, count(i.id), count(newest.review_item_id),
               count(*) FILTER (WHERE newest.choice = 'cant_tell')
        FROM latest
        JOIN batches b ON b.id = latest.batch_id
        JOIN review_items i ON i.run_id = latest.id
        LEFT JOIN newest ON newest.review_item_id = i.id
        GROUP BY b.batch_code, b.lab, latest.id, latest.status
        ORDER BY latest.id DESC
        """).fetchall()
    return [QueueEntry(str(code), None if lab is None else str(lab), int(run), str(status), int(items),
                       int(answered), int(cant_tell)) for code, lab, run, status, items, answered, cant_tell in rows]


def practice_queue(conn: psycopg.Connection) -> list[QueueEntry]:
    """The queue the practice reviewer sees: the same batches as review_queue, each shown by its latest practice run
    once one exists. A practice run can never be approved, so when every item has an answer its status reads
    "practice_finished" and the tester can go back to the queue and see the review was recorded (D-122)."""
    practice = {int(source): (int(run), int(items), int(answered), int(cant_tell)) for source, run, items, answered,
                cant_tell in conn.execute(
        """
        WITH latest AS (
            SELECT DISTINCT ON (practice_of_run_id) id, practice_of_run_id FROM runs
            WHERE practice_of_run_id IS NOT NULL ORDER BY practice_of_run_id, started_at DESC, id DESC
        ), newest AS (
            SELECT DISTINCT ON (review_item_id) review_item_id, choice FROM decisions ORDER BY review_item_id, id DESC
        )
        SELECT latest.practice_of_run_id, latest.id, count(i.id), count(newest.review_item_id),
               count(*) FILTER (WHERE newest.choice = 'cant_tell')
        FROM latest JOIN review_items i ON i.run_id = latest.id
        LEFT JOIN newest ON newest.review_item_id = i.id
        GROUP BY latest.practice_of_run_id, latest.id
        """).fetchall()}
    entries = []
    for entry in review_queue(conn):
        if entry.run_id not in practice:
            entries.append(entry)
            continue
        run, items, answered, cant_tell = practice[entry.run_id]
        status = "practice_finished" if answered == items else "practice"
        entries.append(QueueEntry(entry.batch_code, entry.lab, run, status, items, answered, cant_tell))
    return entries


@dataclass(frozen=True)
class RunItem:
    """One review item of a run, with the page it is shown beside and its latest answer."""

    item_id: int
    kind: str
    description: str
    doc_code: str
    page_number: int
    sample_code: str | None
    fact_ids: tuple[int, ...]
    state: ItemState
    latest_corrected_value: str | None
    latest_note: str | None
    decided_by: str | None


def run_items(conn: psycopg.Connection, run_id: int) -> list[RunItem]:
    """A run's items in the order they were made, each with its latest answer and when context was last added."""
    rows = conn.execute(
        """
        SELECT i.id, i.kind, i.description, d.doc_code, p.page_number, s.sample_code,
               coalesce((SELECT array_agg(f.fact_id ORDER BY f.fact_id) FROM review_item_facts f
                         WHERE f.review_item_id = i.id), '{}'),
               a.choice, a.decided_at, a.corrected_value, a.note, u.name,
               (SELECT max(c.written_at) FROM context_notes c WHERE c.review_item_id = i.id)
        FROM review_items i
        JOIN pages p ON p.id = i.page_id JOIN documents d ON d.id = p.document_id
        LEFT JOIN samples s ON s.id = i.sample_id
        LEFT JOIN LATERAL (SELECT * FROM decisions x WHERE x.review_item_id = i.id ORDER BY x.id DESC LIMIT 1) a
               ON true
        LEFT JOIN users u ON u.id = a.decided_by
        WHERE i.run_id = %s ORDER BY i.id
        """, (run_id,)).fetchall()
    items = []
    for (item_id, kind, description, doc, page, sample, fact_ids, choice, decided_at, corrected, note, by,
         context_at) in rows:
        latest = None if choice is None else Answer(str(choice), decided_at)
        items.append(RunItem(int(item_id), str(kind), str(description), str(doc), int(page),
                             None if sample is None else str(sample), tuple(int(f) for f in fact_ids),
                             ItemState(int(item_id), latest, context_at), corrected, note, by))
    return items


@dataclass(frozen=True)
class RunFact:
    fact_id: int
    kind: str
    sample_code: str | None
    reason: str
    check_note: str | None
    doc_code: str
    page_number: int


def run_facts(conn: psycopg.Connection, run_id: int) -> list[RunFact]:
    """Every fact the agent read for a run, in the order saved: the Facts tab. A practice run shows the facts of the
    run it copies."""
    rows = conn.execute(
        """
        SELECT f.id, f.kind, s.sample_code, f.reason, f.check_note, d.doc_code, p.page_number
        FROM runs r JOIN facts f ON f.run_id = coalesce(r.practice_of_run_id, r.id)
        JOIN pages p ON p.id = f.page_id JOIN documents d ON d.id = p.document_id
        LEFT JOIN samples s ON s.id = f.sample_id
        WHERE r.id = %s ORDER BY f.id
        """, (run_id,)).fetchall()
    return [RunFact(int(fact_id), str(kind), None if sample is None else str(sample), str(reason),
                    None if note is None else str(note), str(doc), int(page))
            for fact_id, kind, sample, reason, note, doc, page in rows]


@dataclass(frozen=True)
class RunStep:
    step_number: int
    tool_name: str
    summary: str
    doc_code: str | None
    page_number: int | None


def run_steps(conn: psycopg.Connection, run_id: int) -> list[RunStep]:
    """The steps the agent took, in order, each with the page it read: "How the agent read this batch"."""
    rows = conn.execute(
        """
        SELECT st.step_number, st.tool_name, st.summary, d.doc_code, p.page_number
        FROM runs r JOIN run_steps st ON st.run_id = coalesce(r.practice_of_run_id, r.id)
        LEFT JOIN pages p ON p.id = st.page_id LEFT JOIN documents d ON d.id = p.document_id
        WHERE r.id = %s ORDER BY st.step_number
        """, (run_id,)).fetchall()
    return [RunStep(int(number), str(tool), str(summary), None if doc is None else str(doc),
                    None if page is None else int(page)) for number, tool, summary, doc, page in rows]


def run_cost_line(conn: psycopg.Connection, run_id: int) -> CostLine | None:
    """The cost line for a run's batch (D-113, D-117), or None when the model has no price. A practice run shows the
    cost of the run it copies."""
    row = conn.execute(
        "SELECT s.model, s.cost_usd, s.requests FROM runs r JOIN runs s ON s.id = coalesce(r.practice_of_run_id, r.id) "
        "WHERE r.id = %s", (run_id,)).fetchone()
    if row is None or row[1] is None:
        return None
    model, cost, requests = row
    return cost_line(str(model), Decimal(cost), int(requests))
