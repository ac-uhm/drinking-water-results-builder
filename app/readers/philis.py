"""The EPA PHILIS mobile laboratory's report layout (C22A016, DOC-0041).

Results pages are headed "ORGANIC ANALYSIS" (one sample's VOCs by EPA 524.2, DOC-0041 pp. 4-18) or
"INORGANIC ANALYSIS" (one sample's TOC, pp. 38-39). The limits page is headed "METHOD DETECTION AND
REPORTING LIMITS" (p. 35). Every value is kept exactly as printed, with the box around its row on
the page; turning printed values into stored results (R9, R14) is the rules' job, not the reader's.

Columns are found from the table's own header words: a word belongs to the column whose header
starts nearest to its left, splitting halfway between neighbouring headers.
"""

import re
from dataclasses import dataclass
from itertools import pairwise

from app.readers import LayoutError, Word

SAMPLE_ID = re.compile(r"\d{6}-I1-[A-Z]+\d+")
LAB_SAMPLE_ID = re.compile(r"[A-Z0-9]+-\d{2}")
UNIT = re.compile(r"\((ug/L|mg/L)\)")
SAMPLED_DATE = re.compile(r"\d{2}/\d{2}/\d{2}")
LINE_GAP = 4.0  # words whose tops are this close are on one printed line

# Each layout's header words, left to right, and the column each one starts.
ORGANIC_HEADERS = [("CAS", "cas"), ("COMPOUND", "analyte"), ("DILUTION", "dilution"), ("CONC.", "value"),
                   ("Q", "qualifier")]
INORGANIC_HEADERS = [("CAS", "cas"), ("Analyte", "analyte"), ("Concentration", "value"), ("Dilution", "dilution"),
                     ("Q", "qualifier"), ("Method", "method")]
LIMIT_HEADERS = [("Analyte", "analyte"), ("MDL", "mdl"), ("MRL", "mrl"), ("Units", "unit")]

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class ResultRow:
    sample_code: str
    lab_sample_id: str
    method_printed: str
    cas_printed: str
    analyte_printed: str
    value_printed: str
    unit: str
    dilution_printed: str
    qualifier_printed: str  # empty when the lab printed none
    box: Box  # the row on the page, in PDF points from the top left
    sampled_printed: str = ""  # the page header's "Sampled:" date, such as 01/13/22


@dataclass(frozen=True)
class LimitRow:
    method_printed: str
    analyte_printed: str
    mdl_printed: str
    mrl_printed: str
    unit: str
    box: Box


def lines(words: list[Word]) -> list[list[Word]]:
    """Words grouped into printed lines, top to bottom, each line left to right."""
    grouped: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w[1], w[0])):
        if grouped and abs(grouped[-1][0][1] - word[1]) <= LINE_GAP:
            grouped[-1].append(word)
        else:
            grouped.append([word])
    return [sorted(line, key=lambda w: w[0]) for line in grouped]


def _text(line: list[Word]) -> str:
    return " ".join(w[4] for w in line)


def _header(all_lines: list[list[Word]], headers: list[tuple[str, str]]) -> tuple[int, list[tuple[float, str]]]:
    """The index of the line holding the table's header words, and each column's start."""
    for index in range(len(all_lines)):
        # A header can be printed over two lines (the inorganic layout), so look at this line and the next.
        starts: dict[str, float] = {}
        last = index
        for label, column in headers:
            for offset, line in enumerate(all_lines[index:index + 2]):
                hit = next((w for w in line if w[4] == label), None)
                if hit is not None:
                    starts[column] = hit[0]
                    last = max(last, index + offset)
                    break
        if len(starts) == len(headers):
            return last, sorted((x, column) for column, x in starts.items())
    raise LayoutError("no table header on this page")


def _split(line: list[Word], starts: list[tuple[float, str]]) -> dict[str, str]:
    """Each word to the column whose header starts nearest its left edge."""
    cells: dict[str, list[str]] = {column: [] for _, column in starts}
    bounds = [(a + b) / 2 for (a, _), (b, _) in pairwise(starts)]
    for word in line:
        index = sum(1 for bound in bounds if word[0] >= bound)
        cells[starts[index][1]].append(word[4])
    return {column: " ".join(parts) for column, parts in cells.items()}


def _box(line: list[Word]) -> Box:
    return (min(w[0] for w in line), min(w[1] for w in line), max(w[2] for w in line), max(w[3] for w in line))


def _after_label(words: list[Word], label: str, pattern: re.Pattern[str]) -> str:
    """The first word matching pattern to the right of a label, on the label's line."""
    for word in words:
        if word[4] == label:
            right = sorted((w for w in words if abs(w[1] - word[1]) <= LINE_GAP and w[0] > word[2]),
                           key=lambda w: w[0])
            for candidate in right:
                if pattern.fullmatch(candidate[4]):
                    return candidate[4]
    raise LayoutError(f'nothing after "{label}"')


def page_kind(words: list[Word]) -> str | None:
    """organic, inorganic or limits for the pages this reader reads; None for any other page."""
    top = " ".join(w[4] for w in sorted(words, key=lambda w: (round(w[1]), w[0])) if w[1] < 100)
    if "INORGANIC ANALYSIS" in top:
        return "inorganic"
    if "ORGANIC ANALYSIS" in top:
        return "organic"
    if "METHOD DETECTION AND REPORTING LIMITS" in top:
        return "limits"
    return None


def _method(all_lines: list[list[Word]]) -> str:
    """The method printed under the page title, such as "EPA 524.2" or "TOC by 415.3"."""
    for index, line in enumerate(all_lines):
        if _text(line).endswith("ANALYSIS") or _text(line).endswith("LIMITS"):
            return _text(all_lines[index + 1])
    raise LayoutError("no method under the page title")


def read_results(words: list[Word]) -> list[ResultRow]:
    """Every result row on one results page, or LayoutError if the page is not a results page."""
    kind = page_kind(words)
    if kind not in ("organic", "inorganic"):
        raise LayoutError("not a PHILIS results page")
    all_lines = lines(words)
    sample = next((w[4] for w in words if SAMPLE_ID.fullmatch(w[4]) and w[1] < 130), None)
    unit = next((m.group(1) for w in words if (m := UNIT.fullmatch(w[4]))), None)
    if sample is None or unit is None:
        raise LayoutError("no sample ID or unit in the page header")
    lab_id = _after_label(words, "ID:", LAB_SAMPLE_ID)
    sampled = _after_label(words, "Sampled:", SAMPLED_DATE)
    method = _method(all_lines)
    header_index, starts = _header(all_lines, ORGANIC_HEADERS if kind == "organic" else INORGANIC_HEADERS)
    rows = []
    for line in all_lines[header_index + 1:]:
        if line[0][4] in ("SYSTEM", "PHILIS"):  # the surrogate table, or the page footer
            break
        cells = _split(line, starts)
        if not cells["cas"] or not cells["analyte"]:
            continue
        rows.append(ResultRow(
            sample_code=sample, lab_sample_id=lab_id, method_printed=cells.get("method") or method,
            cas_printed=cells["cas"], analyte_printed=cells["analyte"], value_printed=cells["value"], unit=unit,
            dilution_printed=cells["dilution"], qualifier_printed=cells["qualifier"], box=_box(line),
            sampled_printed=sampled))
    return rows


def read_limits(words: list[Word]) -> list[LimitRow]:
    """Every analyte's MDL and MRL on a limits page."""
    if page_kind(words) != "limits":
        raise LayoutError("not a PHILIS limits page")
    all_lines = lines(words)
    method = _method(all_lines)
    header_index, starts = _header(all_lines, LIMIT_HEADERS)
    rows = []
    for line in all_lines[header_index + 1:]:
        if line[0][4] == "PHILIS":
            break
        cells = _split(line, starts)
        if cells["analyte"] and cells["mdl"]:
            rows.append(LimitRow(method_printed=method, analyte_printed=cells["analyte"], mdl_printed=cells["mdl"],
                                 mrl_printed=cells["mrl"], unit=cells["unit"], box=_box(line)))
    return rows
