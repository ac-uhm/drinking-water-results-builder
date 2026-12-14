"""The peek pop-up (D-156): one page of a document with the value's line boxed, a one-line caption, and a way to open
the whole page, so nobody leaves their task to check a source.

Plain Python: the route in app/main.py renders what peek_context returns into templates/_peek_body.html, and
static/peek.js shows it in a dialog. A box is drawn only where the app itself places it from the page's stored words:
a results row or a limits row as the PHILIS reader finds it, DOC-0005's level row as its reader lays it out, or the
lines that print a term such as a sample ID (the way Review boxes a fact's page). Nothing the browser sends is drawn
as a box. A value the app can't place shows the page with no box, and says so.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlencode

import psycopg

from app.document_view import BOX_PADDING, PHILIS_BATCHES, row_views, rows_on_page
from app.readers import LayoutError, Word, as_words
from app.readers.levels import BASES, NUMBER
from app.readers.philis import read_limits
from app.report_passages import passage_text
from app.report_tables import printed_rows
from db import queries
from db.queries import StoredPage


@dataclass(frozen=True)
class Find:
    """What to box on the page. The first that applies is used: a results row (sample and analyte), a limits row
    (method and analyte), DOC-0005's level row (level: the analyte as DOC-0005 prints it), or the lines printing any
    of the terms. With across, a term's box runs along its printed table row (a validator's row: sample, result,
    qualifier and reason); with whole, it takes in the term's whole paragraph (a sentence over several lines)."""

    sample: str = ""
    analyte: str = ""
    method: str = ""
    level: str = ""
    terms: tuple[str, ...] = ()
    across: bool = False
    whole: bool = False
    passage: int | None = None

    def pairs(self) -> list[tuple[str, str]]:
        named = [("sample", self.sample), ("analyte", self.analyte), ("method", self.method), ("level", self.level)]
        flags = [("across", "1")] * self.across + [("whole", "1")] * self.whole
        if self.passage is not None:
            flags.append(("passage", str(self.passage)))
        return [(k, v) for k, v in named if v] + [("term", t) for t in self.terms if t] + flags


@dataclass(frozen=True)
class Box:
    x: float  # in percent of the page
    y: float
    w: float
    h: float


def peek_url(doc_code: str, page_number: int, batch_code: str, find: Find, label: str) -> str:
    """The address peek.js fetches for one value: its page, its batch, what to box and the caption's words."""
    pairs = [("batch", batch_code)] + find.pairs() + ([("label", label)] if label else [])
    return f"/peek/{doc_code}/{page_number}?" + urlencode(pairs)


def ask_from(params: dict[str, list[str]]) -> tuple[str, Find, str]:
    """The batch, what to box and the caption's words, read back from a peek address."""
    def one(name: str) -> str:
        return (params.get(name) or [""])[-1].strip()

    terms = tuple(t.strip() for t in params.get("term", []) if t.strip())
    passage = one("passage")
    return one("batch"), Find(one("sample"), one("analyte"), one("method"), one("level"), terms,
                              one("across") == "1", one("whole") == "1",
                              int(passage) if re.fullmatch(r"[1-9][0-9]{0,5}", passage) else None), one("label")


# ---------- Placing boxes from the page's stored words ----------

def _percent(box: tuple[float, float, float, float], page: StoredPage) -> Box:
    x0, y0, x1, y1 = box
    width, height = page.width or 1, page.height or 1
    return Box(round((x0 - BOX_PADDING) / width * 100, 2), round((y0 - BOX_PADDING) / height * 100, 2),
               round((x1 - x0 + 2 * BOX_PADDING) / width * 100, 2), round((y1 - y0 + 2 * BOX_PADDING) / height * 100, 2))


Extent = tuple[float, float, float, float]


def _around(words: list[Word]) -> Extent:
    return (min(w[0] for w in words), min(w[1] for w in words), max(w[2] for w in words), max(w[3] for w in words))


def _lines(words: list[Word], whole: bool = False) -> list[tuple[str, Extent]]:
    """The page's printed lines in reading order, each with its text and the box around its words; with whole, its
    paragraphs (the reader's blocks) instead."""
    grouped: dict[tuple[int, int], list[Word]] = {}
    for word in words:
        grouped.setdefault((word[5], 0 if whole else word[6]), []).append(word)
    return [(" ".join(w[4] for w in line), _around(line)) for line in grouped.values()]


def _along(words: list[Word], line: Extent) -> Extent:
    """A line widened to its whole printed row: every word whose middle is level with it."""
    row = [w for w in words if line[1] <= (w[1] + w[3]) / 2 <= line[3]]
    return _around(row)


def row_boxes(batch_code: str, page: StoredPage, sample: str, analyte: str) -> list[Box]:
    """The results row of one sample and analyte, boxed as the document page boxes it."""
    rows = rows_on_page(batch_code, page)
    if not rows or not page.width or not page.height:
        return []
    return [Box(v.x, v.y, v.w, v.h) for row, v in zip(rows, row_views(rows, page.width, page.height), strict=True)
            if row.sample_code == sample and row.analyte_printed == analyte]


def limit_boxes(batch_code: str, page: StoredPage, method: str, analyte: str) -> list[Box]:
    """The row of a limits page that prints one method's MDL and MRL for an analyte."""
    if batch_code not in PHILIS_BATCHES or not page.words:
        return []
    try:
        limits = read_limits(as_words(page.words))
    except LayoutError:
        return []
    return [_percent(limit.box, page) for limit in limits
            if limit.method_printed == method and limit.analyte_printed == analyte]


def level_boxes(page: StoredPage, name: str) -> list[Box]:
    """DOC-0005's row for an analyte: its name, its level and the level's basis, which the page prints as three cells
    in a row (app/readers/levels.py). Boxed only when the page prints that name once, as a level row."""
    lines = _lines(as_words(page.words))
    found = [i for i, (text, _) in enumerate(lines[:-2]) if text.casefold() == name.casefold()
             and (NUMBER.fullmatch(lines[i + 1][0]) or lines[i + 1][0] == "--")
             and lines[i + 2][0] in (*BASES, "--")]
    if len(found) != 1:
        return []
    cells = [box for _, box in lines[found[0]:found[0] + 3]]
    return [_percent((min(b[0] for b in cells), min(b[1] for b in cells), max(b[2] for b in cells),
                      max(b[3] for b in cells)), page)]


def _pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w.-]){re.escape(term)}(?![\w-])", re.IGNORECASE)


def _wrapped(words: list[Word], pattern: re.Pattern[str]) -> list[Extent]:
    """A term the page prints over two lines of one cell, such as "1502 Buttonwood" above "Place": only its words."""
    blocks: dict[int, list[Word]] = {}
    for word in words:
        blocks.setdefault(word[5], []).append(word)
    found = []
    for block in blocks.values():
        starts, text = [], ""
        for word in block:
            starts.append(len(text))
            text += word[4] + " "
        for match in pattern.finditer(text):
            hit = [w for w, at in zip(block, starts, strict=True) if match.start() <= at < match.end()]
            if hit:
                found.append(_around(hit))
    return found


def term_boxes(page: StoredPage, terms: tuple[str, ...], across: bool = False, whole: bool = False) -> list[Box]:
    """Each line that prints one of the terms as whole words, such as a sample ID or "HACH Method 10267"; across
    widens it to its table row, whole takes its paragraph. A term no single line prints is looked for across the
    lines of each cell, and only its own words are boxed."""
    words = as_words(page.words)
    lines = _lines(words, whole)
    found: list[Extent] = []
    for term in filter(None, terms):
        pattern = _pattern(term)
        hits = [box for text, box in lines if pattern.search(text)] or _wrapped(words, pattern)
        found += [box for box in hits if box not in found]
    return [_percent(_along(words, box) if across else box, page) for box in found]


def boxes_for(batch_code: str, page: StoredPage, find: Find) -> list[Box]:
    if not page.words or not page.width or not page.height:
        return []
    if find.sample and find.analyte:
        return row_boxes(batch_code, page, find.sample, find.analyte)
    if find.method and find.analyte:
        return limit_boxes(batch_code, page, find.method, find.analyte)
    if find.level:
        return level_boxes(page, find.level)
    return term_boxes(page, find.terms, find.across, find.whole)


def report_boxes(page: StoredPage, passage: str) -> list[Box]:
    """Place a stored excerpt only where its full word sequence occurs once on the page."""
    tokens = re.findall(r"\w+", passage.casefold())
    if not tokens or not page.words or not page.width or not page.height:
        return []
    words = as_words(page.words)
    rows = [row for row in printed_rows(words) if row.text == passage]
    if len(rows) == 1:
        return [_percent(_around(rows[0].words), page)]
    indexed = [(token, w) for w in words for token in re.findall(r"\w+", w[4].casefold())]
    text = " " + " ".join(token for token, _ in indexed) + " "
    needle = " " + " ".join(tokens) + " "
    start = text.find(needle)
    if start < 0 or text.find(needle, start + 1) >= 0:
        return []
    index = text.count(" ", 0, start)
    words = list(dict.fromkeys(word for _, word in indexed[index:index + len(tokens)]))
    return [_percent(box, page) for _, box in _lines(words, whole=True)]


def _peek_boxes(conn: psycopg.Connection, doc: str, number: int, batch: str, page: StoredPage,
                find: Find) -> list[Box]:
    if find.passage is not None:
        return report_boxes(page, passage_text(conn, doc, number, find.passage))
    return boxes_for(batch, page, find)


# ---------- The pop-up ----------

def peek_context(conn: psycopg.Connection, doc_code: str, page_number: int, batch_code: str, find: Find,
                 label: str) -> dict[str, object] | None:
    """What the pop-up shows for one value, or None for a document that isn't in the catalog."""
    url = queries.document_urls(conn, [doc_code]).get(doc_code)
    if url is None:
        return None
    page = queries.document_page(conn, doc_code, page_number)
    read_for_batch = bool(batch_code) and any(d.doc_code == doc_code for d in queries.batch_documents(conn, batch_code))
    has_picture = page is not None and page.has_image
    boxes = _peek_boxes(conn, doc_code, page_number, batch_code, page, find) if page is not None and has_picture else []
    if read_for_batch and has_picture:
        row = [("sample", find.sample), ("analyte", find.analyte)] if find.sample and find.analyte else []
        open_href, open_label = (f"/batches/{batch_code}/documents/{doc_code}?"
                                 + urlencode([("page", str(page_number)), *row])), "Open the page"
    else:
        open_href, open_label = f"{url}#page={page_number}", "Open the PDF"
    code = f"{doc_code} p. {page_number}"
    return {
        "code": code,
        "label": label,
        "img_url": f"/documents/{doc_code}/pages/{page_number}.jpg" if has_picture else None,
        "alt": f"{code}, with the source boxed" if boxes else code,
        "boxes": boxes,
        "not_placed": has_picture and bool(find.pairs()) and not boxes,
        "source_kind": "passage" if find.passage is not None else "value",
        "pdf_preview": open_href if find.passage is not None and not has_picture else "",
        "focus": _centre(boxes),
        "crop": crop(page, boxes) if page is not None else (0.0, 100.0),
        "open_href": open_href,
        "open_label": open_label,
        "is_pdf": open_label == "Open the PDF",
    }


CROP = 60.0  # a wide page shows this share of its width around the boxes, so its small print stays readable


def crop(page: StoredPage, boxes: list[Box]) -> tuple[float, float]:
    """The part of the page's width the pop-up shows, as (left, width) in percent; it fills the pop-up's width, so
    there is never a sideways scrollbar. A tall page shows all of its width; a wide one, such as DOC-0005's tables,
    the 60% around its boxes; a wide page with no box, all of it."""
    if not boxes or not page.width or not page.height or page.width <= page.height:
        return (0.0, 100.0)
    x0, x1 = min(b.x for b in boxes), max(b.x + b.w for b in boxes)
    width = min(100.0, max(CROP, x1 - x0 + 10))
    left = min(max(0.0, (x0 + x1) / 2 - width / 2), 100.0 - width)
    return (round(left, 2), round(width, 2))


def _centre(boxes: list[Box]) -> tuple[float, float]:
    """Where the view scrolls to: the middle of the boxes, or the top of the page when nothing is boxed."""
    if not boxes:
        return (50.0, 0.0)
    x0, y0 = min(b.x for b in boxes), min(b.y for b in boxes)
    x1, y1 = max(b.x + b.w for b in boxes), max(b.y + b.h for b in boxes)
    return (round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2))
