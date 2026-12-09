"""The public app starts its own trace for each request instead of joining one sent in with it."""

import warnings

from fastapi.testclient import TestClient

from app.main import app

# The kind of header Cloud Run adds to each request it forwards.
INCOMING_TRACE = {"traceparent": "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"}


def test_a_request_with_an_incoming_trace_header_starts_its_own_trace() -> None:
    with warnings.catch_warnings():
        # Logfire warns with this message when it joins an incoming trace.
        warnings.filterwarnings("error", message="Found propagated context")
        response = TestClient(app).get("/", headers=INCOMING_TRACE)
    assert response.status_code == 200
