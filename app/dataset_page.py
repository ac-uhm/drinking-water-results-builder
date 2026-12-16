"""Assembles the Dataset page: the table, its filters and columns, the empty state, Export and the practice preview.

Canvas boards V1Dataset, V1DatasetEmpty, V1DatasetFilters and V1Export, with the design brief's rules on top
(D-134); the decisions are D-128, D-129 and D-136 to D-149. No FastAPI here: the routes in app/main.py pass in the
connection and the query, and render what this returns. Which rows exist and what the answers change is decided in
app/dataset.py and app/rules.py; this module only shows them, each value linked to the page it comes from.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import psycopg

from app.aliases import names_for
from app.batch_rows import DECIDED_LIMIT_SOURCES, limit_pages
from app.dataset import CATEGORY_SHORT, DatasetRow, dataset, run_dataset_rows
from app.peek import Find, peek_url
from app.rules import Comparison, Source, in_ug_per_l
from db import queries
from db.dataset_queries import DatasetRun, answered_count

HAWAII = timezone(timedelta(hours=-10), "HST")
NOT_USED = "Not used in v1"
NOT_GROUPED = "Not grouped"
NOT_MAPPED = "Not mapped"
SAMPLE_TYPES = {"normal": "Normal", "trip_blank": "Trip blank", "field_duplicate": "Field duplicate"}
YES_NO = {"yes": "Yes", "no": "No", "unknown": "Unknown", "rejected": "Rejected"}
WHY_NOT_MAPPED = {"not_applicable_trip_blank": "Trip blank: no location",
                  "not_in_navy_results_table": "Not in the Navy results table",
                  "conflicting_sources": "The sources disagree on the location"}
REVIEWED = ("approved", "fixed")
# Not "none printed": DOC-0005 prints levels for four analytes whose names wait for ETC (D-143), so none is loaded yet.
NO_LEVEL = "No screening level is loaded for this analyte"


def on_date(day: date) -> str:
    """13 Jan 2022, as dates are written on screens."""
    return f"{day.day} {day:%b %Y}"


def number(value: object) -> str:
    return format(value, "f") if isinstance(value, Decimal) else ("" if value is None else str(value))


def unit_text(unit: object) -> str:
    return str(unit).replace("ug/", "µg/")


def words(code: object) -> str:
    """A stored code such as not_in_navy_results_table as "Not in navy results table"."""
    return str(code).replace("_", " ").capitalize()


# ---------- What the page was asked for ----------

@dataclass(frozen=True)
class Ask:
    """The query: search, filters, Reviewed only, the columns picked, the sort, and whether Export is open."""

    q: str = ""
    categories: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    reviewed_only: bool = True
    columns: tuple[str, ...] | None = None  # None: the default 19
    sort: str = "analyte"
    desc: bool = False
    export: bool = False
    batches: tuple[str, ...] = ()  # lab batches, such as C22A016; Explore's approved batch opens the Dataset on its own


def ask_from(params: dict[str, list[str]]) -> Ask:
    """The page's query, read from its parameters. Unknown columns and sorts are dropped."""
    def one(name: str) -> str:
        return (params.get(name) or [""])[-1].strip()

    reviewed_only = one("reviewed") != "0"
    if one("flip") == "1":  # the Reviewed only switch
        reviewed_only = not reviewed_only
    picked = tuple(c for c in params.get("col", []) if c in BY_KEY) if one("cols") == "1" else None
    return Ask(one("q"), tuple(params.get("category", [])), tuple(params.get("location", [])), reviewed_only,
               picked, one("sort") if one("sort") in BY_KEY else "analyte", one("dir") == "desc",
               one("export") == "1", tuple(b.strip() for b in params.get("batch", []) if b.strip()))


def query(a: Ask) -> str:
    """The query string that asks for this view of the page."""
    pairs: list[tuple[str, str]] = [("q", a.q)] if a.q else []
    pairs += [("category", c) for c in a.categories] + [("location", loc) for loc in a.locations]
    pairs += [("batch", b) for b in a.batches]
    if not a.reviewed_only:
        pairs.append(("reviewed", "0"))
    if a.columns is not None:
        pairs += [("cols", "1")] + [("col", c) for c in a.columns]
    if a.sort != "analyte" or a.desc:
        pairs += [("sort", a.sort), ("dir", "desc" if a.desc else "asc")]
    if a.export:
        pairs.append(("export", "1"))
    return ("?" + urlencode(pairs)) if pairs else ""


# ---------- Cells: each value with the page it comes from ----------

@dataclass(frozen=True)
class Part:
    text: str
    href: str | None = None
    tip: str = ""
    outside: bool = False  # opens the public PDF, not a page of the app
    peek: str = ""  # the peek pop-up's address (D-156): a click shows the page here, with the value's line boxed


@dataclass(frozen=True)
class Cell:
    parts: tuple[Part, ...]
    kind: str = ""  # muted, mono, qual, strong, src, approved, fixed, waiting, practice


NOTHING = Find()  # a link whose peek boxes nothing


@dataclass(frozen=True)
class Links:
    """Where a page opens: the app's own document page for a document read for the batch, else the public PDF."""

    read_for: dict[str, frozenset[str]]
    urls: dict[str, str]
    limits: dict[str, dict[tuple[str, str], int]] = field(default_factory=dict)  # batch → its limits pages

    def to(self, batch: str, source: Source) -> tuple[str | None, bool]:
        if source.doc_code in self.read_for.get(batch, frozenset()):
            return f"/batches/{batch}/documents/{source.doc_code}?page={source.page_number}", False
        url = self.urls.get(source.doc_code)
        return (f"{url}#page={source.page_number}", True) if url else (None, False)

    def part(self, row: DatasetRow, text: str, source: Source | None, tip: str = "", find: Find = NOTHING,
             label: str = "") -> Part:
        """A value linked to its page; a click peeks at the page with find boxed and label as the caption."""
        if source is None:
            return Part(text, tip=tip)
        href, outside = self.to(row.batch_id, source)
        if href and not outside and find.sample and find.analyte:  # the document page opens with that row found
            href += "&" + urlencode([("sample", find.sample), ("analyte", find.analyte)])
        return Part(text, href, tip or f"From {source.doc_code} p. {source.page_number}", outside,
                    peek_url(source.doc_code, source.page_number, row.batch_id, find, label))


def row_find(row: DatasetRow) -> Find:
    """The row of the results page a value was read from."""
    return Find(sample=row.sample_id, analyte=row.analyte_printed)


def printed_as(row: DatasetRow) -> str:
    """Such as "Total Organic Carbon, TOC by 415.3": the analyte and the method as the results page prints them."""
    return f"{row.analyte_printed}, {row.method_printed}"


CellMaker = Callable[[DatasetRow, Links], Cell]


def plain(text: str | None, kind: str = "") -> Cell:
    return Cell((Part(text or ""),), kind)


def _ug(row: DatasetRow) -> Decimal | None:
    return in_ug_per_l(row.value, row.unit) if row.detected == "yes" else None


def _result(row: DatasetRow, links: Links) -> Cell:
    if row.detected == "no":
        limit = f"Not detected, reported at {row.value_printed} {unit_text(row.unit)}" if row.value_printed else ""
        return Cell((Part("Not detected", tip=limit),), "muted")
    text = row.value_printed or number(row.value)
    if "value" in row.fixed:
        return Cell((links.part(row, text, row.sources.get("value"), "Fixed by the reviewer", row_find(row),
                                f"Result for {row.sample_id}, {printed_as(row)}"),), "strong")
    return plain(text)


def _result_ug(row: DatasetRow, links: Links) -> Cell:
    value = _ug(row)
    return plain("" if value is None else format(value.normalize(), "f"))


def _qualifier(row: DatasetRow, links: Links) -> Cell:
    if not row.final_qualifier:
        return plain("")
    by_validator = row.validator_qualifier is not None and row.final_qualifier == row.validator_qualifier
    if by_validator:
        return Cell((links.part(row, row.final_qualifier, row.sources.get("validator_qualifier"),
                                "From the validation report", Find(terms=(row.sample_id,), across=True),
                                f"Validator's qualifier {row.final_qualifier} for {row.sample_id}"),), "qual")
    return Cell((links.part(row, row.final_qualifier, Source(row.source_doc_id, row.source_page), "From the lab report",
                            row_find(row), f"Lab qualifier {row.final_qualifier} for {printed_as(row)}"),), "qual")


def _location(row: DatasetRow, links: Links) -> Cell:
    if not row.location:
        return Cell((Part(NOT_MAPPED, tip=WHY_NOT_MAPPED.get(row.location_status, words(row.location_status))),),
                    "muted")
    return Cell((links.part(row, row.location, row.sources.get("location"), "",
                            Find(terms=(row.sample_id, row.location_id or "", row.location)),
                            f"{row.location} for {row.sample_id}"),))


def _sample_type(row: DatasetRow, links: Links) -> Cell:
    # A trip blank is stated in a sentence ("... are identified as trip blank samples"): box the sentence
    find = Find(terms=("trip blank",), whole=True) if row.sample_type == "trip_blank" else Find(terms=(row.sample_id,))
    if not row.sample_type:
        return Cell((links.part(row, "Not stated", row.sources.get("sample_type"), "No report states it", find,
                                f"Sample type for {row.sample_id}"),), "muted")
    text = SAMPLE_TYPES.get(row.sample_type, row.sample_type)
    return Cell((links.part(row, text, row.sources.get("sample_type"), "", find, f"{text} for {row.sample_id}"),))


# D-153: why a result has no screening level, read from DOC-0005 (the levels' only source in v1), per analyte.
# "--" in DOC-0005's level column means it prints none. Names DOC-0005 prints differently wait for ETC (D-143).
NO_LEVEL_WHY: dict[tuple[str, str], tuple[str, Source, str]] = {
    ("C22A016", "1,1,1-trichloroethane"): ("None printed", Source("DOC-0005", 1),
                                           "DOC-0005 p. 1 prints no level for it (--)"),
    ("C22A016", "m,p-xylenes"): ("None printed", Source("DOC-0005", 2),
                                 "DOC-0005 p. 2 prints no level for m,p-Xylene (--); its level is for Xylenes, Total"),
    ("C22A016", "o-xylene"): ("None printed", Source("DOC-0005", 2),
                              "DOC-0005 p. 2 prints no level for o-Xylene (--); its level is for Xylenes, Total"),
    ("C22A016", "ethyl benzene"): ("Waiting for ETC", Source("DOC-0005", 2),
                                   ("DOC-0005 p. 2 prints 700 ppb MCL for “Ethylbenzene”. It is used once ETC "
                                   "confirms the names mean this analyte")),
    ("C22A016", "tetrachloroethene"): ("Waiting for ETC", Source("DOC-0005", 2),
                                       ("DOC-0005 p. 2 prints 5 ppb MCL for “Tetrachloroethene (PCE)”. It is "
                                       "used once ETC confirms the names mean this analyte")),
    ("C22A016", "trichloroethene"): ("Waiting for ETC", Source("DOC-0005", 2),
                                     ("DOC-0005 p. 2 prints 5 ppb MCL for “Trichloroethene (TCE)”. It is used "
                                     "once ETC confirms the names mean this analyte")),
}


# The names DOC-0005 prints for those analytes, so the peek boxes DOC-0005's row (verified 2026-12-13)
DOC5_NAMES = {"m,p-xylenes": "m,p-Xylene", "o-xylene": "o-Xylene", "ethyl benzene": "Ethylbenzene",
              "tetrachloroethene": "Tetrachloroethene (PCE)", "trichloroethene": "Trichloroethene (TCE)"}


def _no_level(row: DatasetRow, links: Links) -> Cell:
    why = NO_LEVEL_WHY.get((row.batch_id, row.analyte.lower()))
    if why is None:
        return Cell((Part("No level loaded", tip=NO_LEVEL),), "muted")
    text, page, tip = why
    name = DOC5_NAMES.get(row.analyte.lower(), row.analyte)
    return Cell((links.part(row, text, page, tip, Find(level=name), f"Screening level for {name}"),), "muted")


def _exceeds(row: DatasetRow, links: Links) -> Cell:
    if row.exceeds_any_level is None:
        return _no_level(row, links)
    return plain(YES_NO.get(row.exceeds_any_level, row.exceeds_any_level),
                 "strong" if row.exceeds_any_level == "yes" else "")


def _levels_in(doc: str | None) -> CellMaker:
    """Each screening level compared, linked to the page that prints it; doc keeps only one document's levels."""
    def cell(row: DatasetRow, links: Links) -> Cell:
        parts = []
        for level in (c.level for c in row.comparisons):
            if doc and level.source.doc_code != doc:
                continue
            amount = f"{number(level.value)} {unit_text(level.unit)}"
            parts.append(links.part(row, f"{amount} {level.basis}", level.source,
                                    f"{level.basis} {amount}, printed in {level.source.doc_code} "
                                    f"p. {level.source.page_number}", Find(level=row.analyte),
                                    f"{level.basis} {amount} for {row.analyte}"))
        return Cell(tuple(parts)) if parts else _no_level(row, links)
    return cell


def _review(row: DatasetRow, links: Links) -> Cell:
    if row.review_status == "fixed":
        n = min(row.fixed_by.values(), default=None)
        href = f"/review/{row.batch_id}?tab=items" + (f"&item={n}" if n else "")
        tip = f"Fixed on review item {n}: see the decision" if n else "Fixed by the reviewer: see the decisions"
        return Cell((Part("Fixed", href, tip),), "fixed")
    if row.review_status == "waiting":
        return Cell((Part("Not reviewed yet", f"/review/{row.batch_id}", f"Open {row.batch_id} in Review"),), "waiting")
    if row.review_status == "practice":
        return Cell((Part("Practice answer", tip="Your practice answers, not approved"),), "practice")
    return Cell((Part("Approved"),), "approved")


def _source(row: DatasetRow, links: Links) -> Cell:
    part = links.part(row, f"{row.source_doc_id} p. {row.source_page}", Source(row.source_doc_id, row.source_page),
                      f"Open {row.source_doc_id} at page {row.source_page}", row_find(row), printed_as(row))
    if part.href is None:  # a document not in the catalog: its own link
        part = Part(part.text, row.source_url, part.tip, True, part.peek)
    return Cell((part,), "src")


def _category(row: DatasetRow, links: Links) -> Cell:
    page = Source(row.source_doc_id, row.source_page)
    tip = f"Printed as {row.method_printed}, {row.source_doc_id} p. {row.source_page}"
    return Cell((links.part(row, row.category or NOT_GROUPED, page, tip, row_find(row), printed_as(row)),))


def _limit(name: str) -> CellMaker:
    """The MDL or MRL with the page that prints it; a limit set by a decision says so and links its statement."""
    def cell(row: DatasetRow, links: Links) -> Cell:
        value = getattr(row, name)
        if value is None:
            return plain("")
        label = f"{name.upper()} {number(value)} {unit_text(row.unit)}"
        decided = DECIDED_LIMIT_SOURCES.get((row.batch_id, row.method_printed))
        if decided:
            doc, page, decision = decided
            return Cell((links.part(row, number(value), Source(doc, page),
                                    f"Set by decision {decision} from {doc} p. {page}",
                                    Find(terms=(f"{number(value)} {row.unit}",)),
                                    f"{label}, set by {decision}"),))
        printed = links.limits.get(row.batch_id, {}).get((row.method_printed, row.analyte_printed))
        return Cell((links.part(row, number(value), Source(row.source_doc_id, printed) if printed else None, "",
                                Find(method=row.method_printed, analyte=row.analyte_printed),
                                f"{label} for {printed_as(row)}"),))
    return cell


# A method fixed in review comes from a statement on its page: its heading and the sentence that says which method was
# used, boxed as paragraphs. DOC-0041 p. 2 (D-028): "TOC EPA 415.3 COMPARISON TO HACH METHOD 10267", then "...the
# samples were analyzed by HACH Method 10267. The HACH method is equally effective ... to SM 5310-C and EPA 415.3."
METHOD_STATEMENTS = {("C22A016", "HACH Method 10267"): ("COMPARISON TO HACH METHOD 10267",
                                                        "analyzed by HACH Method 10267")}


def _with_page(name: str, kind: str = "") -> CellMaker:
    """A value with the page an answer took it from, when one did."""
    def cell(row: DatasetRow, links: Links) -> Cell:
        value = getattr(row, name)
        # A qualifier such as J is too short to find on its own: the validator's page is boxed at the sample's line
        statement = METHOD_STATEMENTS.get((row.batch_id, number(value))) if name == "method" else None
        if name == "validator_qualifier":
            find = Find(terms=(row.sample_id,), across=True)
        elif statement:
            find = Find(terms=statement, whole=True)
        else:
            find = Find(terms=(number(value),))
        return Cell((links.part(row, number(value), row.sources.get(name), "", find,
                                f"{number(value)} for {row.sample_id}"),), kind)
    return cell


def _field(name: str, kind: str = "", show: Callable[[object], str] = number) -> CellMaker:
    def cell(row: DatasetRow, links: Links) -> Cell:
        value = getattr(row, name)
        return plain("" if value is None else show(value), kind)
    return cell


# ---------- Columns (D-137) ----------

def key(value: Any) -> tuple[bool, Any]:
    """Blanks apart, so they stay last whichever way the column is sorted."""
    return (value is None or value == "", "" if value is None else value)


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    tip: str
    cell: CellMaker
    sort: Callable[[DatasetRow], Any]
    main: bool = True  # one of D-137's 19 columns, shown by default
    always: bool = False  # Sample, Analyte and Source stay, pinned at the table's edges
    has: Callable[[DatasetRow], object] | None = None  # an added column: the value that means it has data


def _added(name: str, label: str, tip: str, kind: str = "", show: Callable[[object], str] = number) -> Column:
    return Column(name, label, tip, _field(name, kind, show), lambda r: getattr(r, name), False,
                  has=lambda r: getattr(r, name))


def _doc5(row: DatasetRow) -> list[Comparison] | None:
    return [c for c in row.comparisons if c.level.source.doc_code == "DOC-0005"] or None


COLUMNS: list[Column] = [
    Column("sample", "Sample", "", _field("sample_id", "mono"), lambda r: r.sample_id, always=True),
    Column("analyte", "Analyte", "", _field("analyte"), lambda r: r.analyte.lower(), always=True),
    Column("result", "Result", "Sorts by the value in µg/L", _result, _ug),
    Column("unit", "Unit", "", _field("unit", show=unit_text), lambda r: r.unit),
    Column("qualifier", "Qualifier", "The validator's qualifier, or the lab's if the validator gave none",
           _qualifier, lambda r: r.final_qualifier),
    Column("detected", "Detected", "Detected after the final qualifier",
           _field("detected", show=lambda d: YES_NO.get(str(d), str(d))), lambda r: r.detected),
    Column("collected", "Collected", "", _field("collected_date", show=lambda d: on_date(date.fromisoformat(str(d)))),
           lambda r: r.collected_date),
    Column("location", "Location", "", _location, lambda r: r.location),
    Column("sample_type", "Sample type", "", _sample_type, lambda r: r.sample_type),
    Column("stage", "Flushing stage", "Flushing stage of the zone, not the EPA validation stage",
           _field("flushing_stage"), lambda r: r.flushing_stage),
    Column("agency", "Agency", "The agency whose sampling the result comes from: Navy or DOH", _field("agency"),
           lambda r: r.agency),
    Column("exceeds", "Exceeds any level", "Yes when the result is above any screening level it was compared with",
           _exceeds, lambda r: r.exceeds_any_level),
    Column("levels", "Levels compared", "The screening levels compared with this result, with their pages",
           _levels_in(None), lambda r: len(r.comparisons) or None),
    Column("mdl", "MDL", "Method detection limit", _limit("mdl"), lambda r: r.mdl),
    Column("mrl", "MRL", "Method reporting limit", _limit("mrl"), lambda r: r.mrl),
    Column("method", "Method", "The method used", _with_page("method"), lambda r: r.method),
    Column("lab", "Lab", "", _field("lab"), lambda r: r.lab),
    Column("review", "Review", "", _review, lambda r: r.review_status),
    Column("source", "Source", "The page the value was read from", _source,
           lambda r: (r.source_doc_id, r.source_page), always=True),
    # Added from the Columns picker; each is live when a row has a value for it (D-137)
    Column("result_ug", "Result in µg/L", "Converted from the lab's result and unit", _result_ug, _ug, False,
           has=_ug),
    _added("batch_id", "Batch", "The lab's batch (sample delivery group)", "mono"),
    Column("category", "Category", "Grouped by the method the lab printed (D-147)", _category,
           lambda r: r.category, False, has=lambda r: r.category),
    _added("cas_number", "CAS number", "Printed on the page, after its check digit passes", "mono"),
    _added("analyte_printed", "Analyte as printed", "Lab report, exactly as printed"),
    _added("method_printed", "Method as printed", "Lab report, exactly as printed"),
    _added("lab_qualifier", "Lab qualifier", "Lab report, results page", "qual"),
    Column("validator_qualifier", "Validator qualifier", "Validation report", _with_page("validator_qualifier", "qual"),
           lambda r: r.validator_qualifier, False, has=lambda r: r.validator_qualifier),
    _added("bias", "Bias", "High or low, from a J+ or J- qualifier"),
    Column("level_doc5", "Level in DOC-0005", "Navy results table, DOC-0005", _levels_in("DOC-0005"),
           lambda r: len(_doc5(r) or []) or None, False, has=_doc5),
    _added("location_id", "Location ID", "Navy results table, DOC-0005", "mono"),
    _added("location_type", "Location type", "Navy: the Safe Waters dashboard's location list", show=words),
    _added("location_status", "Location status", "Located, trip blank, not in the Navy results table, or other",
           show=words),
    _added("coordinate_source", "Coordinate source", "Navy: Safe Waters dashboard, estimated", show=words),
    _added("sampling_condition", "Sampling condition", "24-hour post-flush, or 72-hour post-flush", show=words),
    Column("validation_stage", "Validation stage", "EPA validation stage: Stage 2A or Stage 4",
           _with_page("validation_stage"), lambda r: r.validation_stage, False, has=lambda r: r.validation_stage),
    _added("lab_package_level", "Lab package level", "Lab report package: Level 2, 3 or 4"),
]
BY_KEY = {c.key: c for c in COLUMNS}
DEFAULT = tuple(c.key for c in COLUMNS if c.main)
# Shown in the picker, never live in v1 (D-137): the app doesn't read them yet, or they are DOH's.
NOT_IN_V1 = ("Notes", "Quantified", "Dilution", "Analyzed", "Validator's reason", "Level in DOC-0004",
             "Level dates and source", "Sheen (DOH)", "Odor (DOH)", "Feature type (DOH)")


@dataclass(frozen=True)
class Pick:
    key: str
    label: str
    tip: str
    on: bool
    live: bool


@dataclass(frozen=True)
class Picker:
    """The Columns menu (D-157): what is in the table, what can be added, and, said in words rather than a faint
    grey, the columns with no values in these rows and the ones v1 doesn't use."""

    in_table: list[Pick]
    added: list[Pick]
    empty: list[Pick]
    not_used: list[Pick]


def picker(rows: Sequence[DatasetRow], shown: Sequence[str]) -> Picker:
    in_table = [Pick(c.key, c.label, "Always shown" if c.always else c.tip, c.key in shown, not c.always)
                for c in COLUMNS if c.main]
    extra = [c for c in COLUMNS if c.has is not None]
    has_data = {c.key: any(c.has(r) for r in rows) for c in extra if c.has is not None}
    return Picker(in_table, [Pick(c.key, c.label, c.tip, c.key in shown, True) for c in extra if has_data[c.key]],
                  [Pick(c.key, c.label, c.tip, False, False) for c in extra if not has_data[c.key]],
                  [Pick("", label, NOT_USED, False, False) for label in NOT_IN_V1])


def shown_columns(ask: Ask) -> list[Column]:
    chosen = set(DEFAULT if ask.columns is None else ask.columns) | {c.key for c in COLUMNS if c.always}
    table = [c for c in COLUMNS if c.key in chosen and c.key != "source"]
    return table + [BY_KEY["source"]]  # Source stays last, pinned at the right edge


# ---------- Filters and sorting ----------

def category_of(row: DatasetRow) -> str:
    return row.category or NOT_GROUPED


def location_of(row: DatasetRow) -> str:
    return row.location or NOT_MAPPED


def search_text(row: DatasetRow) -> str:
    """What the search box looks in, in lower case: the names, the sample, the place, and the method as printed, so
    "TOC" finds the rows the lab printed as "TOC by 415.3". Analyte aliases also use the row's CAS (D-158, D-160)."""
    return " ".join(filter(None, (row.analyte, row.analyte_printed, row.sample_id, row.location, row.location_id,
                                  row.method_printed, row.category,
                                  CATEGORY_SHORT.get(row.category or ""),
                                  *names_for(row.analyte, cas=row.cas_number or "")))).lower()


def _found(row: DatasetRow, text: str) -> bool:
    return text.lower() in search_text(row)


def batch_of(row: DatasetRow) -> str:
    return row.batch_id


# Each filter menu: what it reads from a row, and the choices the page was asked for.
FILTERS: dict[str, tuple[Callable[[DatasetRow], str], Callable[[Ask], tuple[str, ...]]]] = {
    "category": (category_of, lambda a: a.categories),
    "location": (location_of, lambda a: a.locations),
    "batch": (batch_of, lambda a: a.batches),
}


def filtered(rows: Sequence[DatasetRow], ask: Ask, leave_out: str = "") -> list[DatasetRow]:
    """The rows the search and filters keep; leave_out names one filter to ignore, for that filter's own counts."""
    return [r for r in rows if (not ask.q or _found(r, ask.q))
            and all(name == leave_out or not chosen(ask) or of(r) in chosen(ask)
                    for name, (of, chosen) in FILTERS.items())]


@dataclass(frozen=True)
class Option:
    value: str
    count: int
    on: bool


def _street_order(name: str) -> tuple[bool, str, str]:
    """1502 Buttonwood Place by street, then number, as the board lists them; Not grouped and Not mapped last."""
    house, _, street = name.partition(" ")
    last = name in (NOT_GROUPED, NOT_MAPPED)
    return (last, street.lower(), house.zfill(8)) if house.isdigit() else (last, name.lower(), "")


def options(rows: Sequence[DatasetRow], ask: Ask, which: str) -> list[Option]:
    """A filter's choices, each with how many rows it keeps given the other filters."""
    of, chosen_in = FILTERS[which]
    chosen = chosen_in(ask)
    counts: dict[str, int] = {}
    for row in filtered(rows, ask, leave_out=which):
        counts[of(row)] = counts.get(of(row), 0) + 1
    for value in chosen:  # a filter that keeps no row still shows, so it can be cleared
        counts.setdefault(value, 0)
    return [Option(v, counts[v], v in chosen) for v in sorted(counts, key=_street_order)]


def sorted_rows(rows: Sequence[DatasetRow], ask: Ask) -> list[DatasetRow]:
    """Sorted by the chosen column, then by sample and analyte; blanks last both ways."""
    by = BY_KEY[ask.sort].sort
    ordered = sorted(rows, key=lambda r: (r.sample_id, r.analyte.lower()))
    present = [r for r in ordered if not key(by(r))[0]]
    present.sort(key=lambda r: key(by(r))[1], reverse=ask.desc)
    return present + [r for r in ordered if key(by(r))[0]]


# ---------- The page ----------

@dataclass(frozen=True)
class Header:
    column: Column
    href: str
    sort: str  # ascending, descending or none, for aria-sort


@dataclass(frozen=True)
class RowView:
    """One table row, with what the page's own script filters on as the user types or ticks (D-157)."""

    cells: list[Cell]
    waiting: bool
    shown: bool
    category: str
    location: str
    text: str
    sample: str
    names: tuple[str, ...]
    batch: str = ""


@dataclass(frozen=True)
class RunLine:
    """One batch the Dataset shows: who approved it and when, or that it waits for review."""

    batch_code: str
    lab: str
    approved: bool
    approved_by: str
    approved_on: str
    decisions: int
    rows: int


def _links(conn: psycopg.Connection, rows: Sequence[DatasetRow]) -> Links:
    batches = sorted({r.batch_id for r in rows})
    read_for = {b: frozenset(d.doc_code for d in queries.batch_documents(conn, b)) for b in batches}
    codes = sorted({s.doc_code for r in rows for s in r.sources.values()}
                   | {c.level.source.doc_code for r in rows for c in r.comparisons})
    return Links(read_for, queries.document_urls(conn, codes), {b: _limit_pages(conn, b) for b in batches})


_LIMIT_PAGES: dict[str, dict[tuple[str, str], int]] = {}


def _limit_pages(conn: psycopg.Connection, batch_code: str) -> dict[tuple[str, str], int]:
    """Read once per batch: the stored pages never change while the app runs."""
    if batch_code not in _LIMIT_PAGES:
        _LIMIT_PAGES[batch_code] = limit_pages(conn, batch_code)
    return _LIMIT_PAGES[batch_code]


def _run_lines(conn: psycopg.Connection, runs: Sequence[DatasetRun], rows: Sequence[DatasetRow]) -> list[RunLine]:
    lines = []
    for run in runs:
        mine = [r for r in rows if r.batch_id == run.batch_code]
        lines.append(RunLine(run.batch_code, next((r.lab for r in mine if r.lab), "") or "", run.status == "approved",
                             (run.approved_by or "").upper(),
                             on_date(run.approved_at.astimezone(HAWAII).date()) if run.approved_at else "",
                             answered_count(conn, run.run_id), len(mine)))
    return lines


# Columns of numbers sort highest first on the first click (D-157); others A to Z.
HIGHEST_FIRST = {"result", "result_ug", "mdl", "mrl", "levels", "level_doc5", "stage", "exceeds", "collected"}


def _headers(columns: Sequence[Column], ask: Ask, path: str) -> list[Header]:
    heads = []
    for c in columns:
        current = ask.sort == c.key
        flipped = replace(ask, sort=c.key, desc=not ask.desc if current else c.key in HIGHEST_FIRST, export=False)
        heads.append(Header(c, path + query(flipped),
                            ("descending" if ask.desc else "ascending") if current else "none"))
    return heads


def table_context(conn: psycopg.Connection, pool: Sequence[DatasetRow], ask: Ask, path: str) -> dict[str, object]:
    """The filters, the columns and the rows they keep, each cell linked to its page."""
    columns = shown_columns(ask)
    links = _links(conn, pool)
    kept = {id(r) for r in filtered(pool, ask)}
    # Every row of the pool is on the page, the ones the filters don't keep hidden, so the page's script can filter
    # as the user types without asking the server again.
    rows = [RowView([c.cell(r, links) for c in columns], r.review_status == "waiting", id(r) in kept,
                    category_of(r), location_of(r), search_text(r), r.sample_id,
                    (r.analyte, *names_for(r.analyte, cas=r.cas_number or "")), batch_of(r))
            for r in sorted_rows(pool, ask)]
    shown = replace(ask, export=False)
    return {
        "columns": columns, "headers": _headers(columns, ask, path), "rows": rows,
        "categories": options(pool, ask, "category"), "locations": options(pool, ask, "location"),
        "batches": options(pool, ask, "batch"),
        "picker": picker(pool, [c.key for c in columns]), "count": len(kept), "pool": len(pool),
        "filtering": bool(ask.q or ask.categories or ask.locations or ask.batches),
        "clear_href": path + query(replace(shown, q="", categories=(), locations=(), batches=())),
        "clear_category_href": path + query(replace(shown, categories=())),
        "clear_location_href": path + query(replace(shown, locations=())),
        "clear_batch_href": path + query(replace(shown, batches=())),
    }


def page_context(conn: psycopg.Connection, ask: Ask) -> dict[str, object]:
    """The Dataset: every approved batch's rows; with Reviewed only off, also the rows waiting for review (D-138).
    Before any batch is approved, Reviewed only opens on the empty state, which offers both ways on."""
    whole = dataset(conn, reviewed_only=False)
    reviewed = [r for r in whole.rows if r.review_status in REVIEWED]
    pool = reviewed if ask.reviewed_only else whole.rows
    waiting_runs = [r for r in whole.runs if r.status != "approved"]
    shown_runs = [r for r in whole.runs if (r.status == "approved" or not ask.reviewed_only)
                  and (not ask.batches or r.batch_code in ask.batches)]
    context: dict[str, object] = {
        "ask": ask, "path": "/dataset", "practice": False, "query": query,
        "empty": ask.reviewed_only and not reviewed,
        "waiting": _run_lines(conn, waiting_runs, whole.rows),
        "waiting_rows": sum(1 for r in whole.rows if r.review_status == "waiting"),
        "runs": _run_lines(conn, shown_runs, whole.rows),
        "reviewed_count": len(reviewed),
        "export_href": "/dataset" + query(replace(ask, export=True)),
        "close_href": "/dataset" + query(replace(ask, export=False)),
        "flip_href": "/dataset" + query(replace(ask, reviewed_only=not ask.reviewed_only, export=False)),
    }
    if not context["empty"]:
        context.update(table_context(conn, pool, ask, "/dataset"))
    return context


def practice_context(conn: psycopg.Connection, run_id: int, ask: Ask) -> dict[str, object]:
    """D-128: the practice reviewer's rows, worked out from their practice answers, as the Dataset would show them
    once approved. Nothing is approved; Export is off."""
    rows = run_dataset_rows(conn, run_id, "practice")
    practice_ask = replace(ask, reviewed_only=True, export=False)
    return {"ask": practice_ask, "path": "/dataset/practice", "practice": True, "query": query, "empty": False,
            "waiting": [], "waiting_rows": 0, "runs": [], "reviewed_count": 0,
            "batch_code": rows[0].batch_id if rows else "", "lab": rows[0].lab if rows else "",
            **table_context(conn, rows, practice_ask, "/dataset/practice")}
