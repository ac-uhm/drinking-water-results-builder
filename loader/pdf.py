"""Page text, word positions and images from an archived document's PDF files, with PyMuPDF.

A document saved as several PDFs (such as a listing captured one screen at a time) is numbered
as one document: the pages of the second file follow the pages of the first.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pymupdf

# The width of the page image in the document view, matching the canvas board (1100 x 1424 for a letter page).
PAGE_IMAGE_WIDTH = 1100
# The width of a sheet in the large document stack (91 px), doubled for sharp screens.
THUMBNAIL_WIDTH = 182
JPEG_QUALITY = 80

# One word: x0, y0, x1, y1 in PDF points from the top left, the word, and its block and line numbers.
Word = tuple[float, float, float, float, str, int, int]


@dataclass(frozen=True)
class PageLayout:
    number: int  # 1-based, across all of the document's files
    width: float
    height: float
    text: str
    words: list[Word]

    @property
    def has_text(self) -> bool:
        return bool(self.text.strip())


@dataclass(frozen=True)
class PageImage:
    width: int
    height: int
    jpeg: bytes


def _clean(text: str) -> str:
    """Postgres text cannot hold a NUL character, which some PDFs put in their text layer."""
    return text.replace("\x00", "")


def _layout(page: pymupdf.Page, number: int) -> PageLayout:
    words: list[Word] = [
        (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), _clean(text), int(block), int(line))
        for x0, y0, x1, y1, text, block, line, _ in page.get_text("words")
    ]
    return PageLayout(number=number, width=round(page.rect.width, 1), height=round(page.rect.height, 1),
                      text=_clean(page.get_text()), words=words)


@contextmanager
def open_pdfs(paths: list[Path]) -> Iterator[list[pymupdf.Page]]:
    """Every page of the document's files, in order, while the files are open."""
    documents = [pymupdf.open(path) for path in paths]
    try:
        yield [page for document in documents for page in document.pages()]
    finally:
        for document in documents:
            document.close()


def read_layouts(pages: list[pymupdf.Page]) -> list[PageLayout]:
    return [_layout(page, number) for number, page in enumerate(pages, start=1)]


def render(page: pymupdf.Page, width: int) -> PageImage:
    """The page as a JPEG of the given width, keeping its proportions."""
    zoom = width / page.rect.width
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return PageImage(width=pixmap.width, height=pixmap.height, jpeg=pixmap.tobytes("jpg", jpg_quality=JPEG_QUALITY))
