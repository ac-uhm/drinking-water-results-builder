"""Explore reads the catalog and prepared data without writing it."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import explore
from app.main import app, connection


def test_catalog_and_batch(loaded_db: psycopg.Connection) -> None:
    app.dependency_overrides[connection] = lambda: loaded_db
    try:
        client = TestClient(app)
        home = client.get("/")
        assert home.status_code == 200
        assert '/batches/C22A016' in home.text
        assert 'Other documents' in home.text
        page = client.get('/batches/C22A016')
        assert page.status_code == 200
        assert 'DOC-0041' in page.text
        assert '/batches/C22A016/documents/DOC-0041' in page.text
        assert '/review/C22A016' in page.text
        assert client.get('/batches/missing').status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_an_approved_batch_leads_to_its_rows_and_a_waiting_one_to_review(loaded_db: psycopg.Connection) -> None:
    """APC's note: an approved batch has nothing left to review, so its page leads to its rows in the Dataset (step 3),
    filtered to the batch, with its review decisions one quiet link away. A batch waiting for review leads to Review."""
    from tests.test_dataset import approved_run, without_an_approved_c22a016
    from tests.test_review_items import prepared

    app.dependency_overrides[connection] = lambda: loaded_db
    try:
        client = TestClient(app)
        without_an_approved_c22a016(loaded_db)
        prepared(loaded_db)
        waiting = client.get("/batches/C22A016").text
        assert '<a class="xp-action" href="/review/C22A016"><span>2</span> Review C22A016' in waiting
        assert "/dataset?batch=" not in waiting
        approved_run(loaded_db)
        approved = client.get("/batches/C22A016").text
        assert ('<a class="xp-action" href="/dataset?batch=C22A016"><span>3</span> See C22A016\'s rows in the '
                'Dataset') in approved
        assert '<a class="xp-decisions" href="/review/C22A016?tab=items">See the 9 review decisions</a>' in approved
        assert "<span>2</span> Review C22A016" not in approved
        assert 'class="xp-status" href="/review/C22A016"' in approved  # the Approved badge still opens Review
    finally:
        app.dependency_overrides.clear()


def test_empty_catalog(loaded_db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(explore, "batches", lambda conn: [])
    monkeypatch.setattr(explore, "documents", lambda conn: [])
    app.dependency_overrides[connection] = lambda: loaded_db
    try:
        response = TestClient(app).get("/")
        assert response.status_code == 200
        assert "No batches are in the catalog yet" in response.text
    finally:
        app.dependency_overrides.clear()
