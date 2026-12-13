"""Queries the Dataset and the export run (slice 3, D-136 to D-141), one function each, with %s parameters only."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import psycopg

from app.rules import Level, Source
from db.queries import REAL_RUN, _text


@dataclass(frozen=True)
class DatasetRun:
    """A run whose rows the Dataset shows: a batch's latest approved run, or, for a batch with none, its draft."""

    run_id: int
    batch_code: str
    status: str  # approved or draft
    approved_by: str | None  # initials, as stored
    approved_at: datetime | None
    model: str
    requests: int
    cost_usd: Decimal | None


def dataset_runs(conn: psycopg.Connection) -> list[DatasetRun]:
    """Each batch's latest approved real run, which stays in the Dataset until a newer one is approved; and for a batch
    with no approved run, its latest draft with review items (the run Review shows), so its rows can be shown as
    waiting for review (D-138). Practice runs and timed-out runs never appear."""
    rows = conn.execute(
        f"""
        WITH approved AS (
            SELECT DISTINCT ON (runs.batch_id) runs.id, runs.batch_id FROM runs
            WHERE {REAL_RUN} AND runs.status = 'approved'
            ORDER BY runs.batch_id, runs.approved_at DESC, runs.id DESC
        ), waiting AS (
            SELECT DISTINCT ON (runs.batch_id) runs.id, runs.batch_id FROM runs
            WHERE {REAL_RUN} AND runs.status = 'draft'
              AND EXISTS (SELECT 1 FROM review_items i WHERE i.run_id = runs.id)
              AND runs.batch_id NOT IN (SELECT batch_id FROM approved)
            ORDER BY runs.batch_id, runs.started_at DESC, runs.id DESC
        )
        SELECT runs.id, b.batch_code, runs.status, u.name, runs.approved_at, runs.model, runs.requests, runs.cost_usd
        FROM runs JOIN batches b ON b.id = runs.batch_id LEFT JOIN users u ON u.id = runs.approved_by
        WHERE runs.id IN (SELECT id FROM approved UNION ALL SELECT id FROM waiting)
        ORDER BY b.batch_code
        """).fetchall()
    return [DatasetRun(int(run), str(batch), str(status), _text(by), at, str(model), int(requests),
                       None if cost is None else Decimal(cost))
            for run, batch, status, by, at, model, requests, cost in rows]


@dataclass(frozen=True)
class BaseRow:
    """One row as the code read it, with its sample, location and batch: what the Dataset starts from."""

    result_id: int
    batch_code: str
    lab: str | None
    agency: str
    flushing_stage: int
    sample_code: str
    sample_type: str | None
    sampling_condition: str | None
    collected_on: date | None
    location_status: str
    location_code: str | None
    address: str | None
    location_type: str | None
    coordinate_source: str | None
    latitude: float | None
    longitude: float | None
    location_doc: str | None  # the page that places the sample at its location (DOC-0005)
    location_page: int | None
    analyte: str
    cas_number: str | None
    analyte_printed: str
    method_printed: str
    method_used: str | None
    value: Decimal | None
    value_printed: str | None
    unit: str
    mdl: Decimal | None
    mrl: Decimal | None
    lab_qualifier: str | None
    validator_qualifier: str | None
    doc_code: str
    page_number: int
    pdf_url: str


def _decimal(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def base_rows(conn: psycopg.Connection, run_id: int) -> list[BaseRow]:
    """A run's rows in page order, each with everything its sample, location and batch add. A practice run shows the
    rows of the run it copies (D-122)."""
    rows = conn.execute(
        """
        SELECT x.id, b.batch_code, b.lab, b.agency, b.flushing_stage,
               s.sample_code, s.sample_type, s.sampling_condition, s.collected_on, s.location_status,
               l.location_code, l.address, l.location_type, l.coordinate_source, l.latitude, l.longitude,
               ld.doc_code, lp.page_number,
               a.standard_name, a.cas_number, x.analyte_printed, x.method_printed, x.method_used,
               x.value, x.value_printed, x.unit, x.mdl, x.mrl, x.lab_qualifier, x.validator_qualifier,
               d.doc_code, p.page_number, d.url
        FROM runs r
        JOIN results x ON x.run_id = coalesce(r.practice_of_run_id, r.id)
        JOIN runs src ON src.id = x.run_id JOIN batches b ON b.id = src.batch_id
        JOIN samples s ON s.id = x.sample_id
        LEFT JOIN locations l ON l.id = s.location_id
        LEFT JOIN pages lp ON lp.id = s.location_page_id LEFT JOIN documents ld ON ld.id = lp.document_id
        JOIN analytes a ON a.id = x.analyte_id
        JOIN pages p ON p.id = x.page_id JOIN documents d ON d.id = p.document_id
        WHERE r.id = %s ORDER BY p.page_number, x.id
        """, (run_id,)).fetchall()
    return [BaseRow(int(r[0]), str(r[1]), _text(r[2]), str(r[3]), int(r[4]), str(r[5]), _text(r[6]), _text(r[7]),
                    r[8], str(r[9]), _text(r[10]), _text(r[11]), _text(r[12]), _text(r[13]),
                    None if r[14] is None else float(r[14]), None if r[15] is None else float(r[15]),
                    _text(r[16]), None if r[17] is None else int(r[17]), str(r[18]), _text(r[19]), str(r[20]),
                    str(r[21]), _text(r[22]), _decimal(r[23]), _text(r[24]), str(r[25]), _decimal(r[26]),
                    _decimal(r[27]), _text(r[28]), _text(r[29]), str(r[30]), int(r[31]), str(r[32]))
            for r in rows]


def answered_count(conn: psycopg.Connection, run_id: int) -> int:
    """How many of a run's review items have an answer: manifest.csv's decision_count (D-141)."""
    row = conn.execute("SELECT count(DISTINCT d.review_item_id) FROM review_items i "
                       "JOIN decisions d ON d.review_item_id = i.id WHERE i.run_id = %s", (run_id,)).fetchone()
    return int(row[0]) if row else 0


def printed_levels(conn: psycopg.Connection) -> dict[str, list[Level]]:
    """Every screening level printed for an analyte (R11), by the analyte's standard name in lower case, each with its
    page (D-140, D-142)."""
    levels: dict[str, list[Level]] = {}
    for name, value, unit, basis, doc, page in conn.execute(
            "SELECT a.standard_name, l.value, l.unit, l.basis, d.doc_code, p.page_number FROM printed_levels l "
            "JOIN analytes a ON a.id = l.analyte_id JOIN pages p ON p.id = l.page_id "
            "JOIN documents d ON d.id = p.document_id ORDER BY a.standard_name, l.id").fetchall():
        levels.setdefault(str(name).lower(), []).append(Level(Decimal(value), str(unit), str(basis),
                                                              Source(str(doc), int(page))))
    return levels
