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
