"""Recover report rows from the positions of printed headers and item identifiers."""

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import median

from app.readers import Word

CHECKLIST = ("ANMCODE", "Item_Number", "Review_Questions", "Yes/No/NA", "Comment")
SAMPLE = re.compile(r"\d{6}-I1-[A-Z]+\d+")
NUMBERED = re.compile(r"\d{1,2}\.\d{1,2}(?:\.\d{1,2})?")
QUESTION = {"are", "did", "do", "does", "has", "have", "is", "was", "were"}
QUALIFIER = re.compile(r"(?:[JUR]|UJ)[+-]?")
METHOD_CODE = re.compile(r"[A-Z][\d.]+[A-Z\d.]*")


@dataclass(frozen=True)
class PrintedRow:
    text: str
    words: list[Word]


def _text(words: list[Word]) -> str:
    lines: dict[tuple[int, int], list[Word]] = defaultdict(list)
    for word in words:
        lines[word[5:7]].append(word)
    ordered = sorted(lines.values(), key=lambda line: (min(w[1] for w in line), min(w[0] for w in line)))
    text = "\n".join(" ".join(w[4] for w in sorted(line, key=lambda w: w[0])) for line in ordered)
    return " ".join(re.sub(r"(?<=-)\n(?=\w)", "", text).split())


def _row(words: list[Word], columns: list[float]) -> PrintedRow:
    cells: list[list[Word]] = [[] for _ in range(len(columns) + 1)]
    for word in words:
        cells[bisect_right(columns, word[0] + 1)].append(word)
    return PrintedRow("\t".join(_text(cell) for cell in cells), words)


def _near(words: list[Word], text: str, y: float, tolerance: float = 3) -> list[Word]:
    return [w for w in words if w[4].casefold() == text.casefold() and abs(w[1] - y) <= tolerance]


def _marked_status(row: PrintedRow, headings: list[Word], comment: float) -> PrintedRow:
    marks = [word for word in row.words if headings[0][0] - 2 <= word[0] < comment - 2
             and word[4].casefold() in {"x", "•", "✓"}]
    if len(marks) == 1:
        cells = row.text.split("\t")
        cells[-2] = min(headings, key=lambda h: abs(h[0] - marks[0][0]))[4]
        return PrintedRow("\t".join(cells), row.words)
    return row


def _merged_anm_columns(words: list[Word], header: Word, answer: float) -> list[float]:
    """Some PDFs store all four adjacent header labels as one word."""
    methods = [w for w in words if header[1] < w[1] < header[1] + 65 and abs(w[0] - header[0]) < 3
               and METHOD_CODE.fullmatch(w[4])]
    for method in sorted(methods, key=lambda w: w[1]):
        cells = sorted([w for w in words if header[0] - 2 <= w[0] < answer - 2 and abs(w[1] - method[1]) < 3],
                       key=lambda w: w[0])
        if len(cells) >= 4 and cells[2][4].isdigit():
            return [word[0] for word in cells[1:4]]
    return []


def _anm_header(words: list[Word], header: Word) -> tuple[list[float], list[Word], float | None] | None:
    heads = [_near(words, name, header[1]) for name in CHECKLIST]
    headings = sorted([w for w in words if abs(w[1] - header[1]) <= 3 and w[4] in {"Yes", "No", "NA", "N/A"}],
                      key=lambda w: w[0])
    heads[3] = heads[3] or headings[:1]
    heads[4] = heads[4] or _near(words, "Comments", header[1])
    middle = _near(words, "Review_Type", header[1])
    if all(heads):
        return [items[0][0] for items in heads], headings, middle[0][0] if middle else None
    if header[4].startswith("ANMCODEReview_") and "Item_Numb" in header[4] and heads[3] and heads[4]:
        updates = _merged_anm_columns(words, header, heads[3][0][0])
        if updates:
            review, item, question = updates
            return [header[0], item, question, heads[3][0][0], heads[4][0][0]], headings, review
    return None


def _anmcodes(words: list[Word]) -> list[PrintedRow]:
    rows = []
    headers = sorted((w for w in words if w[4] == "ANMCODE" or w[4].startswith("ANMCODEReview_")),
                     key=lambda w: w[1])
    for i, header in enumerate(headers):
        layout = _anm_header(words, header)
        if layout is None:
            continue
        starts, headings, middle = layout
        boundary = headers[i + 1][1] if i + 1 < len(headers) else float("inf")
        anchors = sorted({w[1] for w in words if re.fullmatch(r"\d+", w[4])
                          and abs(w[0] - starts[1]) < 9 and header[1] + 3 < w[1] < boundary})
        low = header[1] + 3
        for y in anchors:
            # This layout aligns the item number to the bottom printed line of the tallest cell.
            selected = [w for w in words if low < w[1] <= y + 3 and w[0] >= starts[0] - 2]
            low = y + 3
            # Review_Type is a separate printed column; the board shows the other five.
            if middle is not None:
                selected = [w for w in selected if not middle - 1 <= w[0] < starts[1] - 1]
            row = _row(selected, starts[1:])
            rows.append(_marked_status(row, headings, starts[-1]) if headings else row)
    return [row for row in rows if checklist_cells(row.text)]


def checklist_cells(text: str) -> list[str]:
    cells = text.split("\t")
    return cells if len(cells) == 5 and re.fullmatch(r"[\w. /-]+", cells[0]) and cells[1].isdigit() else []


def _questions(words: list[Word]) -> list[PrintedRow]:
    headers = [(w, r) for w in words if w[4] == "Question" for r in _near(words, "Response", w[1])
               if r[0] - w[0] > 70]
    if not headers:
        return []
    question, response = headers[0]
    end = min((w[1] for w in words if w[4] == "Additional" and abs(w[0] - question[0]) < 6
               and w[1] > question[1]), default=float("inf"))
    starts = sorted({w[1] for w in words if question[1] + 3 < w[1] < end
                     and abs(w[0] - question[0]) < 5 and w[4].casefold() in QUESTION
                     and any(response[0] - 2 <= a[0] and abs(a[1] - w[1]) < 5 for a in words)})
    return [_row([w for w in words if start - 2 <= w[1] < stop - 2], [response[0]])
            for start, stop in zip(starts, [*starts[1:], end])]


def _numbered(words: list[Word]) -> list[PrintedRow]:
    marks = [w for w in words if NUMBERED.fullmatch(w[4])]
    groups: dict[int, list[Word]] = defaultdict(list)
    for mark in marks:
        groups[round(mark[0] / 5)].append(mark)
    anchors = max(groups.values(), key=len, default=[])
    if len(anchors) < 3 or median(w[0] for w in anchors) > min(w[0] for w in words) + 55:
        return []
    starts = sorted({w[1] for w in anchors if any(a[0] > w[0] + 8 and abs(a[1] - w[1]) < 3
                                                and a[4].isalpha() for a in words)})
    return [_row([w for w in words if start - 2 <= w[1] < stop - 2], [])
            for start, stop in zip(starts, [*starts[1:], max(starts, default=0) + 32])]


def _review_questions(words: list[Word]) -> Iterator[PrintedRow]:
    headers = [(w, _near(words, "Yes", w[1]), _near(words, "Comment", w[1]))
               for w in words if w[4] == "Questions"]
    for label, yes, comment in headers:
        if not yes or not comment or yes[0][0] <= label[0] or comment[0][0] <= yes[0][0]:
            continue
        headings = [yes[0], *_near(words, "No", label[1]), *_near(words, "NA", label[1])]
        left = min((w[0] for w in _near(words, "Review", label[1])), default=label[0])
        starts = sorted({w[1] for w in words if w[1] > label[1] + 3 and abs(w[0] - left) < 5
                         and w[4].casefold() in QUESTION})
        for start, stop in zip(starts, [*starts[1:], max(starts, default=0) + 55]):
            row = _row([w for w in words if start - 2 <= w[1] < stop - 2], [yes[0][0], comment[0][0]])
            yield _marked_status(row, headings, comment[0][0])


def _qualifiers(words: list[Word]) -> list[PrintedRow]:
    for definition in (w for w in words if w[4] == "Definition"):
        left = _near(words, "Data", definition[1])
        if not left or not _near(words, "Qualifier", definition[1]):
            continue
        starts = sorted({w[1] for w in words if w[1] > definition[1] + 3 and abs(w[0] - left[0][0]) < 7
                         and QUALIFIER.fullmatch(w[4])})
        return [_row([w for w in words if start - 2 <= w[1] < stop - 2], [definition[0]])
                for start, stop in zip(starts, [*starts[1:], max(starts, default=0) + 50])]
    return []


def _findings(words: list[Word]) -> list[PrintedRow]:
    for yes in (w for w in words if w[4] == "Yes"):
        no = _near(words, "No", yes[1])
        flags = [w for w in words if w[4] in ("Major", "Minor") and yes[1] < w[1] < yes[1] + 22]
        if not no or len(flags) != 2:
            continue
        starts = sorted({w[1] for w in words if w[1] > max(f[1] for f in flags) + 3
                         and w[0] > yes[0] - 5 and w[4].casefold() in ("x", "na")})
        headings = [yes, no[0], *flags]
        return [_findings_row(words, y, headings) for y in starts]
    return []


def _findings_row(words: list[Word], y: float, headings: list[Word]) -> PrintedRow:
    line = [w for w in words if abs(w[1] - y) < 3]
    cut = headings[0][0] - 5
    labels = _text([w for w in line if w[0] < cut])
    statuses = [w[4] if w[4].casefold() == "na" else min(headings, key=lambda h: abs(h[0] - w[0]))[4]
                for w in line if w[0] >= cut and w[4].casefold() in ("x", "na")]
    return PrintedRow(" ".join((labels, *statuses)).strip(), line)


def _doh_checklist(words: list[Word]) -> list[PrintedRow]:
    notes = [w for w in words if w[4] == "Exceedance/Notes"]
    if len(notes) < 2:
        return []
    titles = []
    for note in notes:
        above = [w for w in words if note[1] - 52 < w[1] < note[1] - 9 and w[4].endswith(":") and w[0] < note[0]]
        if above:
            titles.append(max(w[1] for w in above))
    starts = sorted(set(titles))
    return [_row([w for w in words if start - 2 <= w[1] < stop - 2], [])
            for start, stop in zip(starts, [*starts[1:], max(starts, default=0) + 120])]


def _sample_results(words: list[Word]) -> list[PrintedRow]:
    for word in (w for w in words if w[4] == "Incorrect"):
        right = _near(words, "Correct", word[1])
        if right:
            return [_row([w for w in words if abs(w[1] - left[1]) < 3], [right[0][0]])
                    for left in words if left[1] > word[1] and left[0] < right[0][0] and SAMPLE.fullmatch(left[4])]
    headers = [w for w in words if w[4] == "Analyte" and any(
        abs(other[1] - w[1]) < 5 and other[4] in ("Units", "Method", "Result") for other in words)]
    if not headers:
        return []
    header = headers[0]
    anchors = sorted((w for w in words if w[1] > header[1] and SAMPLE.fullmatch(w[4])), key=lambda w: w[1])
    if len(anchors) < 2 or max(w[0] for w in anchors) - min(w[0] for w in anchors) > 8:
        return []
    return [_row([w for w in words if abs(w[1] - anchor[1]) < 3], []) for anchor in anchors]


def printed_rows(words: list[Word]) -> list[PrintedRow]:
    """Choose a recognized table layout. Every emitted passage has one item or result row."""
    return (_anmcodes(words) or _questions(words) or list(_review_questions(words)) or _qualifiers(words)
            or _findings(words) or _doh_checklist(words) or _sample_results(words) or _numbered(words))
