"""Page text, word positions and images from small PDFs made in each test."""

from pathlib import Path

import pymupdf

from loader.pdf import PAGE_IMAGE_WIDTH, open_pdfs, read_layouts, render


def make_pdf(path: Path, pages: list[str]) -> Path:
    """A letter-size PDF with one line of text per page; an empty string makes a page with no text layer."""
    document = pymupdf.open()
    for text in pages:
        page = document.new_page(width=612, height=792)
        if text:
            page.insert_text((72, 100), text)
    document.save(path)
    document.close()
    return path


def test_each_page_keeps_its_size_text_and_word_positions(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "report.pdf", ["Benzene 0.50 U"])
    with open_pdfs([pdf]) as pages:
        [layout] = read_layouts(pages)
    assert (layout.number, layout.width, layout.height) == (1, 612.0, 792.0)
    assert layout.has_text and "Benzene 0.50 U" in layout.text
    assert [word[4] for word in layout.words] == ["Benzene", "0.50", "U"]
    x0, y0, x1, y1 = layout.words[0][:4]
    assert 71 < x0 < x1 and y0 < 100 <= y1 + 3  # the word sits where it was written, 72 pt from the left


def test_a_page_with_no_text_layer_is_marked(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "scan.pdf", ["Cover", ""])
    with open_pdfs([pdf]) as pages:
        layouts = read_layouts(pages)
    assert [layout.has_text for layout in layouts] == [True, False]
    assert layouts[1].words == []


def test_a_document_in_two_files_is_numbered_as_one(tmp_path: Path) -> None:
    first = make_pdf(tmp_path / "p1.pdf", ["One", "Two"])
    second = make_pdf(tmp_path / "p2.pdf", ["Three"])
    with open_pdfs([first, second]) as pages:
        layouts = read_layouts(pages)
    assert [(layout.number, layout.text.strip()) for layout in layouts] == [(1, "One"), (2, "Two"), (3, "Three")]


def test_a_page_image_is_a_jpeg_at_the_view_width_in_proportion(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "report.pdf", ["Benzene"])
    with open_pdfs([pdf]) as pages:
        image = render(pages[0], PAGE_IMAGE_WIDTH)
    assert image.width == PAGE_IMAGE_WIDTH
    assert image.height == round(PAGE_IMAGE_WIDTH * 792 / 612)
    assert image.jpeg[:2] == b"\xff\xd8"
