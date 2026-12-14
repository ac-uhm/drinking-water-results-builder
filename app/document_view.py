"""What the document page shows for one page of a document read for a batch (the canvas board V1Document).

Plain Python: the route in app/main.py fetches the stored page and renders what this returns.
"""

import re
from dataclasses import dataclass

from app.readers import LayoutError, as_words
from app.readers.philis import ResultRow, read_results
from app.rules import read_as
from db.queries import BatchDocument, StoredPage

# The batches whose lab layout has a reader, and the phrase that heads their first results page.
# Every other batch's pages are shown without rows (v1 reads C22A016 only, D-073).
PHILIS_BATCHES = {"C22A016"}
PHILIS_RESULTS_HEADING = "ORGANIC ANALYSIS"

ROLE_LABELS = {"lab_report": "Lab report", "validation_report": "Validation report",
               "review_report": "Data review report", "validated_table": "Validated table"}
BOX_PADDING = 1.5  # points added around a row's words, so the box doesn't touch the text


@dataclass(frozen=True)
class RowView:
    n: int
    side: str  # "nb-right" puts the number on the right; numbers alternate sides so neighbours never overlap
    analyte: str
    read_as: str
    x: float  # the box, in percent of the page
    y: float
    w: float
    h: float


def tab_label(document: BatchDocument) -> str:
    """The tab's name: the document's role, with its package level when the title gives one."""
    label = ROLE_LABELS.get(document.role, document.role)
    level = re.search(r"\bLevel (\d)\b", document.title)
    return f"{label} (Level {level.group(1)})" if document.role == "lab_report" and level else label


def start_heading(batch_code: str, document: BatchDocument) -> str | None:
    """The heading of the page a document opens on, when it isn't page 1: a read lab report opens at its results."""
    return PHILIS_RESULTS_HEADING if batch_code in PHILIS_BATCHES and document.role == "lab_report" else None


def rows_on_page(batch_code: str, page: StoredPage) -> list[ResultRow]:
    """The result rows a reader finds on the page; none when the batch has no reader or the page has no table."""
    if batch_code not in PHILIS_BATCHES or not page.words:
        return []
    try:
        return read_results(as_words(page.words))
    except LayoutError:
        return []


def row_views(rows: list[ResultRow], width: float, height: float) -> list[RowView]:
    """Every row's box spans the whole table, as on the canvas board, so the boxes line up."""
    if not rows:
        return []
    x0 = min(row.box[0] for row in rows)
    x1 = max(row.box[2] for row in rows)
    views = []
    for n, row in enumerate(rows, start=1):
        _, y0, _, y1 = row.box
        views.append(RowView(
            n=n, side="nb-right" if n % 2 == 0 else "", analyte=row.analyte_printed,
            read_as=read_as(row.value_printed, row.unit, row.qualifier_printed),
            x=round((x0 - BOX_PADDING) / width * 100, 2), y=round((y0 - BOX_PADDING) / height * 100, 2),
            w=round((x1 - x0 + 2 * BOX_PADDING) / width * 100, 2), h=round((y1 - y0 + 2 * BOX_PADDING) / height * 100, 2)))
    return views


def page_heading(rows: list[ResultRow], page_number: int) -> tuple[str, str]:
    """The small section line and the heading above "From this page"."""
    if not rows:
        return "", f"p. {page_number}"
    first = rows[0]
    if first.method_printed.startswith("TOC"):
        return first.method_printed, f"TOC result for {first.sample_code}"
    return first.method_printed, f"Results for {first.sample_code}"


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def selected_row(rows: list[ResultRow], sample: str, analyte: str) -> int | None:
    """The number of the row a link asked for (its sample and analyte as printed), so the page opens with it found."""
    if not sample or not analyte:
        return None
    return next((n for n, row in enumerate(rows, start=1)
                 if row.sample_code == sample and row.analyte_printed == analyte), None)


def document_context(batch_code: str, documents: list[BatchDocument], document: BatchDocument,
                     page: StoredPage, rows: list[ResultRow], sample: str = "", analyte: str = "") -> dict[str, object]:
    """Everything the document template needs for one page; sample and analyte name a row to open with found."""
    number = page.page_number
    base = f"/batches/{batch_code}/documents/{document.doc_code}"
    views = row_views(rows, page.width, page.height) if page.width and page.height else []
    section, heading = page_heading(rows, number)
    return {
        "batch_code": batch_code,
        "tabs": [{"label": tab_label(d), "href": f"/batches/{batch_code}/documents/{d.doc_code}",
                  "selected": d.doc_code == document.doc_code} for d in documents],
        "tab_label": tab_label(document),
        "title": document.title,
        "doc_code": document.doc_code,
        "pages": document.page_count,
        "page": number,
        "prev_href": f"{base}?page={number - 1}" if number > 1 else None,
        "next_href": f"{base}?page={number + 1}" if number < document.page_count else None,
        "page_href": base,
        "pdf_url": f"{document.url}#page={number}",
        "img_url": f"/documents/{document.doc_code}/pages/{number}.jpg" if page.has_image else None,
        "alt": f"{document.doc_code} p. {number}" + (f", with the {plural(len(views), 'line', 'lines')} read marked"
                                                      if views else ""),
        "section": section,
        "heading": heading,
        "rows": views,
        "selected": selected_row(rows, sample, analyte) if views else None,
        "row_count": plural(len(views), "row", "rows") + " read from this page",
        "is_scanned": page.has_text is False,
        "is_empty": not views,
    }
