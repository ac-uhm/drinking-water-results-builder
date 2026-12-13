"""A batch's rule-read rows: every result row on its lab report's results pages, with the limits that apply.

v1 reads C22A016 (D-073). Its lab report has two copies, Level 2 Revision 2 (DOC-0041) and Level 4
Revision 1 (DOC-0042); the plan reads DOC-0041, and comparing the copies row by row (R2) comes later.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg

from app.readers import LayoutError, as_words
from app.readers.philis import LimitRow, ResultRow, page_kind, read_limits, read_results

READ_COPY = {"C22A016": "DOC-0041"}

# Limits set by a decision instead of the printed limits page. C22A016's TOC was run by HACH 10267, not the
# 415.3 printed (DOC-0041 p. 2, R14): its MRL is the instrument's floor, 1.5 mg/L, from that statement (D-028),
# and its MDL stays blank until the reviewer answers round 3, row 9 (the 0.200 printed on p. 37 is 415.3's).
DECIDED_LIMITS: dict[tuple[str, str], tuple[Decimal | None, Decimal | None]] = {
    ("C22A016", "TOC by 415.3"): (None, Decimal("1.5")),
}
# Where a decided limit comes from, for the link on screen: the page and the decision.
DECIDED_LIMIT_SOURCES = {("C22A016", "TOC by 415.3"): ("DOC-0041", 2, "D-028")}


@dataclass(frozen=True)
class BatchRow:
    page_id: int
    page_number: int
    layout: str  # the results page's layout: "organic" (the VOC pages) or "inorganic" (the TOC pages)
    row: ResultRow
    mdl: Decimal | None
    mrl: Decimal | None


def _number(printed: str) -> Decimal | None:
    return Decimal(printed) if re.fullmatch(r"\d+(\.\d+)?", printed.strip()) else None


def collected_on(sampled_printed: str) -> date | None:
    """The "Sampled:" date on a PHILIS results page, such as 01/13/22."""
    match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{2})", sampled_printed.strip())
    return date(2000 + int(match.group(3)), int(match.group(1)), int(match.group(2))) if match else None


def limits_for(batch_code: str, row: ResultRow, printed: dict[tuple[str, str], LimitRow]) -> tuple[
        Decimal | None, Decimal | None]:
    decided = DECIDED_LIMITS.get((batch_code, row.method_printed))
    if decided is not None:
        return decided
    limit = printed.get((row.method_printed, row.analyte_printed))
    if limit is None or limit.unit != row.unit:
        return None, None
    return _number(limit.mdl_printed), _number(limit.mrl_printed)


def limit_pages(conn: psycopg.Connection, batch_code: str) -> dict[tuple[str, str], int]:
    """The page of the read copy that prints each (method, analyte)'s MDL and MRL, so the Dataset links them."""
    doc_code = READ_COPY.get(batch_code)
    if doc_code is None:
        return {}
    pages: dict[tuple[str, str], int] = {}
    for number, words in conn.execute(
            "SELECT p.page_number, p.words FROM pages p JOIN documents d ON d.id = p.document_id "
            "WHERE d.doc_code = %s AND p.words IS NOT NULL ORDER BY p.page_number", (doc_code,)).fetchall():
        page = as_words(words)
        if page_kind(page) != "limits":
            continue
        try:
            pages.update({(limit.method_printed, limit.analyte_printed): int(number) for limit in read_limits(page)})
        except LayoutError:
            continue
    return pages


def read_batch_rows(conn: psycopg.Connection, batch_code: str) -> list[BatchRow]:
    """Every result row of the batch's read copy, in page order; none for a batch without a reader."""
    doc_code = READ_COPY.get(batch_code)
    if doc_code is None:
        return []
    stored = conn.execute(
        "SELECT p.id, p.page_number, p.words FROM pages p JOIN documents d ON d.id = p.document_id "
        "WHERE d.doc_code = %s AND p.words IS NOT NULL ORDER BY p.page_number", (doc_code,)).fetchall()
    found: list[tuple[int, int, str, ResultRow]] = []
    printed: dict[tuple[str, str], LimitRow] = {}
    for page_id, number, words in stored:
        page = as_words(words)
        kind = page_kind(page)
        try:
            if kind in ("organic", "inorganic"):
                found.extend((int(page_id), int(number), kind, row) for row in read_results(page))
            elif kind == "limits":
                printed.update({(limit.method_printed, limit.analyte_printed): limit for limit in read_limits(page)})
        except LayoutError:
            continue
    return [BatchRow(page_id, number, layout, row, *limits_for(batch_code, row, printed))
            for page_id, number, layout, row in found]
