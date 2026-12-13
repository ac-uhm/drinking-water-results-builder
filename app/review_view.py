"""What the Review page shows for one run (the canvas board V1Review, with the differences in D-112 and D-118).

Plain Python: the routes in app/main.py fetch the run's items, facts, rows and pages and render what this returns.
Each item's question, rows and "if it matches" line are written here from the stored facts and results; the rule
text beside each item comes from docs/rulebook.md (app/rulebook.py), so it is never a second copy.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.document_view import row_views, rows_on_page
from app.readers.philis import ResultRow
from app.rulebook import Rulebook
from app.rules import ItemState, needs_context, read_as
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

PageLoader = Callable[[str, int], StoredPage | None]


@dataclass(frozen=True)
class Box:
    x: float  # in percent of the page picture
    y: float
    w: float
    h: float
    term: str = ""  # what was found on that line, such as a sample ID


@dataclass
class EvidencePage:
    doc_code: str
    page_number: int
    label: str  # such as "Validation report, DOC-0077, p. 3"
    img_url: str | None
    pdf_url: str
    boxes: list[Box] = field(default_factory=list)
    box_rows: list[int | None] = field(default_factory=list)  # for each box, the table row it shows (from 1)

    @property
    def title(self) -> str:
        """The page by its readable name, such as "Validation report, p. 3"; the DOC ID is shown apart, small."""
        return self.label.replace(f", {self.doc_code}", "")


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

    @property
    def group(self) -> str:
        return GROUP_OF.get(self.kind, "facts")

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


def _method_item(facts: list[RunFact], rows: list[RunRow]) -> tuple[str, str, list[tuple[str, str]], str]:
    fact = facts[0]
    method = fact.method or "the method the page states"
    analyte = fact.analyte or "these"
    covered = [r for r in rows if fact.analyte and r.analyte.lower() == fact.analyte.lower()]
    printed = listed(sorted({r.method for r in covered})) if covered else "the printed method"
    both = "both " if len(covered) == 2 else ""
    # The question stays short; the method's full printed name is in the table (R-03).
    return (f"Record the method used for {both}{analyte} results?",
            f"The results pages print {printed}. {fact.reason}",
            [("Method as printed", printed), ("Method used", method),
             ("Applies to", listed([r.sample_code for r in covered]) if covered else "Not found in the rows")],
            f"The {analyte} rows keep {printed} as printed and record {method} as the method used.")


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
        return ItemText("Method used", *_method_item(facts, rows))
    if item.kind == "fact" and kinds == {"qualifier"}:
        return ItemText("Validator qualifier", *_qualifier_item(facts, rows))
    if item.kind == "unstated_value" and item.sample_code:
        return ItemText("Sample type not stated", f"Leave {item.sample_code}'s sample type blank?",
                        f"{item.doc_code} p. {item.page_number} lists it, but no report says whether it is a normal "
                        "sample or a blank.",
                        [("Sample", item.sample_code), ("Sample type", "Not stated")],
                        "Its sample type stays blank, and it stays in the data.")
    if item.kind == "transcription_check" and spot:
        printed = f"{spot.value_printed or ''} {spot.lab_qualifier or ''}".strip()
        return ItemText(f"Spot check {check_number}", f"Did the code read {spot.analyte} in {spot.sample_code} correctly?",
                        "One value read by the code, chosen at random, shown beside its page.",
                        [("Printed on the page", printed),
                         ("Read by the code", read_as(spot.value_printed or "", spot.unit, spot.lab_qualifier or ""))],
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


def boxes_for_terms(page: StoredPage, terms: list[str]) -> list[Box]:
    """A box around each line of the page that holds one of the terms, such as a sample ID."""
    if not page.words or not page.width or not page.height or not terms:
        return []
    lines: dict[tuple[int, int], list[list[float]]] = {}
    for word in page.words:
        lines.setdefault((int(word[5]), int(word[6])), []).append([float(v) for v in word[:4]])
    hits: dict[tuple[int, int], str] = {}  # each line found, with the term found on it
    for word in page.words:
        text = str(word[4])
        found = next((term for term in terms if term and (text == term or (len(term) > 3 and term in text))), None)
        if found:
            hits.setdefault((int(word[5]), int(word[6])), found)
    boxes = []
    for key, term in hits.items():
        line = lines[key]
        x0, y0 = min(w[0] for w in line), min(w[1] for w in line)
        x1, y1 = max(w[2] for w in line), max(w[3] for w in line)
        boxes.append(Box(round((x0 - BOX_PADDING) / page.width * 100, 2), round((y0 - BOX_PADDING) / page.height * 100, 2),
                         round((x1 - x0 + 2 * BOX_PADDING) / page.width * 100, 2),
                         round((y1 - y0 + 2 * BOX_PADDING) / page.height * 100, 2), term))
    return boxes


def box_rows(rows: list[tuple[str, str]], boxes: list[Box], spot_check: bool) -> list[int | None]:
    """For each box on the page, the number of the table row it shows, so the page and the table carry the same
    numbers (R-03): the first row that names the box's term. A spot check's box is its printed value, row 1. A box
    that shows no row has no number."""
    if spot_check:
        return [1 for _ in boxes]
    return [next((n for n, (label, value) in enumerate(rows, start=1) if box.term and (box.term in label
                                                                                        or box.term in value)), None)
            for box in boxes]


NOT_ON_PAGE = re.compile(r"the (.+) printed in this fact is not on (DOC-\d{4}):p(\d+)")
OUTSIDE = re.compile(r"evidence is outside the batch \((DOC-\d{4})\)")
FACT_FIELDS = {"sample ID": "sample_code", "analyte": "analyte", "value": "value", "qualifier": "qualifier"}


def initials_on_page(names: list[str], page: StoredPage | None) -> str:
    """The short form a page prints for a name, such as TOC for Total Organic Carbon, or "" if it prints none."""
    printed = {re.sub(r"\W", "", str(w[4])) for w in page.words} if page else set()
    for name in names:
        short_form = "".join(part[0] for part in name.split() if part[:1].isalpha()).upper()
        if len(short_form) > 1 and short_form in printed:
            return short_form
    return ""


def plain_flag(fact: RunFact, role: str, page: StoredPage | None) -> Flag:
    """A check's note on a fact (app/agent.py) said in plain words, with what to do (R-04)."""
    note = fact.check_note or ""
    if found := NOT_ON_PAGE.fullmatch(note):
        written = [str(getattr(fact, FACT_FIELDS[name])) for name in found.group(1).split(", ")
                   if name in FACT_FIELDS and getattr(fact, FACT_FIELDS[name])]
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
            if flag not in flags:
                flags.append(flag)
    return flags


def box_for_row(batch_code: str, page: StoredPage, sample: str, analyte: str) -> list[Box]:
    """The box around one result row, found the same way the document page finds it."""
    rows: list[ResultRow] = rows_on_page(batch_code, page)
    if not rows or not page.width or not page.height:
        return []
    for row, view in zip(rows, row_views(rows, page.width, page.height), strict=True):
        if row.sample_code == sample and row.analyte_printed == analyte:
            return [Box(view.x, view.y, view.w, view.h, sample)]
    return []


def search_terms(item: RunItem, facts: list[RunFact]) -> list[str]:
    """What to box on a fact's page: its sample IDs, or else the first word of its method."""
    terms = [f.sample_code for f in facts if f.sample_code]
    if item.sample_code:
        terms.append(item.sample_code)
    if not terms:
        terms = [f.method.split()[0] for f in facts if f.method]
    return terms


def evidence_pages(item: RunItem, facts: list[RunFact], spot: RunRow | None, rows: list[RunRow]) -> list[tuple[str, int]]:
    """The pages an item is shown beside, in order: its facts' pages; for the method used, also the first page that
    prints that method (the canvas shows p. 2 and p. 38)."""
    pages: list[tuple[str, int]] = []
    if spot:
        pages.append((spot.doc_code, spot.page_number))
    for fact in facts:
        if (fact.doc_code, fact.page_number) not in pages:
            pages.append((fact.doc_code, fact.page_number))
    if facts and facts[0].kind == "method_used" and facts[0].analyte:
        printed = next((r for r in rows if r.analyte.lower() == (facts[0].analyte or "").lower()), None)
        if printed and (printed.doc_code, printed.page_number) not in pages:
            pages.append((printed.doc_code, printed.page_number))
    if not pages:
        pages.append((item.doc_code, item.page_number))
    return pages


def build_items(batch_code: str, items: list[RunItem], facts: list[RunFact], rows: list[RunRow],
                spot_results: dict[int, int], notes: dict[int, list[ContextNote]], book: Rulebook,
                roles: dict[str, str], urls: dict[str, str], load_page: PageLoader) -> list[ItemView]:
    """Every item of a run, numbered from 1, ready for the template."""
    by_fact = {f.fact_id: f for f in facts}
    by_result = {r.result_id: r for r in rows}
    views = []
    checks = 0
    for n, item in enumerate(items, start=1):
        item_facts = [by_fact[i] for i in item.fact_ids if i in by_fact]
        spot = by_result.get(spot_results.get(item.item_id, -1))
        checks += item.kind == "transcription_check"
        role = ROLE_NAMES.get(roles.get(item_facts[0].doc_code if item_facts else item.doc_code, ""), "report")
        text = item_text(item, item_facts, rows, spot, role, checks)
        rule_id, rule_title, rule_text = rule_for(item.kind, item_facts, book)
        latest = item.state.latest
        view = ItemView(
            n=n, item_id=item.item_id, kind=item.kind, label=text.label, question=text.question, detail=text.detail,
            rows=text.rows, rule_id=rule_id, rule_title=rule_title, rule_text=rule_text, if_match=text.if_match,
            flags=plain_flags(item_facts, roles, load_page),
            state=item.state, latest_label=ANSWER_LABEL.get(latest.choice) if latest else None,
            latest_note=item.latest_note, latest_fix=item.latest_corrected_value, latest_by=item.decided_by,
            blocks=needs_context(item.state) or bool(latest and latest.choice == "cant_tell"),
            notes=notes.get(item.item_id, []), fact_ids=item.fact_ids)
        for doc, page_number in evidence_pages(item, item_facts, spot, rows):
            page = load_page(doc, page_number)
            label = f"{roles.get(doc, '').replace('_', ' ').capitalize() or 'Document'}, {doc}, p. {page_number}"
            evidence = EvidencePage(doc, page_number, label,
                                    f"/documents/{doc}/pages/{page_number}.jpg" if page and page.has_image else None,
                                    f"{urls.get(doc, '')}#page={page_number}")
            if page and spot and (doc, page_number) == (spot.doc_code, spot.page_number):
                evidence.boxes = box_for_row(batch_code, page, spot.sample_code, spot.analyte)
            elif page:
                evidence.boxes = boxes_for_terms(page, search_terms(item, [f for f in item_facts
                                                                         if (f.doc_code, f.page_number) == (doc, page_number)]
                                                                   or item_facts))
            evidence.box_rows = box_rows(view.rows, evidence.boxes, spot is not None)
            view.evidence.append(evidence)
        views.append(view)
    return views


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
