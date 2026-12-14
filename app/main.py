"""FastAPI routes and the page. No business rules here."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

import logfire
import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app import dataset_page, export, peek, review_page, sessions
from app.document_view import document_context, rows_on_page, start_heading
from app.passwords import verify_password
from app.review_items import copy_for_practice
from db import queries
from db.queries import RunInfo, User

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
    """One database connection per request, as the role in DATABASE_URL (results_app on Cloud Run).

    It commits each statement as it runs (writes of several rows use their own transaction). FastAPI closes a
    dependency only after the response is sent, so a commit left to the close would land after the redirect, and
    the next page could miss the answer just saved."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise HTTPException(status_code=503, detail="The database is not configured.")
    with psycopg.connect(url, autocommit=True) as conn:
        yield conn


Connection = Annotated[psycopg.Connection, Depends(connection)]


# ---------- Signing in (D-119, D-127, D-130) ----------

def session_secret() -> str:
    """SESSION_SECRET signs the sign-in cookie. Without it nobody can sign in, and the pages say so."""
    return os.getenv("SESSION_SECRET", "")


def signed_in(request: Request, conn: Connection) -> tuple[User | None, sessions.Session | None]:
    session = sessions.read(request.cookies.get(sessions.COOKIE), session_secret())
    user = queries.user_by_id(conn, session.user_id) if session else None
    return (user, session) if user else (None, None)


SignedIn = Annotated[tuple[User | None, sessions.Session | None], Depends(signed_in)]


def safe_next(target: str | None) -> str:
    """Where to go after signing in: a page of this app only, never another site."""
    return target if target and target.startswith("/") and not target.startswith("//") else "/review"


def with_session(response: Response, request: Request, session: sessions.Session) -> Response:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(sessions.COOKIE, sessions.sign(session, session_secret()), max_age=sessions.EIGHT_HOURS,
                        httponly=True, secure=secure, samesite="lax")
    return response


def to_sign_in(request: Request) -> RedirectResponse:
    return RedirectResponse("/sign-in?" + urlencode({"next": request.url.path}), status_code=303)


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
                  page: int | None = None, sample: str = "", analyte: str = "") -> Response:
    """One document read for a batch, at one page, with the rows read from that page (canvas board V1Document).
    A link that names a row's sample and analyte opens the page with that row found."""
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
    context = document_context(batch_code, documents, document, stored, rows_on_page(batch_code, stored),
                               sample, analyte)
    return templates.TemplateResponse(request, "document.html", {"step": "explore", **context})


@app.get("/documents/{doc_code}/pages/{page_number}.jpg")
def page_picture(conn: Connection, doc_code: str, page_number: int) -> Response:
    """The picture of one page, for the pages the app shows (D-087)."""
    data = queries.page_image(conn, doc_code, page_number, "page")
    if data is None:
        raise HTTPException(status_code=404, detail="That page has no picture.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/peek/{doc_code}/{page_number}", response_class=HTMLResponse)
def peek_page(request: Request, conn: Connection, doc_code: str, page_number: int) -> Response:
    """The peek pop-up's content (D-156): the page with the value's line boxed, fetched by static/peek.js."""
    params = request.query_params
    batch_code, find, label = peek.ask_from({name: params.getlist(name) for name in params})
    context = peek.peek_context(conn, doc_code, page_number, batch_code, find, label)
    if context is None:
        raise HTTPException(status_code=404, detail="That document is not in the catalog.")
    return templates.TemplateResponse(request, "_peek_body.html", context)


@app.get("/sign-in", response_class=HTMLResponse)
def sign_in_page(request: Request, next: str | None = None, error: str = "") -> Response:
    """The canvas board V1SignIn: initials and password, or the practice reviewer with none."""
    return templates.TemplateResponse(request, "sign_in.html", {
        "next": safe_next(next), "error": error, "configured": bool(session_secret())})


@app.post("/sign-in")
def sign_in(request: Request, conn: Connection, username: Annotated[str, Form()] = "",
            password: Annotated[str, Form()] = "", next: Annotated[str, Form()] = "/review") -> Response:
    if not session_secret():
        raise HTTPException(status_code=503, detail="Sign-in is not set up on this server.")
    found = queries.user_for_sign_in(conn, username)
    if found is None or found[0].role == "practice" or not verify_password(password, found[1]):
        return templates.TemplateResponse(request, "sign_in.html", {
            "next": safe_next(next), "error": "That username and password don't match.", "configured": True,
            "username": username}, status_code=401)
    return with_session(RedirectResponse(safe_next(next), status_code=303), request, sessions.Session(found[0].user_id))


@app.post("/sign-in/practice")
def sign_in_practice(request: Request, conn: Connection) -> Response:
    """The practice reviewer: no password, and a practice copy that the team's data never sees (D-075, D-120)."""
    user = queries.practice_user(conn)
    if not session_secret() or user is None:
        raise HTTPException(status_code=503, detail="The practice reviewer is not set up on this server.")
    return with_session(RedirectResponse("/review", status_code=303), request, sessions.Session(user.user_id))


@app.post("/sign-out")
def sign_out() -> Response:
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(sessions.COOKIE)
    return response


# ---------- Review (D-118, D-130) ----------

@app.get("/review", response_class=HTMLResponse)
def review_queue(request: Request, conn: Connection, who: SignedIn, tab: str = "waiting") -> Response:
    """The canvas board V1ReviewQueue."""
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    return templates.TemplateResponse(request, "queue.html", {
        "step": "review", "user": user, **review_page.queue_context(conn, user, tab, session.practice_run_id)})


def batch_run(request: Request, conn: psycopg.Connection, user: User, session: sessions.Session,
              batch_code: str) -> tuple[RunInfo, Response | None]:
    """The run this person reviews for a batch: the real run, or for the practice reviewer their own practice copy,
    made the first time they open the batch. The second value is set when a new cookie must be sent."""
    real = queries.review_run(conn, batch_code)
    if real is None:
        raise HTTPException(status_code=404, detail="That batch has no run to review.")
    if user.role != "practice":
        return real, None
    if session.practice_run_id:
        mine = queries.run_info(conn, session.practice_run_id)
        if mine and mine.practice_of_run_id == real.run_id:
            return mine, None
    copy = queries.run_info(conn, copy_for_practice(conn, real.run_id))
    assert copy is not None
    redirect = with_session(RedirectResponse(str(request.url), status_code=303), request,
                            sessions.Session(user.user_id, copy.run_id))
    return copy, redirect


REPLAYED = "replayed"  # a cookie listing the batches whose recorded run this browser has already replayed (R-05)


@app.get("/review/{batch_code}", response_class=HTMLResponse)
def review_batch(request: Request, conn: Connection, who: SignedIn, batch_code: str, tab: str = "",
                 item: int = 1, answer: str = "", page: int = 0, confirm: bool = False, done: bool = False,
                 error: str = "", replay: bool = False) -> Response:
    """One batch's Review. The first visit opens on the recorded run, replayed; later visits open on the items."""
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    run, redirect = batch_run(request, conn, user, session, batch_code)
    if redirect:
        return redirect
    seen = request.cookies.get(REPLAYED, "").split("|")
    first_visit = not tab and batch_code not in seen
    ask = review_page.Request(tab or ("run" if first_visit else "items"), item, answer, page, confirm, done, error,
                              replay=replay or first_visit)
    response = templates.TemplateResponse(request, "review.html", {
        "step": "review", **review_page.review_context(conn, run, user, ask)})
    if first_visit:
        response.set_cookie(REPLAYED, "|".join([*filter(None, seen), batch_code]), max_age=365 * 24 * 3600, httponly=True,
                            samesite="lax")
    return response


def review_url(batch_code: str, **params: object) -> str:
    query = urlencode({key: "1" if value is True else value for key, value in params.items()
                       if value not in (None, "", False)})
    return f"/review/{batch_code}" + (f"?{query}" if query else "")


@app.post("/review/{batch_code}/items/{n}/answer")
async def answer_item(request: Request, conn: Connection, who: SignedIn, batch_code: str, n: int) -> Response:
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    run, _ = batch_run(request, conn, user, session, batch_code)
    form = await request.form()
    rows = [str(form.get(f"row_{i}", "")) for i in range(20)]
    problem, after = review_page.submit_answer(conn, run, user, n, str(form.get("answer", "")),
                                               str(form.get("note", "")), rows)
    if problem:
        return RedirectResponse(review_url(batch_code, tab="items", item=n, answer=form.get("answer", ""),
                                           error=problem), status_code=303)
    # Once every item has an answer, the approve pop-up opens (the practice reviewer's says Practice finished).
    every = all(i.state.latest is not None for i in queries.run_items(conn, run.run_id))
    return RedirectResponse(review_url(batch_code, tab="items", item=after, confirm=every), status_code=303)


@app.post("/review/{batch_code}/items/{n}/context")
async def add_context(request: Request, conn: Connection, who: SignedIn, batch_code: str, n: int) -> Response:
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    run, _ = batch_run(request, conn, user, session, batch_code)
    form = await request.form()
    problem = review_page.submit_context(conn, run, user, n, str(form.get("note", "")),
                                         [str(v) for v in form.getlist("cited")], str(form.get("pages", "")))
    return RedirectResponse(review_url(batch_code, tab="items", item=n, error=problem or ""), status_code=303)


@app.post("/review/{batch_code}/approve")
def approve(request: Request, conn: Connection, who: SignedIn, batch_code: str) -> Response:
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    run, _ = batch_run(request, conn, user, session, batch_code)
    problem = review_page.submit_approval(conn, run, user)
    if problem:
        return RedirectResponse(review_url(batch_code, tab="items", error=problem), status_code=303)
    return RedirectResponse(review_url(batch_code, tab="items", done=True), status_code=303)


@app.get("/rulebook", response_class=HTMLResponse)
def rulebook(request: Request, conn: Connection, who: SignedIn, rule: str = "", batch: str = "",
             item: int = 0, tab: str = "rules", filter: str = "all") -> Response:
    """The canvas board V1Rulebook, read from docs/rulebook.md."""
    user, _ = who
    return templates.TemplateResponse(request, "rulebook.html", {
        "step": "review", "user": user, **review_page.rulebook_context(conn, rule, batch, item, tab, filter)})


# ---------- Dataset and Export (slice 3, D-136 to D-149) ----------

def dataset_query(request: Request) -> dataset_page.Ask:
    params = request.query_params
    return dataset_page.ask_from({name: params.getlist(name) for name in params})


@app.get("/dataset", response_class=HTMLResponse)
def dataset_view(request: Request, conn: Connection, who: SignedIn) -> Response:
    """The canvas boards V1Dataset, V1DatasetEmpty, V1DatasetFilters and V1Export. Anyone can read it."""
    user, _ = who
    return templates.TemplateResponse(request, "dataset.html", {
        "step": "dataset", "user": user, **dataset_page.page_context(conn, dataset_query(request))})


@app.get("/dataset/practice", response_class=HTMLResponse)
def practice_dataset(request: Request, conn: Connection, who: SignedIn) -> Response:
    """D-128: what the Dataset would look like with the practice reviewer's own answers. Only their own copy is read,
    from their sign-in cookie; someone else gets the Dataset, and a practice reviewer with no copy yet gets Review."""
    user, session = who
    if user is None or session is None:
        return to_sign_in(request)
    if user.role != "practice":
        return RedirectResponse("/dataset", status_code=303)
    mine = queries.run_info(conn, session.practice_run_id) if session.practice_run_id else None
    if mine is None or mine.practice_of_run_id is None:
        return RedirectResponse("/review", status_code=303)
    return templates.TemplateResponse(request, "dataset.html", {
        "step": "dataset", "user": user,
        **dataset_page.practice_context(conn, mine.run_id, dataset_query(request))})


@app.get("/dataset/export")
def dataset_export(conn: Connection) -> Response:
    """Everything reviewed, as a zip of results.csv, level_comparisons.csv, data_dictionary.csv and manifest.csv.
    Anyone can export without signing in (docs/proposal.md); drafts are never in it (acceptance test 3)."""
    exported_at = datetime.now(UTC)
    body = export.build_export(conn, review_page.current_rulebook().version, exported_at)
    name = f"zone-i1-results-{exported_at.astimezone(export.HAWAII):%Y-%m-%d}.zip"
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/batches/prepare")
def prepare_batch(request: PrepareRequest) -> PrepareResponse:
    """Prepare or re-run a batch. Returns a fixed placeholder for now."""
    return PrepareResponse(batch_id=request.batch_id, status="placeholder")
