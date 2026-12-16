"""Queries the app runs against its database, one function each, with %s parameters only."""

from dataclasses import dataclass, replace
from datetime import datetime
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
    return document_pages(conn, [(doc_code, page_number)]).get((doc_code, page_number))


def document_pages(conn: psycopg.Connection, wanted: list[tuple[str, int]]) -> dict[tuple[str, int], StoredPage]:
    """Several pages in one query, by document and page number; a page that isn't stored is left out."""
    if not wanted:
        return {}
    rows = conn.execute(
        """
        SELECT d.doc_code, p.page_number, p.width, p.height, p.has_text, coalesce(p.words, '[]'::jsonb),
               EXISTS (SELECT 1 FROM page_images i WHERE i.page_id = p.id AND i.kind = 'page')
        FROM unnest(%s::text[], %s::int[]) AS w(doc_code, page_number)
        JOIN documents d ON d.doc_code = w.doc_code
        JOIN pages p ON p.document_id = d.id AND p.page_number = w.page_number
        """,
        ([doc for doc, _ in wanted], [number for _, number in wanted]),
    ).fetchall()
    return {(str(doc), int(number)): StoredPage(int(number), width, height, has_text, list(words), bool(has_image))
            for doc, number, width, height, has_text, words, has_image in rows}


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


def practice_queue(conn: psycopg.Connection, practice_run_id: int | None) -> list[QueueEntry]:
    """Show each eligible batch ready to practice until the reviewer opens their own copy.

    Eligible source runs supply the item count. The practice reviewer's session supplies their answers (D-122).
    """
    mine = None
    if practice_run_id is not None:
        mine = conn.execute(
            """
            WITH newest AS (
                SELECT DISTINCT ON (review_item_id) review_item_id, choice FROM decisions
                ORDER BY review_item_id, id DESC
            )
            SELECT r.practice_of_run_id, count(i.id), count(newest.review_item_id),
                   count(*) FILTER (WHERE newest.choice = 'cant_tell')
            FROM runs r JOIN review_items i ON i.run_id = r.id LEFT JOIN newest ON newest.review_item_id = i.id
            WHERE r.id = %s AND r.practice_of_run_id IS NOT NULL
            GROUP BY r.practice_of_run_id
            """, (practice_run_id,)).fetchone()
    entries = []
    for entry in review_queue(conn):
        if mine is None or practice_run_id is None or int(mine[0]) != entry.run_id:
            entries.append(replace(entry, status="practice_ready", answered=0, cant_tell=0))
            continue
        items, answered, cant_tell = int(mine[1]), int(mine[2]), int(mine[3])
        status = "practice_finished" if answered == items else "practice"
        entries.append(QueueEntry(entry.batch_code, entry.lab, practice_run_id, status, items, answered, cant_tell))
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
    analyte: str | None = None
    method: str | None = None
    value: str | None = None
    qualifier: str | None = None


def run_facts(conn: psycopg.Connection, run_id: int) -> list[RunFact]:
    """Every fact the agent read for a run, in the order saved: the Facts tab. A practice run shows the facts of the
    run it copies."""
    rows = conn.execute(
        """
        SELECT f.id, f.kind, s.sample_code, f.reason, f.check_note, d.doc_code, p.page_number,
               f.analyte_printed, f.method_printed, f.value_printed, f.qualifier_printed
        FROM runs r JOIN facts f ON f.run_id = coalesce(r.practice_of_run_id, r.id)
        JOIN pages p ON p.id = f.page_id JOIN documents d ON d.id = p.document_id
        LEFT JOIN samples s ON s.id = f.sample_id
        WHERE r.id = %s ORDER BY f.id
        """, (run_id,)).fetchall()
    return [RunFact(int(fact_id), str(kind), _text(sample), str(reason), _text(note), str(doc), int(page),
                    _text(analyte), _text(method), _text(value), _text(qualifier))
            for fact_id, kind, sample, reason, note, doc, page, analyte, method, value, qualifier in rows]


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


def _text(value: object) -> str | None:
    return None if value is None else str(value)


# ---------- Signing in (D-119, D-127) ----------

@dataclass(frozen=True)
class User:
    user_id: int
    name: str  # initials, such as apc; the practice reviewer is "Practice reviewer"
    role: str  # maintainer, reviewer or practice

    @property
    def initials(self) -> str:
        return "P" if self.role == "practice" else self.name.upper()


def user_for_sign_in(conn: psycopg.Connection, username: str) -> tuple[User, str | None] | None:
    """The account a username names, ignoring capitals, with its password hash; None if there is no such account."""
    row = conn.execute("SELECT id, name, role, password_hash FROM users WHERE lower(name) = lower(%s)",
                       (username.strip(),)).fetchone()
    return None if row is None else (User(int(row[0]), str(row[1]), str(row[2])), _text(row[3]))


def user_by_id(conn: psycopg.Connection, user_id: int) -> User | None:
    row = conn.execute("SELECT id, name, role FROM users WHERE id = %s", (user_id,)).fetchone()
    return None if row is None else User(int(row[0]), str(row[1]), str(row[2]))


def practice_user(conn: psycopg.Connection) -> User | None:
    row = conn.execute("SELECT id, name, role FROM users WHERE role = 'practice' ORDER BY id LIMIT 1").fetchone()
    return None if row is None else User(int(row[0]), str(row[1]), str(row[2]))


# ---------- What Review shows (D-130) ----------

@dataclass(frozen=True)
class RunInfo:
    run_id: int
    status: str
    batch_code: str
    lab: str | None
    practice_of_run_id: int | None
    started_at: datetime
    approved_by: str | None

    @property
    def source_run_id(self) -> int:
        """The run whose facts, results and steps this run shows: itself, or the run a practice copy was made from."""
        return self.practice_of_run_id or self.run_id


def run_info(conn: psycopg.Connection, run_id: int) -> RunInfo | None:
    row = conn.execute(
        "SELECT r.id, r.status, b.batch_code, b.lab, r.practice_of_run_id, r.started_at, u.name FROM runs r "
        "JOIN batches b ON b.id = r.batch_id LEFT JOIN users u ON u.id = r.approved_by WHERE r.id = %s",
        (run_id,)).fetchone()
    if row is None:
        return None
    run, status, batch, lab, practice_of, started, approver = row
    return RunInfo(int(run), str(status), str(batch), _text(lab), None if practice_of is None else int(practice_of),
                   started, _text(approver))


def review_run(conn: psycopg.Connection, batch_code: str) -> RunInfo | None:
    """The batch's run Review shows: its latest real run that has review items and didn't time out."""
    entry = next((e for e in review_queue(conn) if e.batch_code == batch_code), None)
    return None if entry is None else run_info(conn, entry.run_id)


@dataclass(frozen=True)
class RunRow:
    """One rule-read row of a run, as Review's Rows tab and its items show it."""

    result_id: int
    sample_code: str
    analyte: str
    method: str
    value_printed: str | None
    unit: str
    lab_qualifier: str | None
    doc_code: str
    page_number: int


def run_rows(conn: psycopg.Connection, run_id: int) -> list[RunRow]:
    """A run's rows in page order; a practice run shows the rows of the run it copies."""
    rows = conn.execute(
        """
        SELECT x.id, s.sample_code, x.analyte_printed, x.method_printed, x.value_printed, x.unit, x.lab_qualifier,
               d.doc_code, p.page_number
        FROM runs r JOIN results x ON x.run_id = coalesce(r.practice_of_run_id, r.id)
        JOIN samples s ON s.id = x.sample_id JOIN pages p ON p.id = x.page_id JOIN documents d ON d.id = p.document_id
        WHERE r.id = %s ORDER BY p.page_number, x.id
        """, (run_id,)).fetchall()
    return [RunRow(int(rid), str(sample), str(analyte), str(method), _text(value), str(unit), _text(qualifier),
                   str(doc), int(page)) for rid, sample, analyte, method, value, unit, qualifier, doc, page in rows]


def item_result_ids(conn: psycopg.Connection, run_id: int) -> dict[int, int]:
    """The result each spot check covers, by review item."""
    return {int(item): int(result) for item, result in conn.execute(
        "SELECT id, result_id FROM review_items WHERE run_id = %s AND result_id IS NOT NULL", (run_id,)).fetchall()}


@dataclass(frozen=True)
class ContextNote:
    note: str
    written_by: str
    written_at: datetime
    pages: tuple[tuple[str, int], ...]  # (document, page number)


def context_notes(conn: psycopg.Connection, run_id: int) -> dict[int, list[ContextNote]]:
    """The maintainer's notes on a run's items, oldest first, by review item."""
    notes: dict[int, list[ContextNote]] = {}
    for item, note, by, at, pages in conn.execute(
            """
            SELECT c.review_item_id, c.note, u.name, c.written_at,
                   coalesce(array_agg(d.doc_code || ':' || p.page_number ORDER BY d.doc_code, p.page_number)
                            FILTER (WHERE p.id IS NOT NULL), '{}')
            FROM context_notes c JOIN review_items i ON i.id = c.review_item_id JOIN users u ON u.id = c.written_by
            LEFT JOIN context_note_pages cp ON cp.context_note_id = c.id
            LEFT JOIN pages p ON p.id = cp.page_id LEFT JOIN documents d ON d.id = p.document_id
            WHERE i.run_id = %s GROUP BY c.id, u.name ORDER BY c.id
            """, (run_id,)).fetchall():
        cited = tuple((str(ref).split(":")[0], int(str(ref).split(":")[1])) for ref in pages)
        notes.setdefault(int(item), []).append(ContextNote(str(note), str(by), at, cited))
    return notes


def document_urls(conn: psycopg.Connection, doc_codes: list[str]) -> dict[str, str]:
    """Each document's public PDF link, for the documents that are in the catalog."""
    return {str(code): str(url) for code, url in conn.execute(
        "SELECT doc_code, url FROM documents WHERE doc_code = ANY(%s)", (doc_codes,)).fetchall()}


def document_names(conn: psycopg.Connection, doc_codes: list[str]) -> dict[str, tuple[str, str]]:
    """Each catalog document's type and title, such as ("lab_report", "Laboratory Report, SDG C22A016, ...")."""
    return {str(code): (str(kind), str(title)) for code, kind, title in conn.execute(
        "SELECT doc_code, doc_type, title FROM documents WHERE doc_code = ANY(%s)", (doc_codes,)).fetchall()}


def page_id(conn: psycopg.Connection, doc_code: str, page_number: int) -> int | None:
    row = conn.execute("SELECT p.id FROM pages p JOIN documents d ON d.id = p.document_id "
                       "WHERE d.doc_code = %s AND p.page_number = %s", (doc_code, page_number)).fetchone()
    return None if row is None else int(row[0])


def waiting_for_context(conn: psycopg.Connection) -> int:
    """Items on real runs whose latest answer is Can't tell with no context added since: the maintainer's count."""
    row = conn.execute(
        f"""
        WITH newest AS (
            SELECT DISTINCT ON (review_item_id) review_item_id, choice, decided_at FROM decisions
            ORDER BY review_item_id, id DESC
        )
        SELECT count(*) FROM newest
        JOIN review_items i ON i.id = newest.review_item_id JOIN runs ON runs.id = i.run_id
        WHERE newest.choice = 'cant_tell' AND {REAL_RUN} AND runs.status = 'draft'
          AND NOT EXISTS (SELECT 1 FROM context_notes c WHERE c.review_item_id = i.id
                          AND c.written_at > newest.decided_at)
        """).fetchone()
    return int(row[0]) if row else 0


# ---------- What Review saves ----------

def save_answer(conn: psycopg.Connection, item_id: int, user_id: int, choice: str, corrected_value: str | None,
                note: str | None) -> None:
    # clock_timestamp(), not now(): two writes in one transaction still get their real order.
    conn.execute("INSERT INTO decisions (review_item_id, decided_by, choice, corrected_value, note, decided_at) "
                 "VALUES (%s, %s, %s, %s, %s, clock_timestamp())", (item_id, user_id, choice, corrected_value, note))


def save_context(conn: psycopg.Connection, item_id: int, user_id: int, note: str, page_ids: list[int]) -> None:
    with conn.transaction():
        row = conn.execute("INSERT INTO context_notes (review_item_id, written_by, note, written_at) "
                           "VALUES (%s, %s, %s, clock_timestamp()) RETURNING id", (item_id, user_id, note)).fetchone()
        assert row is not None
        for cited in sorted(set(page_ids)):
            conn.execute("INSERT INTO context_note_pages (context_note_id, page_id) VALUES (%s, %s)", (row[0], cited))


def approve_run(conn: psycopg.Connection, run_id: int, user_id: int) -> None:
    conn.execute("UPDATE runs SET status = 'approved', approved_by = %s, approved_at = now() "
                 "WHERE id = %s AND status = 'draft' AND practice_of_run_id IS NULL", (user_id, run_id))
