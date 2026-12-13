"""Sign in, the queue, Review and the rulebook, through the app (slice 2c, D-130). A scripted model prepares the
run inside a transaction the app shares, and everything is rolled back. No real model is called."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app, connection
from app.passwords import hash_password
from tests.test_review_items import prepared

REVIEWER, MAINTAINER, PASSWORD = "tsr", "tsm", "a test password 1"


@pytest.fixture
def db(loaded_db: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """The app's requests use the test's own connection, so they see its rows and nothing outlives the test."""
    for name, role in ((REVIEWER, "reviewer"), (MAINTAINER, "maintainer")):
        loaded_db.execute("INSERT INTO users (name, role, password_hash) VALUES (%s, %s, %s)",
                          (name, role, hash_password(PASSWORD)))
    if loaded_db.execute("SELECT count(*) FROM users WHERE role = 'practice'").fetchone() == (0,):
        loaded_db.execute("INSERT INTO users (name, role) VALUES ('Practice reviewer', 'practice')")
    app.dependency_overrides[connection] = lambda: loaded_db
    yield loaded_db
    app.dependency_overrides.clear()


def signed_in(username: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/sign-in", data={"username": username.upper(), "password": PASSWORD, "next": "/review"},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/review"
    return client


def answer(client: TestClient, n: int, key: str, note: str = "", **rows: str) -> str:
    response = client.post(f"/review/C22A016/items/{n}/answer", data={"answer": key, "note": note, **rows},
                           follow_redirects=False)
    assert response.status_code == 303
    return str(response.headers["location"])


def test_review_needs_a_sign_in_and_a_wrong_password_is_refused(db: psycopg.Connection) -> None:
    client = TestClient(app)
    assert client.get("/review", follow_redirects=False).headers["location"] == "/sign-in?next=%2Freview"
    page = client.get("/sign-in")
    assert "Sign in to review" in page.text and "Try reviewing as a practice reviewer" in page.text
    wrong = client.post("/sign-in", data={"username": REVIEWER, "password": "not it at all"}, follow_redirects=False)
    assert wrong.status_code == 401 and "don&#39;t match" in wrong.text
    practice_with_password = client.post("/sign-in", data={"username": "Practice reviewer", "password": ""},
                                         follow_redirects=False)
    assert practice_with_password.status_code == 401
    # Only a page of this app is followed after signing in.
    other = client.post("/sign-in", data={"username": REVIEWER, "password": PASSWORD, "next": "//example.org"},
                        follow_redirects=False)
    assert other.headers["location"] == "/review"


def test_the_queue_shows_c22a016_with_its_nine_items_and_signing_out_ends_it(db: psycopg.Connection) -> None:
    prepared(db)
    client = signed_in(REVIEWER)
    queue = client.get("/review")
    assert queue.status_code == 200
    assert "C22A016" in queue.text and "9 items" in queue.text and "Ready for review" in queue.text
    assert ">TSR<" in queue.text  # initials in the header, never a name
    client.post("/sign-out")
    assert client.get("/review", follow_redirects=False).status_code == 303


def test_the_items_tab_shows_each_question_beside_its_page_with_its_rule(db: psycopg.Connection) -> None:
    prepared(db)
    client = signed_in(REVIEWER)
    first = client.get("/review/C22A016?tab=items&item=1").text
    assert "Label these 3 samples as trip blanks?" in first
    assert "Covered by rule R4, sample type" in first and "/rulebook?rule=R4&amp;batch=C22A016&amp;item=1" in first
    assert 'src="/documents/DOC-0077/pages/3.jpg"' in first and 'class="ann box show"' in first
    jt01 = client.get("/review/C22A016?tab=items&item=4").text
    assert "Leave 220113-I1-JT01&#39;s sample type blank?" in jt01
    check = client.get("/review/C22A016?tab=items&item=5").text
    assert "Did the code read" in check and "Not a rule: a check on the code" in check


def test_the_recorded_run_facts_and_rows_tabs(db: psycopg.Connection) -> None:
    prepared(db)
    client = signed_in(REVIEWER)
    run = client.get("/review/C22A016?tab=run").text
    assert "Recorded run of" in run and "Read the results tables with code" in run and "read_page" in run
    assert "9 review items" in run and "Rules applied: R4, R6, R9, R14" in run
    facts = client.get("/review/C22A016?tab=facts").text
    assert "Coverage" in facts and "DOC-0077 p. 3" in facts
    rows = client.get("/review/C22A016?tab=rows").text
    assert rows.count("<tr>") == 333  # the header and 332 rows, each with its page


def test_a_review_from_first_answer_to_approval(db: psycopg.Connection) -> None:
    outcome = prepared(db)
    reviewer, maintainer = signed_in(REVIEWER), signed_in(MAINTAINER)
    assert "tab=items&item=2" in answer(reviewer, 1, "match")
    # Fix the value needs a changed value and a note; Can't tell needs a note.
    assert "error=" in answer(reviewer, 2, "fix", note="")
    assert "error=" in answer(reviewer, 3, "cant")
    assert "error" not in answer(reviewer, 2, "fix", "The page prints 10267 only.", row_1="HACH Method 10267")
    answer(reviewer, 3, "cant", "Which page shows reason code L?")
    for n in range(4, 10):
        answer(reviewer, n, "match")
    blocked = reviewer.get("/review/C22A016?tab=items&item=3").text
    assert "Blocks approval until the maintainer adds context" in blocked
    assert "Approve batch" in blocked and 'class="btn-dark" href="/review/C22A016?tab=items&amp;confirm=1"' not in blocked
    assert "error=" in answer(reviewer, 3, "match")  # waits for the maintainer's context
    assert "1 Can&#39;t tell answer is waiting for your context" in maintainer.get("/review").text
    maintainer.post("/review/C22A016/items/3/context", data={"note": "DOC-0077 p. 2 prints it.", "cited": "DOC-0077:2"})
    with_context = reviewer.get("/review/C22A016?tab=items&item=3").text
    assert "Context from TSM" in with_context and "DOC-0077 p. 2 prints it." in with_context
    assert "confirm=1" in answer(reviewer, 3, "match")
    pop_up = reviewer.get("/review/C22A016?tab=items&confirm=1").text
    assert "All 9 items answered" in pop_up and "Approved by" in pop_up
    assert reviewer.post("/review/C22A016/approve", follow_redirects=False).headers["location"].endswith("done=1")
    assert db.execute("SELECT status FROM runs WHERE id = %s", (outcome.run_id,)).fetchone() == ("approved",)
    assert "error=" in answer(reviewer, 1, "fix", "Too late", row_1="x")  # answers lock after approval
    fixed = db.execute("SELECT corrected_value FROM decisions d JOIN review_items i ON i.id = d.review_item_id "
                       "WHERE i.run_id = %s AND d.choice = 'correct'", (outcome.run_id,)).fetchone()
    assert fixed is not None and "→ HACH Method 10267" in fixed[0]


def test_the_maintainer_never_answers_or_approves(db: psycopg.Connection) -> None:
    prepared(db)
    maintainer = signed_in(MAINTAINER)
    assert "error=" in answer(maintainer, 1, "match")
    assert "error=" in maintainer.post("/review/C22A016/approve", follow_redirects=False).headers["location"]


def test_the_practice_reviewer_works_on_a_copy_and_finishes_without_approving(db: psycopg.Connection) -> None:
    outcome = prepared(db)
    practice = TestClient(app)
    assert practice.post("/sign-in/practice", follow_redirects=False).headers["location"] == "/review"
    assert "Practice copy" in practice.get("/review").text
    opened = practice.get("/review/C22A016?tab=items", follow_redirects=False)
    assert opened.status_code == 303  # the practice copy is made, and its cookie sent
    assert "Practice copy" in practice.get("/review/C22A016?tab=items").text
    for n in range(1, 10):
        last = answer(practice, n, "match")
    assert "confirm=1" in last
    finished = practice.get("/review/C22A016?tab=items&confirm=1").text
    assert "Practice finished" in finished and "Nothing was approved or exported" in finished
    assert "Back to the queue" in finished and "/approve" not in finished
    assert "Practice finished" in practice.get("/review").text
    assert "error=" in practice.post("/review/C22A016/approve", follow_redirects=False).headers["location"]
    real = db.execute("SELECT status, (SELECT count(*) FROM decisions d JOIN review_items i ON i.id = d.review_item_id "
                      "WHERE i.run_id = r.id) FROM runs r WHERE id = %s", (outcome.run_id,)).fetchone()
    assert real == ("draft", 0)  # the team's run is untouched


def test_the_rulebook_reads_docs_rulebook_md_and_links_back_to_the_item(db: psycopg.Connection) -> None:
    prepared(db)
    client = TestClient(app)
    page = client.get("/rulebook?rule=R4&batch=C22A016&item=1").text
    assert "Sample type, sampling condition, and counting homes" in page
    assert "Back to C22A016, item 1" in page and "Used in C22A016" in page
    assert "Item 1: Sample type" in page and "Item 4: Sample type not stated" in page
    assert "How the app builds the results dataset" in page  # the file's own intro
    assert "Approvals that rest on" in page and "Approved, last changed in v3, 9 Dec 2026" in page  # R-06
    assert "#page=1" in page and "#page=8" in page  # DOC-0005 p. 1 and DOC-0134 p. 8 open the public PDFs
    r9 = client.get("/rulebook?rule=R9").text
    assert "Applied when the batch was read. No review item." in r9 and 'aria-label="Open question"' not in r9
    r3 = client.get("/rulebook?rule=R3").text
    assert "Planned after the pilot:</strong> QC results linked to sample results" in r3
    only_open = client.get("/rulebook?filter=open").text
    assert all(f'href="/rulebook?rule={r}&amp;filter=open"' in only_open
               for r in ("R2", "R4", "R6", "R8", "R14", "R15", "R16"))
    assert 'href="/rulebook?rule=R1&amp;filter=open"' not in only_open
    open_tab = client.get("/rulebook?tab=open").text
    assert "R15 message wording" in open_tab and "Not tied to a rule yet" in open_tab
    answers = client.get("/rulebook?tab=answers").text
    assert 'id="cant-tell"' in answers and "It needs a note saying what you would need to decide." in answers
    plans = client.get("/rulebook?tab=changes").text
    assert plans.index("Planned, not in the pilot") < plans.index("Changes</h2>") and "v3.1" in plans


def test_each_answer_shows_its_one_line_meaning_and_one_link_to_how_answers_work(db: psycopg.Connection) -> None:
    """R-01: three equal choices, each with its definition; one link to the rulebook's How answers work."""
    prepared(db)
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=1").text
    assert page.count('class="choice"') == 3
    for definition in ("What is shown agrees with the page", "Something is wrong, and you give the right value",
                       "The page doesn&#39;t settle it, so approval waits"):
        assert definition in page
    assert page.count('href="/rulebook?tab=answers"') == 1 and "#cant-tell" not in page
    assert "If it matches: " in page


def test_the_items_are_listed_in_groups_and_a_flag_is_said_in_plain_words(db: psycopg.Connection) -> None:
    """R-02 and R-04: the list groups the items; the method item's flag names what the model wrote and the page."""
    prepared(db)
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=2").text
    assert page.index("Facts to confirm") < page.index("Missing information") < page.index("Spot checks")
    assert "Item 2 of 9" in page and "Record the method used for both Total Organic Carbon results?" in page
    assert "Not printed on the page" in page and "The model wrote “Total Organic Carbon”" in page
    assert "it prints “TOC”" in page and "not on DOC-0041:p2" not in page
    assert page.count('class="mk mk-flag"') == 1  # the flag marker on item 2 in the list


def test_the_first_visit_replays_the_run_and_later_visits_open_on_the_items(db: psycopg.Connection) -> None:
    """R-05: the run is replayed once per browser, ends on its summary, and never jumps away by itself."""
    prepared(db)
    client = signed_in(REVIEWER)
    first = client.get("/review/C22A016").text
    assert 'class="run tnum replaying"' in first and "Start reviewing 9 items" in first
    assert "window.location.replace" not in first and "Ran once" in first and "Model requests" in first
    later = client.get("/review/C22A016").text
    assert 'aria-current="step"' in later and "replaying" not in later
    run_tab = client.get("/review/C22A016?tab=run").text
    assert "replaying" not in run_tab and "tab=run&amp;replay=1" in run_tab


def test_the_apps_connection_commits_each_statement_as_it_runs() -> None:
    """FastAPI closes the connection only after the response is sent, so a commit left to the close would come
    after the redirect, and the next page could miss the answer just saved."""
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL is not set")
    opened = connection()
    conn = next(opened)
    try:
        assert conn.autocommit
    finally:
        opened.close()


def test_two_practice_testers_each_get_their_own_copy(db: psycopg.Connection) -> None:
    prepared(db)
    first, second = TestClient(app), TestClient(app)
    for client in (first, second):
        client.post("/sign-in/practice")
        client.get("/review/C22A016?tab=items")
    for n in range(1, 10):
        answer(first, n, "match")
    assert "Practice finished" in first.get("/review").text
    assert "Practice finished" not in second.get("/review").text and "0 answered" in second.get("/review").text


def test_the_maintainer_sees_what_matching_would_do_and_a_flagged_fact_points_to_its_item(
        db: psycopg.Connection) -> None:
    """With no answer choices, "If it matches" still shows; a flag on the Facts tab says where to decide it."""
    prepared(db)
    maintainer = signed_in(MAINTAINER)
    item = maintainer.get("/review/C22A016?tab=items&item=1").text
    assert 'class="choice' not in item and "If it matches: " in item
    facts = maintainer.get("/review/C22A016?tab=facts").text
    assert "Decide it on item 2 of Review items." in facts and 'href="/review/C22A016?tab=items&amp;item=2"' in facts


def test_each_box_on_the_page_carries_the_number_of_the_table_row_it_shows(db: psycopg.Connection) -> None:
    """APC's note on R-03: the page and the table use the same numbers, and a row moves the page only on click."""
    from app.review_view import Box, box_rows

    rows = [("Method as printed", "TOC by 415.3"), ("Method used", "HACH 10267"), ("Applies to", "IT01 and IT02")]
    assert box_rows(rows, [Box(0, 0, 1, 1, "HACH"), Box(0, 2, 1, 1, "HACH"), Box(0, 4, 1, 1, "xyz")], False) == [
        2, 2, None]
    assert box_rows(rows[:1], [Box(0, 0, 1, 1, "HT02")], True) == [1]  # a spot check's box is its printed value
    prepared(db)
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=2").text
    assert 'class="q-row" data-row="2" role="button"' in page and 'data-row="2" style=' in page
    assert "mouseenter" not in page
