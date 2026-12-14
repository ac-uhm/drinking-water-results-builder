"""Report search exercises the real vector query with locally supplied vectors."""

from collections.abc import Sequence
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import report_search
from app.main import app, connection
from app.peek import report_boxes
from app.report_embeddings import DIMENSIONS, Embeddings, vector_text
from app.report_passages import Passage, lab_narrative, split_passages, stored_passages
from db.queries import document_page
from scripts.load_report_passages import (
    build,
    existing,
    export_vectors,
    import_vectors,
    write,
)

DEMO = {("DOC-0041", 2, 1), ("DOC-0077", 1, 2), ("DOC-0111", 2, 1)}


def vector(score: float) -> str:
    return vector_text([score, 1.0 - score, *([0.0] * (DIMENSIONS - 2))])


def demo_passages(conn: psycopg.Connection) -> list[Passage]:
    return [p for p in stored_passages(conn) if (p.doc_code, p.page_number, p.number) in DEMO]


def test_passages_keep_paragraphs_and_handle_long_paragraphs() -> None:
    paragraphs = [" ".join([f"paragraph{n}"] * 105) for n in range(3)]
    assert split_passages("\n\n".join(paragraphs)) == ["\n\n".join(paragraphs[:2]), paragraphs[2]]
    long_text = " ".join(["word"] * 615)
    assert " ".join(" ".join(p.split()) for p in split_passages(long_text)) == long_text
    assert all(100 <= len(p.split()) <= 300 for p in split_passages(long_text))
    assert lab_narrative("PHILIS-2 LABORATORY NARRATIVE (REVISION)\n\nTOC and HACH")
    assert not lab_narrative("Table of Contents\nCase Narrative\npage 12")
    assert not lab_narrative("ORGANIC ANALYSIS\nTable data\nNARRATIVE")


def test_matching_words_include_aliases_and_line_wrapped_sample_ids() -> None:
    search = report_search.Match("Total Organic Carbon and 220113-I1-\nIT05", "DOC-0041", "Lab report",
                                 "https://example.com/lab.pdf", "C22A016", "lab_report", 2, 1, False, False)
    pattern = report_search._term_regex("TOC 220113-I1-IT05", ("Total Organic Carbon",))
    result = report_search.excerpt(search, pattern)
    assert result.matching_words
    assert [text for text, marked in result.parts if marked] == ["Total Organic Carbon", "220113-I1-IT05"]
    assert not report_search.excerpt(search, report_search._term_regex("method blank", ())).matching_words
    holding = report_search._term_regex("holding times", ())
    assert holding.matches("The holding time was verified.")
    assert not holding.matches("Were sampling dates/times documented?")


def test_demo_passages_can_be_placed_on_the_original_pages(loaded_db: psycopg.Connection) -> None:
    passages = demo_passages(loaded_db)
    assert {(p.doc_code, p.page_number, p.number) for p in passages} == DEMO
    for passage in passages:
        page = document_page(loaded_db, passage.doc_code, passage.page_number)
        assert page and report_boxes(page, passage.text)
        assert report_boxes(page, "This sentence is absent from all three reports.") == []
    assert not any(p.doc_code == "DOC-0041" and p.page_number == 4 for p in stored_passages(loaded_db))


def test_checklist_passages_keep_each_question_answer_and_comment_on_its_own_row(
    loaded_db: psycopg.Connection,
) -> None:
    passages = [p for p in stored_passages(loaded_db) if (p.doc_code, p.page_number) == ("DOC-0077", 3)]
    holding = [p for p in passages if "Were holding times met?" in p.text]
    assert [p.text.split("\t") for p in holding] == [
        ["E524.2", "10", "Were holding times met?", "Yes", ""],
        ["E415.3", "10", "Were holding times met?", "Yes", ""],
    ]
    page = document_page(loaded_db, "DOC-0077", 3)
    assert page and all(len(report_boxes(page, p.text)) == 1 for p in holding)
    assert any("E524.2\t5\tWere sampling dates/times" in p.text and "See pg. 46" in p.text for p in passages)


def test_ticked_checklist_columns_and_qualifier_definitions_stay_with_their_own_item(
    loaded_db: psycopg.Connection,
) -> None:
    corpus = list(stored_passages(loaded_db))
    checklist = [p.text.split("\t") for p in corpus if (p.doc_code, p.page_number) == ("DOC-0068", 2)]
    assert ["A5310B", "4", "Were all samples properly preserved?", "No"] in [cells[:4] for cells in checklist]
    merged = [p.text.split("\t") for p in corpus if (p.doc_code, p.page_number) == ("DOC-0073", 2)]
    assert ["E524.2", "10", "Were holding times met?", "Yes"] in [cells[:4] for cells in merged]
    qualifiers = [p.text.split("\t") for p in corpus if (p.doc_code, p.page_number) == ("DOC-0089", 25)]
    assert len(qualifiers) == 6 and qualifiers[0][0] == "U" and qualifiers[-1][0] == "R"


def test_search_filters_by_batch_from_url_and_links_a_boxed_passage(
    loaded_db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch,
) -> None:
    passages = demo_passages(loaded_db)
    write(loaded_db, passages, {p.digest: vector(0.95 - i * 0.1) for i, p in enumerate(passages)})
    calls = []

    def embed(query: str) -> str:
        calls.append(query)
        return vector(0.95)

    monkeypatch.setattr(report_search, "query_vector", embed)
    monkeypatch.setitem(app.dependency_overrides, connection, lambda: loaded_db)
    with TestClient(app) as client:
        assert 'href="/search">Search reports</a>' in client.get("/").text
        assert 'href="/search?batch=C22A016"' in client.get("/batches/C22A016").text
        empty = client.get("/search?batch=C22A016")
        assert 'value="C22A016" checked' in empty.text and "holding times" in empty.text and not calls
        found = client.get("/search", params={"q": "method blank not analyzed TOC", "batch": "C22A016"})
        assert found.status_code == 200
        assert all(f'data-peek="/peek/{doc}/{page}?' in found.text for doc, page, _ in DEMO)
        assert "Matching words" in found.text and "<mark>" in found.text
        assert calls == ["method blank not analyzed TOC Total Organic Carbon"]
        filtered = client.get("/search", params={"q": "quality assurance", "batch": "C22A016",
                                                  "doc_type": "review_report"})
        assert 'data-peek="/peek/DOC-0111/2?' in filtered.text and 'data-peek="/peek/DOC-0041/' not in filtered.text
        assert "Question" in filtered.text and "Response" in filtered.text
        scoped_out = client.get("/search?batch=unknown&q=TOC")
        assert "No passages found" in scoped_out.text
        peek = client.get("/peek/DOC-0077/1?batch=C22A016&passage=2")
        assert "ann box show" in peek.text and "Open the page" in peek.text
        original = client.get("/peek/DOC-0093/44?batch=DA40915&passage=2")
        assert 'class="report-pdf"' in original.text and "Unboxed PDF preview" in original.text
        assert '#page=44"' in original.text and "Open the PDF" in original.text and "ann box show" not in original.text


def test_loader_reuses_hashes_and_accepts_the_same_saved_vectors(
    loaded_db: psycopg.Connection, tmp_path: Path,
) -> None:
    passages = demo_passages(loaded_db)
    count = 0

    def embed(texts: Sequence[str]) -> Embeddings:
        nonlocal count
        count += len(texts)
        return Embeddings([vector(1.0)] * len(texts), len(texts) * 20)

    loaded_db.execute("DELETE FROM passages WHERE page_id = ANY(%s)", ([p.page_id for p in passages],))
    assert build(loaded_db, passages, existing(loaded_db), embed) == 60
    assert count == 3 and build(loaded_db, passages, existing(loaded_db), embed) == 0 and count == 3
    path = tmp_path / "vectors.json"
    export_vectors(path, loaded_db, passages)
    before = existing(loaded_db).vectors
    with pytest.raises(ValueError, match="Source and destination differ"):
        import_vectors(path, loaded_db, passages[:-1], existing(loaded_db))
    import_vectors(path, loaded_db, passages, existing(loaded_db))
    assert existing(loaded_db).vectors == before
