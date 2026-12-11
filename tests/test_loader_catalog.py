"""Which catalog rows load, and the batch and role each document gets."""

from dataclasses import replace
from pathlib import Path

from loader.catalog import BatchLink, CatalogRow, batch_links, in_scope, read_catalog

HEADER = ("doc_id,group,title_as_posted,source_url,local_path,doc_type,date_as_listed,zones,phase,stage,sdg,"
          "duplicate_of,status,sha256")


def row(doc_id: str, group: str = "navy_lab_collection", doc_type: str = "lab_report", zones: tuple[str, ...] = ("I1",),
        phase: str = "emergency_response", stage: str | None = "stage_4", sdg: str | None = "C22A016",
        duplicate_of: str | None = None, status: str = "done") -> CatalogRow:
    return CatalogRow(doc_id=doc_id, group=group, title="Test", url="https://example.org", paths=("raw/test.pdf",),
                      doc_type=doc_type, date_as_listed=None, zones=zones, phase=phase, stage=stage, sdg=sdg,
                      duplicate_of=duplicate_of, status=status, sha256=None)


def test_read_catalog_splits_paths_and_zones_and_blanks_empty_values(tmp_path: Path) -> None:
    csv_file = tmp_path / "documents.csv"
    csv_file.write_text(
        HEADER + "\n"
        'DOC-0007,zone_page_er,Listing,https://example.org,"a/p1.pdf; a/p2.pdf",library_listing,2022-02-09,'
        '"I1; D1",emergency_response,stage_4,,,done,\n',
        encoding="utf-8")
    [parsed] = read_catalog(csv_file)
    assert parsed.paths == ("a/p1.pdf", "a/p2.pdf")
    assert parsed.zones == ("I1", "D1")
    assert parsed.sdg is None and parsed.sha256 is None
    assert parsed.date_as_listed == "2022-02-09"


def test_a_web_capture_uses_its_pdf_and_an_html_only_page_has_none() -> None:
    capture = replace(row("DOC-0164"), paths=("web/capture.pdf", "web/capture.html"))
    html_only = replace(row("DOC-0169"), paths=("web/page.html",))
    assert capture.pdf_paths == ("web/capture.pdf",)
    assert html_only.pdf_paths == ()


def test_scope_is_zone_i1_flushing_documents_in_the_archive() -> None:
    assert in_scope(row("DOC-0041"))
    assert in_scope(row("DOC-0001", zones=("I1", "D1")))
    assert not in_scope(row("DOC-0200", phase="ltm"))
    assert not in_scope(row("DOC-0201", zones=("D1",)))
    assert not in_scope(row("DOC-0161", status="to_find"))


def test_each_report_gets_its_role_in_its_batch() -> None:
    rows = [row("DOC-0041"), row("DOC-0077", doc_type="data_validation_report"),
            row("DOC-0111", doc_type="data_review_report"),
            row("DOC-0128", group="doh_lab_collection", doc_type="data_validation_checklist", sdg="981907")]
    assert batch_links(rows) == [
        BatchLink("C22A016", "Navy", 4, "DOC-0041", "lab_report"),
        BatchLink("C22A016", "Navy", 4, "DOC-0077", "validation_report"),
        BatchLink("C22A016", "Navy", 4, "DOC-0111", "review_report"),
        BatchLink("981907", "DOH", 4, "DOC-0128", "validation_report"),
    ]


def test_a_copy_joins_its_originals_batch_and_makes_no_batch_of_its_own() -> None:
    # DOC-0051 is listed as DA40924 but is byte-identical to DA40925's report (D-083).
    rows = [row("DOC-0051", sdg="DA40924", duplicate_of="DOC-0053"), row("DOC-0053", sdg="DA40925")]
    assert batch_links(rows) == [
        BatchLink("DA40925", "Navy", 4, "DOC-0051", "other_copy"),
        BatchLink("DA40925", "Navy", 4, "DOC-0053", "lab_report"),
    ]


def test_documents_outside_a_lab_batch_get_no_link() -> None:
    rows = [row("DOC-0005", group="zone_page_er", doc_type="results_crosstab", stage=None, sdg=None),
            row("DOC-0125", group="doh_lab_collection", doc_type="data_table", sdg=None),
            row("DOC-0150", group="doh_decision", doc_type="removal_action_report", stage=None, sdg=None,
                duplicate_of="DOC-0008"),
            row("DOC-0008", group="zone_page_er", doc_type="removal_action_report", stage=None, sdg=None)]
    assert batch_links(rows) == []
