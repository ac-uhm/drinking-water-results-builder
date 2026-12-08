"""The skeleton's parts are connected: the page loads and the endpoint answers."""

from fastapi.testclient import TestClient

from app.main import PrepareResponse, app

client = TestClient(app)


def test_page_loads() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Drinking Water Results Builder" in response.text


def test_prepare_batch_answers_with_the_declared_fields() -> None:
    response = client.post("/batches/prepare", json={"batch_id": "C22A016"})
    assert response.status_code == 200
    assert set(response.json()) == set(PrepareResponse.model_fields)
