"""Read the catalog and prepared results for Explore."""

from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row


def batches(conn: psycopg.Connection) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT b.batch_code, b.agency, coalesce(b.lab, 'Lab not yet confirmed') AS lab, b.flushing_stage,
              (SELECT count(*) FROM batch_documents bd WHERE bd.batch_id=b.id) AS documents,
              (SELECT count(DISTINCT x.sample_id) FROM results x WHERE x.run_id=r.id) AS samples,
              (SELECT count(DISTINCT s.location_id) FROM results x JOIN samples s ON s.id=x.sample_id
               WHERE x.run_id=r.id AND s.location_status='located') AS homes,
              (SELECT p.text FROM batch_documents bd JOIN documents d ON d.id=bd.document_id
               JOIN pages p ON p.document_id=d.id AND p.page_number=1
               WHERE bd.batch_id=b.id AND bd.role='lab_report' ORDER BY d.doc_code LIMIT 1) AS lab_text,
              r.status, u.name AS approved_by, r.approved_at,
              (SELECT count(*) FROM review_items i WHERE i.run_id=r.id) AS review_items,
              (SELECT min(s.collected_on) FROM results x JOIN samples s ON s.id=x.sample_id
               WHERE x.run_id=r.id) AS first_date,
              (SELECT max(s.collected_on) FROM results x JOIN samples s ON s.id=x.sample_id
               WHERE x.run_id=r.id) AS last_date,
              (SELECT d.doc_code || '?page=' || p.page_number FROM results x
               JOIN pages p ON p.id=x.page_id JOIN documents d ON d.id=p.document_id
               JOIN samples s ON s.id=x.sample_id WHERE x.run_id=r.id AND s.collected_on IS NOT NULL
               ORDER BY s.collected_on, p.page_number LIMIT 1) AS date_source,
              (SELECT d.doc_code || '?page=' || p.page_number FROM results x
               JOIN pages p ON p.id=x.page_id JOIN documents d ON d.id=p.document_id
               JOIN samples s ON s.id=x.sample_id WHERE x.run_id=r.id AND s.collected_on IS NOT NULL
               ORDER BY s.collected_on DESC, p.page_number LIMIT 1) AS last_date_source
            FROM batches b
            LEFT JOIN LATERAL (SELECT * FROM runs WHERE batch_id=b.id AND practice_of_run_id IS NULL
                               ORDER BY started_at DESC, id DESC LIMIT 1) r ON true
            LEFT JOIN users u ON u.id=r.approved_by ORDER BY b.batch_code
        """)
        rows = list(cur.fetchall())
        for row in rows:
            if row['lab'] == 'Lab not yet confirmed':
                page = (row.pop('lab_text') or '').lower()
                for name in ('Weck Laboratories', 'Eurofins', 'SGS North America', 'ASSET Laboratories'):
                    if name.lower() in page:
                        row['lab'] = name
                        break
            else:
                row.pop('lab_text')
        return rows


def display_date(value: object) -> str:
    if value is None:
        return ''
    try:
        parsed = date.fromisoformat(str(value))
    except ValueError:
        return str(value)
    return f'{parsed.day} {parsed:%b %Y}'


def documents(conn: psycopg.Connection, batch_code: str | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        if batch_code is None:
            cur.execute("""SELECT d.doc_code, d.title, d.url, d.doc_type, d.date_as_listed, d.page_count
                           FROM documents d WHERE NOT EXISTS
                           (SELECT 1 FROM batch_documents bd WHERE bd.document_id=d.id) ORDER BY d.doc_code""")
        else:
            cur.execute("""SELECT d.doc_code, d.title, d.url, d.doc_type, d.date_as_listed, d.page_count,
                           bd.role, d.duplicate_of, EXISTS (SELECT 1 FROM pages p WHERE p.document_id=d.id) AS has_page,
                           EXISTS (SELECT 1 FROM pages p JOIN page_images i ON i.page_id=p.id
                                   WHERE p.document_id=d.id AND p.page_number=1 AND i.kind='page') AS has_image,
                           EXISTS (SELECT 1 FROM pages p JOIN results x ON x.page_id=p.id
                                   JOIN runs r ON r.id=x.run_id
                                   WHERE p.document_id=d.id AND r.batch_id=b.id
                                   AND r.practice_of_run_id IS NULL) AS read_results
                           FROM batch_documents bd JOIN batches b ON b.id=bd.batch_id
                           JOIN documents d ON d.id=bd.document_id WHERE b.batch_code=%s
                           ORDER BY bd.role, d.doc_code""", (batch_code,))
        found = list(cur.fetchall())
        if batch_code is not None:
            cur.execute("""SELECT DISTINCT d.doc_code, d.title, d.url, d.doc_type, d.date_as_listed, d.page_count,
                           'shared' AS role, d.duplicate_of, false AS has_page, false AS has_image, false AS read_results
                           FROM batches b JOIN runs r ON r.batch_id=b.id
                           JOIN results x ON x.run_id=r.id JOIN samples s ON s.id=x.sample_id
                           JOIN pages p ON p.id=s.location_page_id JOIN documents d ON d.id=p.document_id
                           WHERE b.batch_code=%s AND r.practice_of_run_id IS NULL
                           AND NOT EXISTS (SELECT 1 FROM batch_documents bd
                                           WHERE bd.batch_id=b.id AND bd.document_id=d.id)""", (batch_code,))
            found.extend(cur.fetchall())
        return found


def why(conn: psycopg.Connection, batch_code: str) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT DISTINCT ON (s.id) s.sample_code, s.sample_type, s.location_status,
                       d.doc_code, p.page_number
                       FROM batches b JOIN runs r ON r.batch_id=b.id
                       JOIN results x ON x.run_id=r.id JOIN samples s ON s.id=x.sample_id
                       LEFT JOIN facts f ON f.run_id=r.id AND f.sample_id=s.id AND f.kind='sample_type'
                       JOIN pages p ON p.id=coalesce(f.page_id, x.page_id) JOIN documents d ON d.id=p.document_id
                       WHERE b.batch_code=%s AND r.practice_of_run_id IS NULL
                       AND r.id=(SELECT id FROM runs WHERE batch_id=b.id AND practice_of_run_id IS NULL
                                 ORDER BY started_at DESC, id DESC LIMIT 1)
                       AND ((s.sample_type='trip_blank' AND f.id IS NOT NULL)
                            OR s.location_status='not_in_navy_results_table')
                       ORDER BY s.id, p.page_number""", (batch_code,))
        return list(cur.fetchall())
