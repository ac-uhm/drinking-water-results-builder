"""The export (D-139 to D-141): results.csv, level_comparisons.csv, data_dictionary.csv and manifest.csv in one zip.

Only approved rows are exported; a draft never is (acceptance test 3). Plain Python: no FastAPI.
"""

import csv
import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg

from app.costs import PRICES, PRICES_AS_OF
from app.dataset import DatasetRow, dataset
from app.rules import Level
from db.dataset_queries import DatasetRun, answered_count

HAWAII = timezone(timedelta(hours=-10), "HST")

# results.csv's columns, in order: the Export board's preview, plus what docs/proposal.md lists for each row
# (batch, analyte as printed, CAS number, printed method, lab and validator qualifiers, a link to the page).
# The same columns whatever the table on screen shows, so scripts that read the file keep working (D-137).
RESULT_COLUMNS = [
    "sample_id", "batch_id", "analyte", "analyte_printed", "category", "cas_number", "value", "value_printed", "unit",
    "final_qualifier", "lab_qualifier", "validator_qualifier", "bias", "detected", "mdl", "mrl", "method",
    "method_printed", "collected_date", "location_id", "location", "location_type", "location_status", "latitude",
    "longitude", "coordinate_source", "sample_type", "sampling_condition", "flushing_stage", "validation_stage",
    "lab_package_level", "agency", "lab", "exceeds_any_level", "limit_above_any_level", "review_status",
    "source_doc_id", "source_page", "source_url",
]

COMPARISON_COLUMNS = [
    "sample_id", "batch_id", "analyte", "method", "value", "unit", "detected", "level_value", "level_unit",
    "level_basis", "level_effective_from", "level_effective_to", "level_source_doc_id", "level_source_page",
    "above_level", "limit_above_level",
]

MANIFEST_COLUMNS = [
    "batch_id", "reviewed_by", "approved_date", "decision_count", "rulebook_version", "model", "model_requests",
    "estimated_cost_usd", "price_source", "prices_as_of", "row_count", "exported_at",
]

LEVELS_NOT_LOADED = "The analyte has no screening level loaded"

# data_dictionary.csv: column, the table column it is shown as, type, what it means, and when it is blank.
DICTIONARY = [
    ("sample_id", "Sample", "text", "Field sample ID as printed on the lab report", "Never"),
    ("batch_id", "Batch", "text", "Lab batch (sample delivery group) the result was reported in", "Never"),
    ("analyte", "Analyte", "text", "Standard analyte name: the lab's printed name (D-109)", "Never"),
    ("analyte_printed", "Analyte as printed", "text", "Analyte name exactly as printed on the source page", "Never"),
    ("category", "Category", "text", ("The app's grouping, by the method the lab printed on the results page (D-147): "
     "Volatile organic compounds for EPA 524.2, Total organic carbon for TOC by 415.3. Not printed in the reports"),
     "The printed method is not grouped"),
    ("cas_number", "CAS number", "text", "CAS registry number printed on the page, after its check digit passes",
     "Not printed, or the check digit fails"),
    ("value", "Result", "number", ("Result in unit. For a non-detect the value is blank and the printed number is "
     "the limit it was reported at (R9). A spot check the reviewer fixed takes the reviewer's value"), "detected is no"),
    ("value_printed", "Result as printed", "text", "The number printed on the source page", "Nothing printed"),
    ("unit", "Unit", "text", "Unit as printed: ug/L or mg/L", "Never"),
    ("final_qualifier", "Qualifier", "text", "The validator's qualifier, or the lab's if the validator gave none (R6)",
     "Neither gave one"),
    ("lab_qualifier", "Lab qualifier", "text", "Qualifier printed by the lab", "The lab gave none"),
    ("validator_qualifier", "Validator qualifier", "text",
     "Qualifier from the validation report, as the reviewer accepted or fixed it", "The validator gave none"),
    ("bias", "Bias", "text", "high or low, from a J+ or J- qualifier (R6)", "No J+ or J-"),
    ("detected", "Detected", "text", ("no for a U or UJ result, yes for a result with a value, rejected for R, "
     "unknown otherwise (R8, R9)"), "Never"),
    ("mdl", "MDL", "number", "Method detection limit as printed, in unit", "Not printed"),
    ("mrl", "MRL", "number", "Method reporting limit as printed, in unit", "Not printed"),
    ("method", "Method", "text", ("Method used: the package's own statement when the reviewer accepted it, "
     "otherwise the method as printed (R14)"), "Never"),
    ("method_printed", "Method as printed", "text", "Method as printed on the results page", "Never"),
    ("collected_date", "Collected", "date", "Collection date from the lab report (YYYY-MM-DD)", "Not printed"),
    ("location_id", "Location ID", "text", "Navy location ID", "No location, such as a trip blank (R13)"),
    ("location", "Location", "text", "Street address of the location", "No location, such as a trip blank (R13)"),
    ("location_type", "Location type", "text", "residential, non_residential, school, hydrant or street_intersection",
     "No location"),
    ("location_status", "Location status", "text", ("located, approximate_intersection, not_applicable_trip_blank, "
     "not_in_navy_results_table, conflicting_sources or other (R13)"), "Never"),
    ("latitude", "Always exported", "number", ("Decimal degrees. Navy: the dashboard's estimated coordinate for "
     "location_id. DOH: placed manually at the street and cross street"), "No mapped location, such as a trip blank"),
    ("longitude", "Always exported", "number", "Decimal degrees, from the same place as latitude",
     "No mapped location, such as a trip blank"),
    ("coordinate_source", "Coordinate source", "text", "safe_waters_dashboard or manual_marker", "No mapped location"),
    ("sample_type", "Sample type", "text", "normal, field_duplicate or trip_blank (R4)",
     "No report states it, such as 220113-I1-JT01 (D-108)"),
    ("sampling_condition", "Sampling condition", "text", "24_hour_post_flush or 72_hour_stagnation (R4)",
     "Not stated"),
    ("flushing_stage", "Flushing stage", "number", ("Flushing stage of the zone: 2 or 4. Not the EPA validation "
     "stage (R12)"), "Never"),
    ("validation_stage", "Validation stage", "text", ("EPA validation stage of the validation report: Stage 2A or "
     "Stage 4 (R12)"), "No validation report, or not read"),
    ("lab_package_level", "Lab package level", "text", "Level of the lab report package: Level 2, 3 or 4 (R12)",
     "Not printed"),
    ("agency", "Agency", "text", "Navy or DOH: whose sampling the result comes from", "Never"),
    ("lab", "Lab", "text", "Laboratory that analysed the sample", "Not printed on a page the app can cite"),
    ("exceeds_any_level", "Exceeds any level", "text", ("yes when the result is above any screening level it was "
     "compared with (R11). A non-detect is never an exceedance"), LEVELS_NOT_LOADED),
    ("limit_above_any_level", "Levels compared", "text", ("yes when the MDL, or a non-detect's reported limit, is "
     "above any screening level it was compared with (R15)"), LEVELS_NOT_LOADED),
    ("review_status", "Review", "text", ("approved: the batch was approved as read. fixed: the reviewer fixed a value "
     "on this row"), "Never"),
    ("source_doc_id", "Source", "text", "Document the value is printed in", "Never"),
    ("source_page", "Source", "number", "Page of source_doc_id where the value is printed", "Never"),
    ("source_url", "Source", "text", "Link to that page of the public PDF", "Never"),
]


@dataclass(frozen=True)
class ManifestRow:
    run: DatasetRun
    decision_count: int
    row_count: int


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _csv(header: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([[_cell(v) for v in row] for row in rows])
    return out.getvalue()


def results_csv(rows: Sequence[DatasetRow]) -> str:
    return _csv(RESULT_COLUMNS, [[getattr(row, name) for name in RESULT_COLUMNS] for row in rows])


def level_comparisons_csv(rows: Sequence[DatasetRow]) -> str:
    """One row per result and screening level compared (D-072)."""
    lines = []
    for row in rows:
        for c in row.comparisons:
            lines.append([row.sample_id, row.batch_id, row.analyte, row.method, row.value, row.unit, row.detected,
                          c.level.value, c.level.unit, c.level.basis, c.level.effective_from, c.level.effective_to,
                          c.level.source.doc_code, c.level.source.page_number,
                          "yes" if c.above else "no", "yes" if c.limit_above else "no"])
    return _csv(COMPARISON_COLUMNS, lines)


def data_dictionary_csv() -> str:
    return _csv(["column_name", "table_column", "type", "description", "blank_when"], DICTIONARY)


def manifest_csv(entries: Sequence[ManifestRow], rulebook_version: str, exported_at: datetime) -> str:
    """One row per approved run in the export (D-141): who approved it, when, its answers, the rulebook version, and
    what preparing it cost at dated prices (D-117)."""
    lines = []
    for entry in entries:
        run = entry.run
        price = PRICES.get(run.model)
        lines.append([run.batch_code,
                      (run.approved_by or "").upper() or None,
                      run.approved_at.astimezone(HAWAII).date().isoformat() if run.approved_at else None,
                      entry.decision_count, rulebook_version, run.model, run.requests, run.cost_usd,
                      price.source if price else None, PRICES_AS_OF.isoformat() if price else None,
                      entry.row_count, exported_at.astimezone(HAWAII).isoformat(timespec="seconds")])
    return _csv(MANIFEST_COLUMNS, lines)


def export_zip(rows: Sequence[DatasetRow], manifest: Sequence[ManifestRow], rulebook_version: str,
               exported_at: datetime) -> bytes:
    """The four files in one zip. Only approved rows may be passed in: the caller filters drafts out."""
    if any(row.review_status not in ("approved", "fixed") for row in rows):
        raise ValueError("Only approved rows are exported.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("results.csv", results_csv(rows))
        archive.writestr("level_comparisons.csv", level_comparisons_csv(rows))
        archive.writestr("data_dictionary.csv", data_dictionary_csv())
        archive.writestr("manifest.csv", manifest_csv(manifest, rulebook_version, exported_at))
    return buffer.getvalue()


def build_export(conn: psycopg.Connection, rulebook_version: str, exported_at: datetime,
                 levels: dict[str, list[Level]] | None = None) -> bytes:
    """Everything reviewed: every approved run's rows, with its manifest line. Drafts are never read here."""
    reviewed = dataset(conn, reviewed_only=True, levels=levels)
    counts: dict[str, int] = {}
    for row in reviewed.rows:
        counts[row.batch_id] = counts.get(row.batch_id, 0) + 1
    manifest = [ManifestRow(run, answered_count(conn, run.run_id), counts.get(run.batch_code, 0))
                for run in reviewed.runs]
    return export_zip(reviewed.rows, manifest, rulebook_version, exported_at)
