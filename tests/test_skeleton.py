"""The skeleton's parts are connected: the page loads and the endpoint answers."""

import pytest
from fastapi.testclient import TestClient

from app.main import PrepareResponse, app, connection

client = TestClient(app)


def test_page_loads(loaded_db: object) -> None:
    app.dependency_overrides[connection] = lambda: loaded_db
    try:
        response = client.get("/")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert "Flushing Zone I1 at a glance" in response.text


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_off_by_default(path: str) -> None:
    assert client.get(path).status_code == 404


def test_prepare_batch_answers_with_the_declared_fields() -> None:
    response = client.post("/batches/prepare", json={"batch_id": "C22A016"})
    assert response.status_code == 200
    assert set(response.json()) == set(PrepareResponse.model_fields)
