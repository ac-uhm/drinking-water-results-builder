"""Each archived file is checked against its own catalog hash before a document loads."""

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from loader.catalog import CatalogRow
from loader.run import checked_hash


def row(paths: tuple[str, ...], sha256: str | None) -> CatalogRow:
    return CatalogRow(doc_id="DOC-0164", group="public_communication", title="Test", url="https://example.org",
                      paths=paths, doc_type="press_release", date_as_listed=None, zones=("I1",),
                      phase="emergency_response", stage=None, sdg=None, duplicate_of=None, status="done",
                      sha256=sha256)


def archived(root: Path, name: str, content: bytes) -> str:
    (root / name).write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def test_a_single_file_is_checked_and_its_hash_kept(tmp_path: Path) -> None:
    digest = archived(tmp_path, "report.pdf", b"%PDF report")
    assert checked_hash(tmp_path, row(("report.pdf",), digest)) == (digest, "")


def test_a_page_saved_as_pdf_and_html_checks_each_file_against_its_own_hash(tmp_path: Path) -> None:
    # The catalog lists one hash per file, in the order of local_path (catalog/README.md).
    pdf = archived(tmp_path, "page.pdf", b"%PDF page")
    html = archived(tmp_path, "page.html", b"<html>page</html>")
    capture = row(("page.pdf", "page.html"), f"{pdf}; {html}")
    assert checked_hash(tmp_path, capture) == (None, "2 files checked")
    with pytest.raises(SystemExit, match="page.html does not match"):
        checked_hash(tmp_path, replace(capture, sha256=f"{pdf}; {pdf}"))


def test_a_missing_or_short_hash_list_is_reported(tmp_path: Path) -> None:
    pdf = archived(tmp_path, "page.pdf", b"%PDF page")
    assert checked_hash(tmp_path, row(("page.pdf",), None)) == (None, "hash not checked: none in the catalog")
    with pytest.raises(SystemExit, match="2 files but 1 hashes"):
        checked_hash(tmp_path, row(("page.pdf", "page.html"), pdf))
