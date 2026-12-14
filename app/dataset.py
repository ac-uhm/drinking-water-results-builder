"""The Dataset's rows: each run's rows as the code read them, with the run's answers applied (D-136).

Plain Python: no FastAPI. The rules that decide what an answer changes, the final qualifier, detected, bias and the
screening-level comparisons are in app/rules.py; this module only puts a row together from them.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import psycopg

from app.rules import (
    Changes,
    Comparison,
    FactRef,
    FixedReading,
    ItemAnswer,
    Level,
    Reviewed,
    Source,
    bias,
    changes_from_answers,
    compare,
    detected,
    final_qualifier,
    read_fixed_value,
)
from db import dataset_queries, queries
from db.dataset_queries import BaseRow, DatasetRun

# What a batch's reports print about the batch as a whole, with the page (R12). A batch not listed here leaves the
# column blank: nothing is guessed. C22A016's lab report prints no package level.
VALIDATION_STAGE = {"C22A016": ("Stage 2A", Source("DOC-0077", 3))}

REVIEW_STATUS = {"approved": "approved", "draft": "waiting", "practice": "practice"}

# D-147: the Dataset's Category, by the method the lab printed on the row's results page, never the method an answer
# set. DOC-0041 heads its VOC pages "Organic Analysis" with EPA 524.2 under it (pp. 4-18) and prints "TOC by 415.3" on
# its TOC rows (pp. 38-39). APC asks ETC to confirm the labels. A method not listed stays ungrouped: nothing is guessed.
CATEGORIES = {"EPA 524.2": "Volatile organic compounds", "TOC by 415.3": "Total organic carbon"}


# The short names the reports print for each category, so a search for either finds its rows: DOC-0077 p. 1's
# "Requested Analyses" column lists C22A016's samples as "VOCs" and "TOC".
CATEGORY_SHORT = {"Volatile organic compounds": "VOCs", "Total organic carbon": "TOC"}


def category(method_printed: str) -> str | None:
    return CATEGORIES.get(" ".join(method_printed.split()))


@dataclass
class DatasetRow:
    """One row of results.csv and the Dataset table: one sample × analyte × method (R5)."""

    sample_id: str
    batch_id: str
    analyte: str
    analyte_printed: str
    category: str | None  # D-147, D-152: by the method printed on the results page
    cas_number: str | None
    value: Decimal | None
    value_printed: str | None
    unit: str
    final_qualifier: str | None
    lab_qualifier: str | None
    validator_qualifier: str | None
    bias: str | None
    detected: str
    mdl: Decimal | None
    mrl: Decimal | None
    method: str
    method_printed: str
    collected_date: str | None
    location_id: str | None
    location: str | None
    location_type: str | None
    location_status: str
    latitude: float | None
    longitude: float | None
    coordinate_source: str | None
    sample_type: str | None
    sampling_condition: str | None
    flushing_stage: int
    validation_stage: str | None
    lab_package_level: str | None
    agency: str
    lab: str | None
    exceeds_any_level: str | None
    limit_above_any_level: str | None
    review_status: str
    source_doc_id: str
    source_page: int
    source_url: str
    # Not exported: the page each reviewed value comes from, for the links on screen, and its comparisons.
    sources: dict[str, Source] = field(default_factory=dict)
    fixed: set[str] = field(default_factory=set)
    fixed_by: dict[str, int] = field(default_factory=dict)  # each fixed value's review item, from 1
    comparisons: list[Comparison] = field(default_factory=list)


def item_answers(conn: psycopg.Connection, run_id: int) -> list[ItemAnswer]:
    """A run's review items with their latest answers and the facts they cover, as app/rules.py reads them. A practice
    run's items carry the practice reviewer's answers over the facts of the run it copies (D-122)."""
    facts = {f.fact_id: f for f in queries.run_facts(conn, run_id)}
    spot = queries.item_result_ids(conn, run_id)
    answers = []
    for n, item in enumerate(queries.run_items(conn, run_id), start=1):
        refs = tuple(FactRef(f.kind, f.sample_code, f.analyte, f.method, f.qualifier, f.reason,
                             Source(f.doc_code, f.page_number))
                     for f in (facts[i] for i in item.fact_ids if i in facts))
        answers.append(ItemAnswer(item.kind, item.state.latest.choice if item.state.latest else None,
                                  item.latest_corrected_value, refs, item.sample_code, spot.get(item.item_id),
                                  Source(item.doc_code, item.page_number), n))
    return answers


def number_in(text: str) -> Decimal | None:
    """The first number in a printed value, such as 1.00 in "1.00"; None if it gives none."""
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ""))
    try:
        return Decimal(match.group(0)) if match else None
    except InvalidOperation:
        return None


def _as_read(row: BaseRow, fix: Reviewed | None) -> FixedReading:
    """The lab's value, printed number and qualifier: as the code read them, or, after a spot check the reviewer
    fixed, as the reviewer read the page. The fix replaces the whole reading, so a value and a U never sit together."""
    if fix is None or fix.value is None:
        return FixedReading(row.value, row.value_printed, row.lab_qualifier)
    return read_fixed_value(fix.value)


def _levels_for(row: BaseRow, levels: dict[str, list[Level]]) -> list[Level]:
    return levels.get(row.analyte.lower(), []) or levels.get(row.analyte_printed.lower(), [])


def _flag(comparisons: list[Comparison], above: bool) -> str | None:
    """yes or no over every level compared; blank when the analyte has no level, so "no" is never claimed."""
    if not comparisons:
        return None
    hits = [c.above if above else c.limit_above for c in comparisons]
    return "yes" if any(hits) else "no"


def _limit(row: BaseRow, lab: FixedReading, is_detected: str) -> Decimal | None:
    """R15: the MDL, or for a non-detect the limit it was reported at (its printed number, R9)."""
    if is_detected == "no":
        return number_in(lab.value_printed or "") or row.mrl
    return row.mdl


def _apply(row: BaseRow, changes: Changes, out: dict[str, object], sources: dict[str, Source],
           fixed: dict[str, int | None]) -> None:
    """Put the answers' changes on one row: sample type (R4), method used (R14) and validator qualifier (R6). A fixed
    value is kept with the item that fixed it."""
    for name, reviewed in (("sample_type", changes.sample_types.get(row.sample_code)),
                           ("method", changes.methods.get(row.analyte_printed.lower())
                            or changes.methods.get(row.analyte.lower())),
                           ("validator_qualifier", changes.validator_qualifiers.get(
                               (row.sample_code, row.analyte_printed.lower()))
                            or changes.validator_qualifiers.get((row.sample_code, row.analyte.lower())))):
        if reviewed is None:
            continue
        out[name] = reviewed.value
        if reviewed.source:
            sources[name] = reviewed.source
        if reviewed.fixed:
            fixed[name] = reviewed.item


def dataset_row(row: BaseRow, changes: Changes, status: str, levels: dict[str, list[Level]]) -> DatasetRow:
    """One row with its run's answers applied (D-136), its final qualifier, detected and bias (R6, R8, R9) and its
    comparisons with every screening level for its analyte (R11, R15)."""
    sources: dict[str, Source] = {}
    fixed: dict[str, int | None] = {}
    out: dict[str, object] = {"sample_type": row.sample_type, "method": row.method_used or row.method_printed,
                              "validator_qualifier": row.validator_qualifier}
    _apply(row, changes, out, sources, fixed)
    fix = changes.values.get(row.result_id)
    lab = _as_read(row, fix)
    if fix is not None:
        fixed["value"] = fix.item
        if fix.source:
            sources["value"] = fix.source
    value = lab.value
    validator = out["validator_qualifier"]
    final = final_qualifier(lab.qualifier, None if validator is None else str(validator))
    is_detected = detected(final, value)
    comparisons = compare(value, row.unit, is_detected == "yes", _limit(row, lab, is_detected),
                          _levels_for(row, levels))
    stage = VALIDATION_STAGE.get(row.batch_code)
    if stage:
        sources["validation_stage"] = stage[1]
    if row.location_doc and row.location_page:
        sources["location"] = Source(row.location_doc, row.location_page)
    return DatasetRow(
        sample_id=row.sample_code, batch_id=row.batch_code, analyte=row.analyte, analyte_printed=row.analyte_printed,
        category=category(row.method_printed), cas_number=row.cas_number, value=value, value_printed=lab.value_printed, unit=row.unit,
        final_qualifier=final, lab_qualifier=lab.qualifier,
        validator_qualifier=None if validator is None else str(validator), bias=bias(final), detected=is_detected,
        mdl=row.mdl, mrl=row.mrl, method=str(out["method"]), method_printed=row.method_printed,
        collected_date=row.collected_on.isoformat() if row.collected_on else None,
        location_id=row.location_code, location=row.address, location_type=row.location_type,
        location_status=row.location_status, latitude=row.latitude, longitude=row.longitude,
        coordinate_source=row.coordinate_source,
        sample_type=None if out["sample_type"] is None else str(out["sample_type"]),
        sampling_condition=row.sampling_condition, flushing_stage=row.flushing_stage,
        validation_stage=stage[0] if stage else None, lab_package_level=None, agency=row.agency, lab=row.lab,
        exceeds_any_level=_flag(comparisons, above=True), limit_above_any_level=_flag(comparisons, above=False),
        review_status="fixed" if fixed and status == "approved" else REVIEW_STATUS.get(status, status),
        source_doc_id=row.doc_code, source_page=row.page_number, source_url=f"{row.pdf_url}#page={row.page_number}",
        sources=sources, fixed=set(fixed), fixed_by={k: n for k, n in fixed.items() if n is not None},
        comparisons=comparisons)


def run_dataset_rows(conn: psycopg.Connection, run_id: int, status: str,
                     levels: dict[str, list[Level]] | None = None) -> list[DatasetRow]:
    """Every row of one run with its answers applied. The status says how the rows are marked: approved, draft
    (waiting for review) or practice (the practice reviewer's preview, D-128). Levels default to printed_levels."""
    changes = changes_from_answers(item_answers(conn, run_id))
    known = dataset_queries.printed_levels(conn) if levels is None else levels
    return [dataset_row(row, changes, status, known) for row in dataset_queries.base_rows(conn, run_id)]


@dataclass(frozen=True)
class Dataset:
    runs: list[DatasetRun]
    rows: list[DatasetRow]


def dataset(conn: psycopg.Connection, reviewed_only: bool = True,
            levels: dict[str, list[Level]] | None = None) -> Dataset:
    """The Dataset: every approved run's rows; with reviewed_only off, also the rows of batches still waiting for
    review (D-138). Drafts are shown, never exported: the export asks for reviewed_only. Each row is compared with the
    levels given, or by default with every level in printed_levels."""
    runs = [r for r in dataset_queries.dataset_runs(conn) if r.status == "approved" or not reviewed_only]
    known = dataset_queries.printed_levels(conn) if levels is None else levels
    rows = [row for run in runs for row in run_dataset_rows(conn, run.run_id, run.status, known)]
    return Dataset(runs, rows)
