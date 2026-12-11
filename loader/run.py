"""Load every in-scope catalog document into the database, one document per transaction.

A document whose stored hash and page count already match the archive is skipped, so a load that
stops part way can simply be run again.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import psycopg

from loader import store
from loader.catalog import (
    PAGE_IMAGE_DOCUMENTS,
    THUMBNAIL_PAGES,
    CatalogRow,
    batch_links,
    in_scope,
    read_catalog,
)
from loader.pdf import (
    PAGE_IMAGE_WIDTH,
    THUMBNAIL_WIDTH,
    open_pdfs,
    read_layouts,
    render,
)
from loader.places import load_places

CATALOG = Path("registry/documents.csv")


@dataclass(frozen=True)
class Loaded:
    doc_id: str
    pages: int
    images: int
    skipped: bool = False
    note: str = ""


def checked_hash(root: Path, row: CatalogRow) -> tuple[str | None, str]:
    """The catalog's hash once the archived file is shown to match it, with a note when it can't be checked."""
    if len(row.paths) != 1:
        return None, f"hash not checked: {len(row.paths)} files"
    if row.sha256 is None:
        return None, "hash not checked: none in the catalog"
    actual = hashlib.sha256((root / row.paths[0]).read_bytes()).hexdigest()
    if actual != row.sha256:
        raise SystemExit(f"{row.doc_id}: the archived file does not match the catalog's hash. Nothing more was loaded.")
    return row.sha256, ""


def load_document(conn: psycopg.Connection, root: Path, row: CatalogRow) -> Loaded:
    sha256, note = checked_hash(root, row)
    with open_pdfs([root / path for path in row.pdf_paths]) as pdf_pages:
        if sha256 is not None and store.loaded_hash(conn, row.doc_id) == (sha256, len(pdf_pages)):
            return Loaded(row.doc_id, len(pdf_pages), 0, skipped=True)
        with conn.transaction():
            document_id = store.upsert_document(conn, row, sha256, len(pdf_pages))
            if row.duplicate_of:  # a copy keeps its row, not its pages (D-082)
                return Loaded(row.doc_id, 0, 0, note=f"copy of {row.duplicate_of}")
            layouts = read_layouts(pdf_pages)
            page_ids = store.upsert_pages(conn, document_id, layouts)
            images = 0
            for number, page in enumerate(pdf_pages, start=1):
                if row.doc_id in PAGE_IMAGE_DOCUMENTS:
                    store.upsert_image(conn, page_ids[number], "page", render(page, PAGE_IMAGE_WIDTH))
                    images += 1
                if number <= THUMBNAIL_PAGES:
                    store.upsert_image(conn, page_ids[number], "thumbnail", render(page, THUMBNAIL_WIDTH))
    return Loaded(row.doc_id, len(layouts), images, note=note)


def load_all(conn: psycopg.Connection, root: Path) -> list[Loaded]:
    rows = [row for row in read_catalog(root / CATALOG) if in_scope(row)]
    loaded = []
    for row in rows:
        result = load_document(conn, root, row)
        print(f"{result.doc_id}: {'skipped, already loaded' if result.skipped else f'{result.pages} pages'}"
              f"{f', {result.images} page images' if result.images else ''}{f' ({result.note})' if result.note else ''}",
              flush=True)
        loaded.append(result)
    with conn.transaction():
        store.link_copies(conn, rows)
        store.upsert_batch_links(conn, batch_links(rows))
    print(load_places(conn), flush=True)
    return loaded
