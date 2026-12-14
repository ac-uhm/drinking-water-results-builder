"""The report prose indexed for Explore (D-171)."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import psycopg
from psycopg.rows import class_row

from app.readers import as_words
from app.report_tables import printed_rows

MIN_WORDS = 100
TARGET_WORDS = 210
MAX_WORDS = 300
REPORT_TYPES = {"lab_report": "Lab report", "validation_report": "Validation report",
                "review_report": "Data review report"}
NARRATIVE = re.compile(r"(?im)^\s*[\w /-]*\bnarrative\b(?:\s*\([\w -]+\))?\s*$")
LAB_NON_PROSE = re.compile(r"\b(?:table of contents|abbreviations and definitions|organic analysis)\b", re.IGNORECASE)
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=(?:[\w\"“(]))")


@dataclass(frozen=True)
class PageText:
    page_id: int
    doc_code: str
    page_number: int
    text: str
    roles: list[str]
    words: list[list[Any]] | None


@dataclass(frozen=True)
class Passage:
    page_id: int
    doc_code: str
    page_number: int
    number: int
    text: str
    digest: str

    @property
    def slot(self) -> tuple[int, int]:
        return self.page_id, self.number


def lab_narrative(text: str) -> bool:
    lead = text[:300]
    return bool(NARRATIVE.search(lead)) and not LAB_NON_PROSE.search(lead)


def _units(text: str) -> Iterator[str]:
    for paragraph in PARAGRAPH_BREAK.split(text.strip()):
        if len(paragraph.split()) <= MAX_WORDS:
            if paragraph.strip():
                yield paragraph.strip()
            continue
        for sentence in SENTENCE_BREAK.split(paragraph):
            words = list(re.finditer(r"\S+", sentence))
            for start in range(0, len(words), TARGET_WORDS):
                yield sentence[words[start].start():words[min(start + TARGET_WORDS, len(words)) - 1].end()]


def split_passages(text: str) -> list[str]:
    """Keep paragraph/sentence boundaries when possible and attach a short tail when it fits."""
    chunks: list[tuple[list[str], int]] = []
    parts: list[str] = []
    words = 0
    for part in _units(text):
        count = len(part.split())
        if parts and (words + count > MAX_WORDS or words >= TARGET_WORDS):
            chunks.append((parts, words))
            parts, words = [], 0
        parts.append(part)
        words += count
    if chunks and words < MIN_WORDS and chunks[-1][1] + words <= MAX_WORDS:
        chunks[-1][0].extend(parts)
    elif parts:
        chunks.append((parts, words))
    return ["\n\n".join(parts) for parts, _ in chunks]


def stored_passages(conn: psycopg.Connection) -> Iterator[Passage]:
    """Only original batch reports, with lab reports limited to narrative pages."""
    pages = conn.cursor(row_factory=class_row(PageText)).execute("""
        SELECT p.id AS page_id, d.doc_code, p.page_number, p.text, p.words, array_agg(DISTINCT bd.role) AS roles
        FROM pages p
        JOIN documents d ON d.id = p.document_id
        JOIN batch_documents bd ON bd.document_id = d.id
        WHERE d.duplicate_of IS NULL AND bd.role = ANY(%s) AND btrim(p.text) <> ''
          AND (bd.role <> 'lab_report' OR left(p.text, 300) ILIKE '%%narrative%%')
        GROUP BY p.id, d.doc_code
        ORDER BY d.doc_code, p.page_number
        """, (list(REPORT_TYPES),))
    for page in pages:
        if page.roles == ["lab_report"] and not lab_narrative(page.text):
            continue
        rows = printed_rows(as_words(page.words or [])) if page.roles != ["lab_report"] else []
        chunks = [row.text for row in rows] if rows else split_passages(page.text)
        if rows and (extra := re.search(r"Additional Comments and/or Issues:.*", page.text, re.DOTALL)):
            chunks.extend(split_passages(extra[0]))
        for number, text in enumerate(chunks, start=1):
            yield Passage(page.page_id, page.doc_code, page.page_number, number, text,
                          sha256(text.encode("utf-8")).hexdigest())


def passage_text(conn: psycopg.Connection, doc_code: str, page_number: int, number: int) -> str:
    row = conn.execute("""
        SELECT s.text FROM passages s JOIN pages p ON p.id = s.page_id JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = %s AND p.page_number = %s AND s.passage_number = %s
        """, (doc_code, page_number, number)).fetchone()
    return str(row[0]) if row else ""
