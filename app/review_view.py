"""What the Review page shows for one run (the canvas board V1Review, with the differences in D-112 and D-118).

Plain Python: the routes in app/main.py fetch the run's items, facts, rows and pages and render what this returns.
Each item's question, rows and "if it matches" line are written here from the stored facts and results; the rule
text beside each item comes from docs/rulebook.md (app/rulebook.py), so it is never a second copy.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from app.aliases import ALIASES, CONFIRMED, names_for, phrase_pattern
from app.document_view import row_views, rows_on_page
from app.peek import Find, peek_url
from app.readers.philis import ResultRow
from app.rulebook import Rulebook
from app.rules import UNIT_SYMBOLS, ItemState, needs_context
from db.queries import ContextNote, RunFact, RunItem, RunRow, StoredPage

# Answer labels and definitions from D-051 and the canvas; the stored values stay confirm, correct and cant_tell.
ANSWERS = [
    ("confirm", "match", "Matches the report", "What is shown agrees with the page"),
    ("correct", "fix", "Fix the value", "Something is wrong, and you give the right value"),
    ("cant_tell", "cant", "Can't tell", "The page doesn't settle it, so approval waits"),
]
ANSWER_LABEL = {choice: label for choice, _, label, _ in ANSWERS}
NOTE_LABEL = {"match": "Note (optional)", "fix": "What is wrong, and the right value (required)",
              "cant": "What would you need to decide? (required)"}
FACT_KINDS = {"sample_type": "Sample type", "qualifier": "Qualifier", "method_used": "Method used",
              "limit_note": "Limit note", "above_screening": "Above a screening level", "coverage": "Coverage",
              "recommendation": "Recommendation"}
ROLE_NAMES = {"lab_report": "lab report", "validation_report": "validation report",
              "review_report": "data review report", "validated_table": "validated table"}
# The rule each kind of item falls under, with its short name (the canvas's "Covered by rule R4, sample type").
ITEM_RULES = {"sample_type": ("R4", "sample type"), "unstated_value": ("R4", "sample type"),
              "method_used": ("R14", "method used"), "qualifier": ("R6", "qualifiers")}
RULES_APPLIED_BY_CODE = ("R9",)  # applied when the rows were read, with no review item: non-detects (read_as)
BOX_PADDING = 1.5  # points around the words boxed on a page, as on the document page

# For displays that need one short form. A stored flag is settled at render time using all confirmed names.
SAME_NAMES = {row.analyte: names_for(row.analyte)[0] for row in ALIASES if row.status in CONFIRMED}
# The pages checked for a sample whose type no page states (D-108): the lab report lists 220113-I1-JT01 on p. 3,
# the validation report's p. 3 lists it without naming it a trip blank, and DOC-0005 doesn't list it at all.
CHECKED_FOR_TYPE: dict[str, tuple[tuple[str, int | None], ...]] = {
    "220113-I1-JT01": (("DOC-0041", 3), ("DOC-0077", 3), ("DOC-0005", None))}

REASON_LABEL = "Why the results were flagged"  # the row quoting the validator's reason for its qualifier

PageLoader = Callable[[str, int], StoredPage | None]
PageFinder = Callable[[str, str], int | None]  # the first page of a document that prints a phrase


@dataclass(frozen=True)
class Box:
    x: float  # in percent of the page picture
    y: float
    w: float
    h: float
    terms: tuple[str, ...] = ()  # what was found on that line, such as sample IDs
    rows: tuple[int, ...] = ()  # the table rows it shows, when the box was made for them


@dataclass
class EvidencePage:
    doc_code: str
    page_number: int
    label: str  # such as "Validation report, DOC-0077, p. 3"
    img_url: str | None
    pdf_url: str
    boxes: list[Box] = field(default_factory=list)
    box_rows: list[list[int]] = field(default_factory=list)  # for each box, the table rows it shows (from 1)

    @property
    def title(self) -> str:
        """The page by its readable name, such as "Validation report, p. 3"; the DOC ID is shown apart, small."""
        return self.label.replace(f", {self.doc_code}", "")

    @property
    def rows_shown(self) -> set[int]:
        return {n for numbers in self.box_rows for n in numbers}

    def boxes_for(self, n: int) -> int:
        """How many boxes on this page show table row n."""
        return sum(n in numbers for numbers in self.box_rows)

    @property
    def badges_right(self) -> list[bool]:
        """For each box, whether its numbers sit at its right: a box just under another box with numbers at its left
        (two lines of one cell, 9 points apart) puts them on the other side, so the badges never overlap, and a
        one-word box (a column heading such as "(ug/L)") keeps them clear of the words before it."""
        right: list[bool] = []
        for i, box in enumerate(self.boxes):
            right.append(box.w < 6 or any(abs(other.y - box.y) < 2.5 and not right[j] and other.x < box.x + box.w
                                          and box.x < other.x + other.w for j, other in enumerate(self.boxes[:i])))
        return right


@dataclass(frozen=True)
class Flag:
    """A check's note on a fact, in plain words, with what to do about it (R-04)."""

    title: str
    text: str
    todo: str


# The kinds of item in the order the list groups them (R-02).
GROUPS = [("facts", "Facts to confirm"), ("missing", "Missing information"), ("checks", "Spot checks")]
GROUP_OF = {"fact": "facts", "unstated_value": "missing", "transcription_check": "checks"}


@dataclass
class ItemView:
    n: int
    item_id: int
    kind: str
    label: str
    question: str
    detail: str
    rows: list[tuple[str, str]]
    rule_id: str | None
    rule_title: str
    rule_text: str
    if_match: str
    flags: list[Flag]
    state: ItemState
    latest_label: str | None
    latest_note: str | None
    latest_fix: str | None
    latest_by: str | None
    blocks: bool
    notes: list[ContextNote]
    evidence: list[EvidencePage] = field(default_factory=list)
    fact_ids: tuple[int, ...] = ()  # the facts the item asks about
    checked: list[tuple[str, str, str]] = field(default_factory=list)  # the pages checked: name, link, peek address

    @property
    def group(self) -> str:
        return GROUP_OF.get(self.kind, "facts")

    @property
    def fix_rows(self) -> list[tuple[str, str]]:
        """The rows Fix the value lets the reviewer change: a spot check's fix is the code's reading (app/rules.py
        reads it by that label); a row quoting the evidence, such as the validator's sentence, is not a value."""
        if self.kind == "transcription_check":
            return [row for row in self.rows if row[0] == "Read by the code"]
        return [row for row in self.rows if not row[0].startswith(REASON_LABEL)]

    def page_of(self, n: int) -> int | None:
        """The first of the item's pages whose boxes show table row n, so the row can lead there."""
        return next((i for i, page in enumerate(self.evidence) if n in page.rows_shown), None)

    @property
    def status(self) -> str:
        """The item's state in a word or two, as the list and the "Item 2 of 9" line show it."""
        latest = self.state.latest
        if latest is None:
            return "To decide"
        return {"confirm": "Matches", "correct": "Fixed", "cant_tell": "Can't tell"}.get(latest.choice, "Decided")


def short(sample_code: str) -> str:
    """220113-I1-HT01 is written HT01 in a list, as on the canvas."""
    return sample_code.rsplit("-", 1)[-1]


def listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def type_of(reason: str) -> str:
    """The sample type a sample_type fact states, in the words of R4."""
    lowered = reason.lower()
    for words in ("trip blank", "field duplicate", "normal"):
        if words in lowered:
            return words.capitalize()
    return reason


def compressed_pages(numbers: list[int]) -> str:
    """4, 5, 6, 38, 39 as "pp. 4–6, 38–39"."""
    runs: list[list[int]] = []
    for n in sorted(set(numbers)):
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    parts = [str(r[0]) if len(r) == 1 else f"{r[0]}–{r[-1]}" for r in runs]
    return ("p. " if len(numbers) == 1 else "pp. ") + ", ".join(parts)


def _sample_items(facts: list[RunFact], role: str) -> tuple[str, str, list[tuple[str, str]], str]:
    types = [type_of(f.reason) for f in facts]
    samples = [f.sample_code or "Sample not named" for f in facts]
    same = len(set(types)) == 1
    kind = types[0].lower()
    if same and len(facts) > 1:
        question = f"Label these {len(facts)} samples as {kind}s?"
        detail = f"The {role} identifies these {len(facts)} as {kind} samples."
    elif same:
        question = f"Label {samples[0]} as a {kind}?"
        detail = f"The {role} identifies it as a {kind} sample."
    else:
        question, detail = f"Record the sample types of these {len(facts)} samples?", f"The {role} states their types."
    names = listed([short(s) for s in samples])
    if_match = (f"{names} {'are' if len(facts) > 1 else 'is'} labelled as shown. They stay in the data"
                + (" and are never counted as homes." if same and kind == "trip blank" else "."))
    return question, detail, list(zip(samples, types, strict=True)), if_match


def _method_item(facts: list[RunFact], rows: list[RunRow], role: str) -> tuple[str, str, list[tuple[str, str]], str]:
    fact = facts[0]
    method = fact.method or "the method the page states"
    analyte = fact.analyte or "these"
    covered = [r for r in rows if fact.analyte and r.analyte.lower() == fact.analyte.lower()]
    printed = listed(sorted({r.method for r in covered})) if covered else "the printed method"
    both = "both " if len(covered) == 2 else ""
    # The question names what the answer decides; the dataset keeps both columns (APC's note on item 2, D-154).
    # The row labels stay as they are: a fix is saved and read by its label (app/rules.py, parse_fix).
    return (f"Record {method} as the method for {both}{analyte} results?",
            (f"The results pages print {printed}. The {role}'s p. {fact.page_number}: {fact.reason} The dataset "
             f"keeps both columns: Method as printed stays {printed}, and your answer decides Method."),
            [("Method as printed", printed), ("Method used", method),
             ("Applies to", listed([r.sample_code for r in covered]) if covered else "Not found in the rows")],
            f"The {analyte} rows keep {printed} in Method as printed and get {method} in Method.")


def printed_form(value: str, unit: str, qualifier: str) -> str:
    """A spot check's value exactly as its page prints it: the value, the unit as printed in the column heading, and
    the Q column, such as "2.00 ug/L, Q: U" or "1.88 mg/L, no qualifier" (APC's note on items 5 and 9)."""
    q = qualifier.strip()
    return f"{value} {unit}, " + (f"Q: {q}" if q else "no qualifier")


def code_form(value: str, unit: str, qualifier: str) -> str:
    """The same value as the code read it, in one form for every result: detected or not (R9: a U result is a
    non-detect, reported at the printed value), the value in the dataset's unit, and the qualifier in brackets, such
    as "Not detected at 2.00 µg/L (U)" or "Detected at 1.88 mg/L (no qualifier)". A reviewer's fix starts from this
    text, and app/rules.py (read_fixed_value) reads it back the same way."""
    q = qualifier.strip()
    detected = "Not detected" if q.upper().startswith("U") else "Detected"
    return f"{detected} at {value} {UNIT_SYMBOLS.get(unit, unit)} ({q or 'no qualifier'})"


def _qualifier_item(facts: list[RunFact], rows: list[RunRow]) -> tuple[str, str, list[tuple[str, str]], str]:
    def unit(fact: RunFact) -> str:
        match = next((r for r in rows if r.sample_code == fact.sample_code and fact.analyte
                      and r.analyte.lower() == fact.analyte.lower()), None)
        return f" {match.unit}" if match else ""

    qualifiers = sorted({f.qualifier for f in facts if f.qualifier})
    analytes = {f.analyte for f in facts}
    which = "both" if len(facts) == 2 else "these"
    target = f"{which} {facts[0].analyte} results" if len(analytes) == 1 and facts[0].analyte else f"{which} results"
    question = (f"Apply the validator's {qualifiers[0]} to {target}?" if len(qualifiers) == 1
                else f"Apply the validator's qualifiers to {target}?")
    rows_shown = [(f"{f.sample_code}, {f.analyte or 'analyte not named'}",
                   f"{f.value or 'value not printed'}{unit(f) if f.value else ''}, final qualifier {f.qualifier or 'none'}")
                  for f in facts]
    return (question, facts[0].reason, rows_shown,
            f"{'Both' if len(facts) == 2 else 'These'} results take the validator's qualifier as their final qualifier.")


@dataclass(frozen=True)
class ItemText:
    label: str
    question: str
    detail: str
    rows: list[tuple[str, str]]
    if_match: str


def item_text(item: RunItem, facts: list[RunFact], rows: list[RunRow], spot: RunRow | None, role: str,
              check_number: int) -> ItemText:
    """The question and rows for one item, written from what the run stored."""
    kinds = {f.kind for f in facts}
    if item.kind == "fact" and kinds == {"sample_type"}:
        return ItemText("Sample type", *_sample_items(facts, role))
    if item.kind == "fact" and kinds == {"method_used"}:
        return ItemText("Method used", *_method_item(facts, rows, role))
    if item.kind == "fact" and kinds == {"qualifier"}:
        return ItemText("Validator qualifier", *_qualifier_item(facts, rows))
    if item.kind == "unstated_value" and item.sample_code:
        return ItemText("Sample type not stated", f"Leave {item.sample_code}'s sample type blank?",
                        f"{item.doc_code} p. {item.page_number} lists it, but no report says whether it is a normal "
                        "sample or a blank.",
                        [("Sample", item.sample_code), ("Sample type", "Not stated")],
                        "Its sample type stays blank, and it stays in the data.")
    if item.kind == "transcription_check" and spot:
        value, qualifier = spot.value_printed or "", spot.lab_qualifier or ""
        return ItemText(f"Spot check {check_number}", f"Did the code read {spot.analyte} in {spot.sample_code} correctly?",
                        "One value read by the code, chosen at random, shown beside its page.",
                        [("Printed on the page", printed_form(value, spot.unit, qualifier)),
                         ("Read by the code", code_form(value, spot.unit, qualifier))],
                        "The code's reading of this page is accepted. A mismatch sends the batch back to be read again.")
    return ItemText("Review item", item.description, "", [], "The item is accepted as shown.")


def rule_for(item_kind: str, facts: list[RunFact], book: Rulebook) -> tuple[str | None, str, str]:
    """The rule box beside an item: its rule ID, title and the rule's own text from docs/rulebook.md."""
    key = item_kind if item_kind != "fact" else (facts[0].kind if facts else "")
    if item_kind == "transcription_check":
        return None, "Not a rule: a check on the code", ("Values picked at random are compared with their pages to "
                                                         "check the code reads the tables correctly.")
    found = ITEM_RULES.get(key)
    rule = book.rule(found[0]) if found else None
    if not found or rule is None:
        return None, "", ""
    text = " ".join(rule.paragraphs).replace("`", "")
    return found[0], f"Covered by rule {found[0]}, {found[1]}", text


def fix_text(rows: list[tuple[str, str]], submitted: list[str]) -> str:
    """The corrected value saved with "Fix the value": each row the reviewer changed, as "label: old → new"."""
    changes = [f"{label}: {old} → {new.strip()}" for (label, old), new in zip(rows, submitted, strict=False)
               if new.strip() and new.strip() != old]
    return "\n".join(changes)


Word = list[Any]  # a stored word: x0, y0, x1, y1, text, block, line, word number (PyMuPDF)
LineKey = tuple[int, int]


def _lines(page: StoredPage) -> dict[LineKey, list[Word]]:
    """The page's printed lines by (block, line), each with its words left to right."""
    lines: dict[LineKey, list[Word]] = {}
    for word in page.words:
        lines.setdefault((int(word[5]), int(word[6])), []).append(word)
    for words in lines.values():
        words.sort(key=lambda w: float(w[0]))
    return lines


def _box(page: StoredPage, words: list[Word], terms: tuple[str, ...] = (), rows: tuple[int, ...] = ()) -> Box:
    """One box around words, in percent of the page picture, padded as on the document page."""
    width, height = float(page.width or 1), float(page.height or 1)
    x0, y0 = min(float(w[0]) for w in words), min(float(w[1]) for w in words)
    x1, y1 = max(float(w[2]) for w in words), max(float(w[3]) for w in words)
    return Box(round((x0 - BOX_PADDING) / width * 100, 2), round((y0 - BOX_PADDING) / height * 100, 2),
               round((x1 - x0 + 2 * BOX_PADDING) / width * 100, 2), round((y1 - y0 + 2 * BOX_PADDING) / height * 100, 2),
               terms, rows)


def _names(text: str, term: str) -> bool:
    return bool(term) and (text == term or (len(term) > 3 and term in text))


def _band(page: StoredPage, words: list[Word]) -> list[Word]:
    """Every word printed on the same table row as some words: the words whose middle falls within their height. A
    table's cells are often separate lines to the PDF, so this boxes the whole row (APC's note on item 3)."""
    top, bottom = min(float(w[1]) for w in words), max(float(w[3]) for w in words)
    return [w for w in page.words if top <= (float(w[1]) + float(w[3])) / 2 <= bottom]


def _line_hits(lines: dict[LineKey, list[Word]], terms: list[str]) -> dict[LineKey, list[str]]:
    """Each line that names a term, with the terms it names. A term split over two printed lines ("220113-I1-"
    ending one line, "IT05," starting the next) is named by both, so each piece carries its number (APC's note on
    item 1)."""
    hits: dict[LineKey, list[str]] = {}
    for key, words in lines.items():
        hits.setdefault(key, []).extend(t for t in terms if any(_names(str(w[4]), t) for w in words))
        following = lines.get((key[0], key[1] + 1))
        if following:
            tail, head = str(words[-1][4]), str(following[0][4])
            for term in terms:
                if len(term) > 3 and term in tail + head and not _names(tail, term) and not _names(head, term):
                    hits.setdefault((key[0], key[1] + 1), []).append(term)
                    hits[key].append(term)
    return {key: list(dict.fromkeys(found)) for key, found in hits.items() if found}


def boxes_for_terms(page: StoredPage, terms: list[str], whole_row: bool = False) -> list[Box]:
    """A box around each line of the page that names one of the terms, such as a sample ID, or around its whole
    table row; lines in reading order."""
    if not page.words or not page.width or not page.height or not terms:
        return []
    lines = _lines(page)
    hits = _line_hits(lines, terms)
    boxes: list[Box] = []
    for key in sorted(hits, key=lambda k: (min(float(w[1]) for w in lines[k]), min(float(w[0]) for w in lines[k]))):
        box = _box(page, _band(page, lines[key]) if whole_row else lines[key], tuple(hits[key]))
        if box not in boxes:
            boxes.append(box)
    return boxes


def passage_boxes(page: StoredPage, groups: list[list[str]], rows: tuple[int, ...]) -> list[Box]:
    """One box around the text blocks that print a word of every group, such as the paragraph that names both the
    printed method (415.3) and the method used (10267); neighbouring blocks share the box, as on the canvas."""
    if not page.words or not page.width or not page.height or not groups or not all(groups):
        return []
    blocks: dict[int, list[Word]] = {}
    for word in page.words:
        blocks.setdefault(int(word[5]), []).append(word)
    chosen = [b for b in sorted(blocks)
              if all(any(token in str(w[4]) for w in blocks[b] for token in group) for group in groups)]
    runs: list[list[int]] = []
    for b in chosen:
        if runs and b == runs[-1][-1] + 1:
            runs[-1].append(b)
        else:
            runs.append([b])
    return [_box(page, [w for b in run for w in blocks[b]], rows=rows) for run in runs]


def sentence_box(page: StoredPage, phrase: str, names: list[str]) -> tuple[Box, str] | None:
    """The printed sentence holding a phrase, such as "flagged J", on a line that names the analyte: boxed from the
    line it starts on to the line holding the phrase, with its text. None when the page prints no such line."""
    if not page.words or not page.width or not page.height:
        return None
    lines = _lines(page)

    def text(key: LineKey) -> str:
        return " ".join(str(w[4]) for w in lines[key])

    for key in lines:
        if phrase not in text(key):
            continue
        block, line = key
        start = line
        while (block, start - 1) in lines and len(text((block, start - 1)).strip()) > 1 \
                and not text((block, start - 1)).rstrip().endswith((".", ":")):
            start -= 1
        keys = [(block, n) for n in range(start, line + 1) if (block, n) in lines]
        sentence = " ".join(text(k) for k in keys).strip()
        if any(name and name in sentence for name in names):
            return _box(page, [w for k in keys for w in lines[k]]), sentence
    return None


def box_rows(rows: list[tuple[str, str]], boxes: list[Box], spot_check: bool) -> list[list[int]]:
    """For each box on the page, the numbers of the table rows it shows, so the page and the table carry the same
    numbers (R-03): the rows it was made for, or else every row that names one of its terms. A spot check's boxes
    show its printed value, row 1. A box that shows no row has no number."""
    if spot_check:
        return [list(box.rows) or [1] for box in boxes]
    return [list(box.rows) or [n for n, (label, value) in enumerate(rows, start=1)
                                if any(term and (term in label or term in value) for term in box.terms)]
            for box in boxes]


NOT_ON_PAGE = re.compile(r"the (.+) printed in this fact is not on (DOC-\d{4}):p(\d+)")
OUTSIDE = re.compile(r"evidence is outside the batch \((DOC-\d{4})\)")
FACT_FIELDS = {"sample ID": "sample_code", "analyte": "analyte", "value": "value", "qualifier": "qualifier"}


def initials_on_page(names: list[str], page: StoredPage | None) -> str:
    """The short form a page prints for a name, such as TOC for Total Organic Carbon, or "" if it prints none."""
    printed = {re.sub(r"\W", "", str(w[4])) for w in page.words} if page else set()
    for name in names:
        short_form = SAME_NAMES.get(name) or "".join(part[0] for part in name.split() if part[:1].isalpha()).upper()
        if len(short_form) > 1 and short_form in printed:
            return short_form
    return ""


def printed_as_same_name(written: list[str], page: StoredPage | None) -> bool:
    """True when the page prints another confirmed form of every written name."""
    printed = " ".join(str(w[4]) for w in page.words) if page else ""
    return bool(written) and all(any(re.search(phrase_pattern(other), printed, re.IGNORECASE)
                                     for other in names_for(name)) for name in written)


def plain_flag(fact: RunFact, role: str, page: StoredPage | None) -> Flag | None:
    """A check's note on a fact (app/agent.py) said in plain words, with what to do (R-04); None when the note is
    settled by a same-name pair the reports print (D-162)."""
    note = fact.check_note or ""
    if found := NOT_ON_PAGE.fullmatch(note):
        written = [str(getattr(fact, FACT_FIELDS[name])) for name in found.group(1).split(", ")
                   if name in FACT_FIELDS and getattr(fact, FACT_FIELDS[name])]
        if printed_as_same_name(written, page):
            return None
        what = listed([f"“{w}”" for w in written]) if written else "a value"
        short_form = initials_on_page(written, page)
        says = f": it prints “{short_form}”." if short_form else "."
        return Flag("Not printed on the page",
                    f"The model wrote {what}, but the {role}'s p. {found.group(3)} doesn't print "
                    f"{'it' if len(written) < 2 else 'them'}{says}",
                    "Check the boxed lines. If they mean the same thing, answer Matches the report; if not, Fix the "
                    "value.")
    if found := OUTSIDE.fullmatch(note):
        return Flag("Source outside this batch", f"The model cited {found.group(1)}, which isn't one of this batch's "
                    "reports.", "Check the value on this batch's own pages before you answer.")
    if "not read in this run" in note:
        return Flag("Page not read in this run", "The model cited a page it didn't read.",
                    "Check the page yourself before you answer.")
    return Flag("Flagged by the checks", note[:1].upper() + note[1:] + ".", "Check the page before you answer.")


def plain_flags(facts: list[RunFact], roles: dict[str, str], load_page: PageLoader) -> list[Flag]:
    """One flag per distinct problem among an item's facts."""
    flags: list[Flag] = []
    for fact in facts:
        if fact.check_note:
            role = ROLE_NAMES.get(roles.get(fact.doc_code, ""), "report")
            flag = plain_flag(fact, role, load_page(fact.doc_code, fact.page_number))
            if flag is not None and flag not in flags:
                flags.append(flag)
    return flags


QUALIFIER_HEADING = "Q"  # the lab's qualifier column, as the PHILIS results tables print it (app/readers/philis.py)


def _heading_above(page: StoredPage, row: ResultRow, printed: Callable[[str], bool]) -> list[Box]:
    """The box around the nearest column heading above a row that prints what `printed` accepts, if there is one."""
    heading = [w for w in page.words if printed(str(w[4])) and float(w[3]) <= row.box[1]]
    return [_box(page, [max(heading, key=lambda w: float(w[3]))])] if heading else []


def box_for_row(batch_code: str, page: StoredPage, sample: str, analyte: str, unit: str = "",
                qualifier: bool = False) -> list[Box]:
    """The box around one result row, found the same way the document page finds it, with the sample and the printed
    method as its terms. Given a unit, also the column heading that prints it, such as "(ug/L)"; with `qualifier`,
    also the Q column's heading, even when the row's Q cell is blank (ETC's note on spot checks)."""
    rows: list[ResultRow] = rows_on_page(batch_code, page)
    if not rows or not page.width or not page.height:
        return []
    for row, view in zip(rows, row_views(rows, page.width, page.height), strict=True):
        if row.sample_code == sample and row.analyte_printed == analyte:
            boxes = [Box(view.x, view.y, view.w, view.h, (sample, row.method_printed))]
            if unit:
                boxes += _heading_above(page, row, lambda text: f"({unit})" in text)
            if qualifier:
                boxes += _heading_above(page, row, lambda text: text.strip() == QUALIFIER_HEADING)
            return boxes
    return []


def search_terms(item: RunItem, facts: list[RunFact]) -> list[str]:
    """What to box on a fact's page: the sample IDs it names."""
    return [f.sample_code for f in facts if f.sample_code] + ([item.sample_code] if item.sample_code else [])


def method_tokens(method: str) -> list[str]:
    """The parts of a method's name with a digit, such as 415.3 in "TOC by 415.3" or 10267 in "HACH 10267"."""
    return [part.strip("(),.") for part in method.split() if any(c.isdigit() for c in part)]


def covered_rows(facts: list[RunFact], rows: list[RunRow]) -> list[RunRow]:
    """The result rows of a method fact's analyte, one per sample, in page order."""
    analyte = (facts[0].analyte or "").lower() if facts else ""
    return [r for r in rows if analyte and r.analyte.lower() == analyte]


def evidence_pages(item: RunItem, facts: list[RunFact], spot: RunRow | None, rows: list[RunRow]) -> list[tuple[str, int]]:
    """The pages an item is shown beside, in order: its facts' pages; for the method used, also every results page
    that prints the method (p. 38 for IT01, p. 39 for IT02); for a sample with no stated type, the pages checked."""
    pages: list[tuple[str, int]] = []
    if spot:
        pages.append((spot.doc_code, spot.page_number))
    for fact in facts:
        if (fact.doc_code, fact.page_number) not in pages:
            pages.append((fact.doc_code, fact.page_number))
    if facts and facts[0].kind == "method_used":
        for printed in covered_rows(facts, rows):
            if (printed.doc_code, printed.page_number) not in pages:
                pages.append((printed.doc_code, printed.page_number))
    if not pages:
        pages.append((item.doc_code, item.page_number))
    for doc, number in CHECKED_FOR_TYPE.get(item.sample_code or "", ()) if item.kind == "unstated_value" else ():
        if number is not None and (doc, number) not in pages:
            pages.append((doc, number))
    return pages


def _page_boxes(batch_code: str, doc: str, page: StoredPage, item: RunItem, facts: list[RunFact], spot: RunRow | None,
                rows: list[RunRow], text: ItemText) -> list[Box]:
    """The boxes on one evidence page: the spot check's row, the method's rows and paragraph, or the lines that
    name the item's samples (whole table rows for a validator's qualifier)."""
    number = page.page_number
    here = [f for f in facts if f.page_number == number]
    if spot and (spot.doc_code, spot.page_number) == (doc, number):
        return box_for_row(batch_code, page, spot.sample_code, spot.analyte, spot.unit, qualifier=True)
    if facts and facts[0].kind == "method_used":
        method_row = next((n for n, (label, _) in enumerate(text.rows, start=1) if label == "Method used"), 0)
        boxes = [b for r in covered_rows(facts, rows) if r.page_number == number
                 for b in box_for_row(batch_code, page, r.sample_code, r.analyte)]
        if here and method_row:
            printed = [t for r in covered_rows(facts, rows) for t in method_tokens(r.method)]
            boxes += passage_boxes(page, [sorted(set(printed)), method_tokens(facts[0].method or "")], (method_row,))
        return boxes  # never the old guess (every line naming HACH): only boxes the app can place
    if facts and not here:
        return []  # a page shown for another reason, such as the validator's sentence on p. 1: only that is boxed
    qualifier = bool(facts) and facts[0].kind == "qualifier"
    return boxes_for_terms(page, search_terms(item, here), whole_row=qualifier)


def _qualifier_reason(facts: list[RunFact], find_page: PageFinder | None,
                      load_page: PageLoader) -> tuple[str, StoredPage, Box, str] | None:
    """Where the validator's report says why it applied the qualifier, such as DOC-0077 p. 1's "A method blank was
    not prepped ... results were flagged J." (APC's note on item 3): its page, its box and its sentence."""
    if not facts or facts[0].kind != "qualifier" or not facts[0].qualifier or find_page is None:
        return None
    fact = facts[0]
    phrase = f"flagged {fact.qualifier}"
    number = find_page(fact.doc_code, phrase)
    page = load_page(fact.doc_code, number) if number else None
    names = [fact.analyte, *names_for(fact.analyte)] if fact.analyte else []
    found = sentence_box(page, phrase, names) if page else None
    return (fact.doc_code, page, found[0], found[1]) if page and found else None


@dataclass(frozen=True)
class Sources:
    """What every item of a run is built from: its facts and rows, the batch's documents, and how to load a page.
    `prefetch` loads many pages at once, so a request asks the database for its pages in one query."""

    batch_code: str
    facts: list[RunFact]
    rows: list[RunRow]
    spot_results: dict[int, int]
    notes: dict[int, list[ContextNote]]
    book: Rulebook
    roles: dict[str, str]
    urls: dict[str, str]
    load_page: PageLoader
    find_page: PageFinder | None = None
    prefetch: Callable[[list[tuple[str, int]]], None] | None = None


@dataclass(frozen=True)
class _Planned:
    n: int
    item: RunItem
    facts: list[RunFact]
    spot: RunRow | None
    check_number: int


def build_items(items: list[RunItem], src: Sources, detailed: set[int] | None = None) -> list[ItemView]:
    """Every item of a run, numbered from 1, ready for the template. Only the items in `detailed` (every item when
    it is None) get their pages, boxes and the validator's sentence: the list beside the page needs only each item's
    label, state and flags, so a request does the page work for the one item on screen."""
    by_fact = {f.fact_id: f for f in src.facts}
    by_result = {r.result_id: r for r in src.rows}
    planned: list[_Planned] = []
    checks = 0
    for n, item in enumerate(items, start=1):
        checks += item.kind == "transcription_check"
        planned.append(_Planned(n, item, [by_fact[i] for i in item.fact_ids if i in by_fact],
                                by_result.get(src.spot_results.get(item.item_id, -1)), checks))
    full = [p for p in planned if detailed is None or p.n in detailed]
    if src.prefetch:
        src.prefetch([(f.doc_code, f.page_number) for f in src.facts if f.check_note]
                     + [page for p in full for page in evidence_pages(p.item, p.facts, p.spot, src.rows)])
    shown = {p.n for p in full}
    return [_item_view(p, src, p.n in shown) for p in planned]


def _item_view(p: _Planned, src: Sources, with_pages: bool) -> ItemView:
    item, item_facts = p.item, p.facts
    role = ROLE_NAMES.get(src.roles.get(item_facts[0].doc_code if item_facts else item.doc_code, ""), "report")
    text = item_text(item, item_facts, src.rows, p.spot, role, p.check_number)
    reason = _qualifier_reason(item_facts, src.find_page, src.load_page) if with_pages else None
    if reason:
        text.rows.append((f"{REASON_LABEL} {item_facts[0].qualifier}", reason[3]))
    rule_id, rule_title, rule_text = rule_for(item.kind, item_facts, src.book)
    latest = item.state.latest
    view = ItemView(
        n=p.n, item_id=item.item_id, kind=item.kind, label=text.label, question=text.question, detail=text.detail,
        rows=text.rows, rule_id=rule_id, rule_title=rule_title, rule_text=rule_text, if_match=text.if_match,
        flags=plain_flags(item_facts, src.roles, src.load_page),
        state=item.state, latest_label=ANSWER_LABEL.get(latest.choice) if latest else None,
        latest_note=item.latest_note, latest_fix=item.latest_corrected_value, latest_by=item.decided_by,
        blocks=needs_context(item.state) or bool(latest and latest.choice == "cant_tell"),
        notes=src.notes.get(item.item_id, []), fact_ids=item.fact_ids)
    if with_pages:
        _add_evidence(view, p, src, text, reason)
        view.checked = checked_pages(item, src)
    return view


def _add_evidence(view: ItemView, p: _Planned, src: Sources, text: ItemText,
                  reason: tuple[str, StoredPage, Box, str] | None) -> None:
    """The item's pages, each with its boxes and the table rows they show."""
    pages = evidence_pages(p.item, p.facts, p.spot, src.rows)
    if reason and (reason[0], reason[1].page_number) not in pages:
        pages.append((reason[0], reason[1].page_number))
    for doc, page_number in pages:
        page = src.load_page(doc, page_number)
        label = f"{src.roles.get(doc, '').replace('_', ' ').capitalize() or 'Document'}, {doc}, p. {page_number}"
        evidence = EvidencePage(doc, page_number, label,
                                f"/documents/{doc}/pages/{page_number}.jpg" if page and page.has_image else None,
                                f"{src.urls.get(doc, '')}#page={page_number}")
        if page:
            facts_here = [f for f in p.facts if f.doc_code == doc]
            evidence.boxes = _page_boxes(src.batch_code, doc, page, p.item, facts_here, p.spot, src.rows, text)
            if reason and (doc, page_number) == (reason[0], reason[1].page_number):
                evidence.boxes.append(replace(reason[2], rows=(len(text.rows),)))
        evidence.box_rows = box_rows(view.rows, evidence.boxes, p.spot is not None)
        view.evidence.append(evidence)


def checked_pages(item: RunItem, src: Sources) -> list[tuple[str, str, str]]:
    """For a sample with no stated type, the pages checked (D-108): name, link and peek address."""
    checked = []
    for doc, number in CHECKED_FOR_TYPE.get(item.sample_code or "", ()) if item.kind == "unstated_value" else ():
        name = f"{doc} p. {number}" if number else doc
        in_app = doc in src.roles and number is not None
        link = (f"/batches/{src.batch_code}/documents/{doc}?page={number}" if in_app
                else src.urls.get(doc, "") + (f"#page={number}" if number else ""))
        peek_at = (peek_url(doc, number, src.batch_code, Find(terms=(item.sample_code or "",)),
                            f"Checked for {item.sample_code}'s sample type") if in_app and number else "")
        checked.append((name, link, peek_at))
    return checked


@dataclass(frozen=True)
class StepView:
    kind: str  # rows, tool, facts, rules or alert
    tool: str
    text: str
    sub: str
    doc_code: str | None
    page_number: int | None


def step_views(rows: list[RunRow], steps: list[tuple[str, str, str | None, int | None]], facts: int, items: int,
               requests: int, rules: list[str]) -> list[StepView]:
    """The recorded run, step by step, as the canvas replays it: the rows read by code, each tool call the hooks
    recorded (D-096), the facts returned and the items made."""
    views = []
    if rows:
        first = rows[0].doc_code
        views.append(StepView("rows", "", "Read the results tables with code",
                              f"{len(rows)} draft rows, each with its page: {first} "
                              + compressed_pages([r.page_number for r in rows]), first, rows[0].page_number))
    for tool, summary, doc, page in steps:
        failed = summary.startswith("Failed:") or tool == "run"
        where = re.sub(r"^Read ", "", summary) if tool == "read_page" and not failed else ""
        views.append(StepView("alert" if failed else "tool", "" if tool == "run" else tool,
                              where if where else ("" if tool == "list_batch_documents" else summary),
                              summary if tool == "list_batch_documents" else "", doc, page))
    views.append(StepView("facts", "", f"{facts} facts returned, each with its page",
                          f"{requests} model requests, with the model, tokens and cost recorded", None, None))
    views.append(StepView("rules", "", "Rules applied: " + ", ".join(rules), f"{items} review items", None, None))
    return views
