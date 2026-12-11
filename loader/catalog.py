"""Which rows of the archive catalog (registry/documents.csv) load, and how each links to a batch.

Scope (D-073, D-080, D-082): rows with I1 in zones and phase emergency_response whose file has been
archived (status done). A duplicate keeps its own document row but no pages, and links to its
original's batch as another copy (D-083: no batch is made from a duplicate's own SDG).
"""

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Agency = Literal["Navy", "DOH"]
Role = Literal["lab_report", "validation_report", "review_report", "validated_table", "other_copy"]

AGENCY_BY_GROUP: dict[str, Agency] = {"navy_lab_collection": "Navy", "doh_lab_collection": "DOH"}

# The catalog's document types that belong to a batch, and their role in it. A DOH validation
# checklist does the work of a validation report for its lab job.
ROLE_BY_TYPE: dict[str, Role] = {
    "lab_report": "lab_report",
    "data_validation_report": "validation_report",
    "data_validation_checklist": "validation_report",
    "data_review_report": "review_report",
}

STAGES = {"stage_2": 2, "stage_4": 4}

# Documents whose every page gets a full image, because v1 opens them in the document view:
# C22A016's four documents, the Navy data summaries and results table, and the context documents
# (one DOH amendment memo and four news releases) (D-087, D-088, D-107).
PAGE_IMAGE_DOCUMENTS = frozenset({
    "DOC-0041", "DOC-0042", "DOC-0077", "DOC-0111",
    "DOC-0002", "DOC-0004", "DOC-0005",
    "DOC-0149", "DOC-0151", "DOC-0161", "DOC-0164", "DOC-0165",
})
# Every loaded document gets a thumbnail of its first pages, for its document stack (D-089).
THUMBNAIL_PAGES = 3


@dataclass(frozen=True)
class CatalogRow:
    doc_id: str
    group: str
    title: str
    url: str
    paths: tuple[str, ...]  # relative to the archive root, in the catalog's order
    doc_type: str
    date_as_listed: str | None
    zones: tuple[str, ...]
    phase: str
    stage: str | None
    sdg: str | None
    duplicate_of: str | None
    status: str
    sha256: str | None

    @property
    def hashes(self) -> tuple[str, ...]:
        """One SHA-256 per file in paths, in the same order; the catalog separates them with "; "."""
        return _split(self.sha256 or "")

    @property
    def pdf_paths(self) -> tuple[str, ...]:
        """The PDF files that hold the document's pages. A web capture saved as PDF and HTML uses its PDF."""
        return tuple(p for p in self.paths if p.lower().endswith(".pdf"))


@dataclass(frozen=True)
class BatchLink:
    batch_code: str
    agency: Agency
    flushing_stage: int
    doc_id: str
    role: Role


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(";") if part.strip())


def _blank_to_none(value: str) -> str | None:
    return value.strip() or None


def parse_row(raw: dict[str, str]) -> CatalogRow:
    return CatalogRow(
        doc_id=raw["doc_id"].strip(),
        group=raw["group"].strip(),
        title=raw["title_as_posted"].strip(),
        url=raw["source_url"].strip(),
        paths=_split(raw["local_path"]),
        doc_type=raw["doc_type"].strip(),
        date_as_listed=_blank_to_none(raw["date_as_listed"]),
        zones=_split(raw["zones"]),
        phase=raw["phase"].strip(),
        stage=_blank_to_none(raw["stage"]),
        sdg=_blank_to_none(raw["sdg"]),
        duplicate_of=_blank_to_none(raw["duplicate_of"]),
        status=raw["status"].strip(),
        sha256=_blank_to_none(raw["sha256"]),
    )


def read_catalog(path: Path) -> list[CatalogRow]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return [parse_row(raw) for raw in csv.DictReader(file)]


def in_scope(row: CatalogRow) -> bool:
    """A Zone I1 flushing document whose file is in the archive."""
    return "I1" in row.zones and row.phase == "emergency_response" and row.status == "done"


def batch_links(rows: list[CatalogRow]) -> list[BatchLink]:
    """Each in-scope document that belongs to a lab batch, with its batch and role, in catalog order."""
    by_id = {row.doc_id: row for row in rows}
    links = []
    for row in rows:
        original = by_id.get(row.duplicate_of) if row.duplicate_of else row
        if original is None:
            raise ValueError(f"{row.doc_id} is a copy of {row.duplicate_of}, which is not in the catalog")
        agency = AGENCY_BY_GROUP.get(original.group)
        role = ROLE_BY_TYPE.get(original.doc_type)
        if agency is None or role is None or original.sdg is None or original.stage not in STAGES:
            continue
        links.append(BatchLink(
            batch_code=original.sdg, agency=agency, flushing_stage=STAGES[original.stage],
            doc_id=row.doc_id, role="other_copy" if row.duplicate_of else role))
    return links
