"""FastAPI routes and the page. No business rules here."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import logfire
import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.document_view import document_context, rows_on_page, start_heading
from db import queries

load_dotenv()  # local runs read .env; Cloud Run sets the variables itself

# Traces go to Logfire only when LOGFIRE_TOKEN is set; without it the app runs and sends nothing.
# The app is public, so each request starts its own trace: trace headers sent in with a request,
# such as the one Cloud Run adds, are ignored.
logfire.configure(
    service_name="results-builder",
    send_to_logfire="if-token-present",
    distributed_tracing=False,
)
logfire.instrument_pydantic_ai()  # every agent run: model requests, tool calls, tokens, cache use
logfire.instrument_psycopg()  # every database query

# The API docs (/docs, /redoc, /openapi.json) are off unless SHOW_API_DOCS=true. Set it only in a
# local .env: the live app is public and must not publish its API.
SHOW_API_DOCS = os.getenv("SHOW_API_DOCS", "").lower() == "true"

app = FastAPI(
    title="Red Hill Drinking Water Results Builder",
    openapi_url="/openapi.json" if SHOW_API_DOCS else None,
)
logfire.instrument_fastapi(app)  # every request to the app

HERE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")


def connection() -> Iterator[psycopg.Connection]:
    """One database connection per request, as the role in DATABASE_URL (results_app on Cloud Run)."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise HTTPException(status_code=503, detail="The database is not configured.")
    with psycopg.connect(url) as conn:
        yield conn


Connection = Annotated[psycopg.Connection, Depends(connection)]


class PrepareRequest(BaseModel):
    """Prepare or re-run one batch."""

    batch_id: str


class PrepareResponse(BaseModel):
    """The state of the batch's run. A fixed placeholder for now."""

    batch_id: str
    status: str


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Drinking Water Results Builder</title>
<style>
body { margin: 0; font-family: system-ui, sans-serif; color: #1f1f1f; }
header { padding: 12px 24px; border-bottom: 1px solid #d4d4d4; }
header nav { display: flex; gap: 16px; margin-top: 6px; }
main { max-width: 1200px; margin: 0 auto; padding: 16px 24px 48px; }
h2 { margin: 28px 0 8px; font-size: 20px; }
.areas { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
.area { min-height: 96px; padding: 12px; border: 1px dashed #9a9a9a; border-radius: 8px; }
.area h3 { margin: 0 0 8px; font-size: 15px; }
button { min-height: 40px; padding: 0 14px; font: inherit; }
#prepare-result { font-family: ui-monospace, monospace; }
</style>
</head>
<body>
<header>
<strong>Drinking Water Results Builder</strong>
<nav aria-label="Main"><a href="#dataset">Dataset</a><a href="#review">Review</a>
<a href="#explore">Explore</a></nav>
</header>
<main>
<section id="dataset" aria-labelledby="dataset-h">
<h2 id="dataset-h">Dataset</h2>
<div class="areas">
<div class="area"><h3>1. Search analytes</h3>
<label for="analyte">Analyte</label> <input id="analyte" disabled></div>
<div class="area"><h3>2. Filters, columns, export</h3><button type="button" disabled>Export</button></div>
<div class="area"><h3>3. Approved results</h3></div>
<div class="area"><h3>4. One value with its sources</h3></div>
</div>
</section>
<section id="review" aria-labelledby="review-h">
<h2 id="review-h">Review</h2>
<div class="areas">
<div class="area"><h3>5. Batch C22A016</h3>
<button type="button" id="rerun">Re-run</button></div>
<div class="area"><h3>6. How the agent read this batch</h3></div>
<div class="area"><h3>7. Review items</h3><output id="prepare-result" for="rerun"></output></div>
<div class="area"><h3>8. Approve</h3><button type="button" disabled>Approve batch</button></div>
</div>
</section>
<section id="explore" aria-labelledby="explore-h">
<h2 id="explore-h">Explore</h2>
<div class="areas">
<div class="area"><h3>9. Search the reports</h3>
<label for="passage">Search</label> <input id="passage" disabled></div>
<div class="area"><h3>10. Batch timelines and documents</h3>
<a href="/batches/C22A016/documents/DOC-0041">Documents read for C22A016</a></div>
<div class="area"><h3>11. Where the batch sampled</h3></div>
</div>
</section>
</main>
<script>
document.getElementById("rerun").addEventListener("click", async () => {
  const result = document.getElementById("prepare-result");
  try {
    const response = await fetch("/batches/prepare", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({batch_id: "C22A016"}),
    });
    const data = await response.json();
    result.textContent = `${data.batch_id}: ${data.status}`;
  } catch {
    result.textContent = "The request failed.";
  }
});
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    """The page, with the proposal's numbered areas."""
    return PAGE


@app.get("/batches/{batch_code}/documents/{doc_code}", response_class=HTMLResponse)
def document_page(request: Request, conn: Connection, batch_code: str, doc_code: str,
                  page: int | None = None) -> Response:
    """One document read for a batch, at one page, with the rows read from that page (canvas board V1Document)."""
    documents = queries.batch_documents(conn, batch_code)
    document = next((d for d in documents if d.doc_code == doc_code), None)
    if document is None:
        raise HTTPException(status_code=404, detail="That document is not read for this batch.")
    if page is None:
        heading = start_heading(batch_code, document)
        page = (queries.first_page_containing(conn, doc_code, heading) if heading else None) or 1
    stored = queries.document_page(conn, doc_code, page)
    if stored is None:
        raise HTTPException(status_code=404, detail="That page is not in the document.")
    context = document_context(batch_code, documents, document, stored, rows_on_page(batch_code, stored))
    return templates.TemplateResponse(request, "document.html", {"step": "explore", **context})


@app.get("/documents/{doc_code}/pages/{page_number}.jpg")
def page_picture(conn: Connection, doc_code: str, page_number: int) -> Response:
    """The picture of one page, for the pages the app shows (D-087)."""
    data = queries.page_image(conn, doc_code, page_number, "page")
    if data is None:
        raise HTTPException(status_code=404, detail="That page has no picture.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/batches/prepare")
def prepare_batch(request: PrepareRequest) -> PrepareResponse:
    """Prepare or re-run a batch. Returns a fixed placeholder for now."""
    return PrepareResponse(batch_id=request.batch_id, status="placeholder")
