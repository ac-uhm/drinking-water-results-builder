"""Sign in, the queue, Review and the rulebook, through the app (slice 2c, D-130). A scripted model prepares the
run inside a transaction the app shares, and everything is rolled back. No real model is called."""

import os
import re
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app, connection
from app.passwords import hash_password
from app.review_page import _items
from app.review_view import ItemView
from db import queries
from tests.test_dataset import files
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


def test_practice_starts_from_the_queue_for_an_approved_batch(db: psycopg.Connection) -> None:
    prepared(db)
    reviewer = signed_in(REVIEWER)
    for n in range(1, 10):
        answer(reviewer, n, "match")
    approved_batch = reviewer.post("/review/C22A016/approve", follow_redirects=False)
    assert "done=1" in approved_batch.headers["location"]
    approved = reviewer.get("/review?tab=approved")
    assert "Approved, answers locked" in approved.text and "9 answered" in approved.text
    export = files(reviewer.get("/dataset/export").content)
    assert sum(row["batch_id"] == "C22A016" for row in export["results.csv"]) == 332

    link = "/review/C22A016"
    practice, another_practice = TestClient(app), TestClient(app)
    for client in (practice, another_practice):
        queue = client.post("/sign-in/practice")
        assert queue.url.path == "/review"
        assert "<h1>Practice review</h1>" in queue.text
        assert "Ready to practice" in queue.text and "0 answered" in queue.text
        assert "Approved, answers locked" not in queue.text and "9 answered" not in queue.text
        assert f'href="{link}" class="queue-item"' in queue.text

    assert practice.get(link).status_code == 200
    answer(practice, 1, "match")
    assert "1 answered" in practice.get("/review").text
    resumed = practice.get(link, follow_redirects=False)
    assert resumed.status_code == 200 and "1 of 9 answered" in resumed.text
    assert "0 answered" in another_practice.get("/review").text

    assert "Approved, answers locked" in reviewer.get("/review?tab=approved").text
    assert files(reviewer.get("/dataset/export").content)["results.csv"] == export["results.csv"]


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
    assert "Item 2 of 9" in page and "Record HACH 10267 as the method for both Total Organic Carbon results?" in page
    # D-162: the TOC/Total Organic Carbon flag is settled at read time by the pair the reports print.
    assert "Not printed on the page" not in page and page.count('class="mk mk-flag"') == 0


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
    benzene = {"kind": "method_used", "analyte": "Benzene", "method": "HACH 10267",
               "reason": "Benzene was run by HACH 10267.", "evidence_id": "DOC-0041:p2"}  # p. 2 never prints it
    prepared(db, extra=[benzene])
    maintainer = signed_in(MAINTAINER)
    item = maintainer.get("/review/C22A016?tab=items&item=1").text
    assert 'class="choice' not in item and "If it matches: " in item
    facts = maintainer.get("/review/C22A016?tab=facts").text
    assert facts.count("Not printed on the page") == 1 and "“Benzene”" in facts  # TOC's flag is settled (D-162)
    assert "Decide it on item 2 of Review items." in facts and 'href="/review/C22A016?tab=items&amp;item=2"' in facts


def test_each_box_on_the_page_carries_the_number_of_the_table_row_it_shows(db: psycopg.Connection) -> None:
    """APC's note on R-03: the page and the table use the same numbers, and a row moves the page only on click."""
    prepared(db)
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=2").text
    assert 'class="q-row" data-row="2" tabindex="0" role="button"' in page and 'data-rows="2" style=' in page
    # APC's note: the whole row is the target, and its hover label says it can be selected, as on the document page.
    assert 'data-tip="Select to find it on the page" data-tip-at="start" aria-label="Method used: find it on the page"' in page
    assert "mouseenter" not in page and '.ann.box[data-rows~="${row.dataset.row}"]' in page


def items_of(db: psycopg.Connection) -> list[ItemView]:
    run = queries.review_run(db, "C22A016")
    assert run is not None
    return _items(db, run)[0]


def test_item_1s_split_sample_id_keeps_its_number_on_both_lines(db: psycopg.Connection) -> None:
    """APC's note on item 1: on DOC-0077 p. 3, IT05 is split over two lines; both pieces carry 2, and row 2 finds
    all three of its boxes."""
    prepared(db)
    trip = items_of(db)[0]
    assert trip.evidence[0].box_rows.count([1, 2]) == 1 and trip.evidence[0].box_rows.count([2, 3]) == 1
    assert trip.evidence[0].boxes_for(2) == 3
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=1").text
    assert 'data-rows="1 2"' in page and 'data-rows="2 3"' in page and 'aria-label="220113-I1-IT05: find it on the page"' in page


def test_item_2_boxes_the_paragraph_and_both_results_rows_and_says_what_the_answer_decides(
        db: psycopg.Connection) -> None:
    """APC's note on item 2, as on the canvas: DOC-0041 p. 2's comparison paragraph (row 2, the method used), and
    the TOC by 415.3 row on p. 38 (IT01) and p. 39 (IT02), each numbered 1 and 3."""
    prepared(db)
    method = items_of(db)[1]
    assert [(e.doc_code, e.page_number) for e in method.evidence] == [("DOC-0041", 2), ("DOC-0041", 38),
                                                                      ("DOC-0041", 39)]
    assert [e.box_rows for e in method.evidence] == [[[2]], [[1, 3]], [[1, 3]]]
    paragraph = method.evidence[0].boxes[0]
    assert paragraph.y < 12 and paragraph.h > 6  # from the heading (y 87 of 792) through the paragraph
    assert method.rows[1][0] == "Method used"  # a fix is read by this label (app/rules.py)
    assert "your answer decides Method" in method.detail and "Method as printed stays TOC by 415.3" in method.detail
    client = signed_in(REVIEWER)
    page = client.get("/review/C22A016?tab=items&item=2").text
    # Rows 1 and 3 have their boxes on p. 38: the whole row opens that tab and finds them, and says so on hover.
    assert ('role="link" data-go="/review/C22A016?tab=items&amp;item=2&amp;page=1#find-1" '
            'data-tip="Select to find it on Lab report, p. 38"') in page
    assert 'id="row-' not in page  # nothing for the address to focus, so no hover label stays open after the jump
    assert 'class="nb nb-out">1<' in page and "<a class=\"nb" not in page
    assert 'class="sr">Lab report, p. 2, DOC-0041</h2>' in page  # the tabs name the pages; no repeated title
    p38 = client.get("/review/C22A016?tab=items&item=2&page=1").text
    assert 'data-rows="1 3"' in p38 and 'data-tip="Open DOC-0041 at page 38"' in p38 and "Open the PDF</a>" not in p38


def test_item_3_boxes_whole_rows_and_brings_back_the_validators_sentence(db: psycopg.Connection) -> None:
    """APC's note on item 3: DOC-0077 p. 2's rows boxed from the sample ID to J and L; p. 1's sentence on why the
    results were flagged J, boxed, as row 3. What L means is not said (ETC is asked)."""
    prepared(db)
    qualifier = items_of(db)[2]
    assert qualifier.rows[2] == ("Why the results were flagged J", ("A method blank was not prepped and analyzed with "
                                 "the batch for TOC samples, results were flagged J."))
    assert [(e.doc_code, e.page_number, e.box_rows) for e in qualifier.evidence] == [
        ("DOC-0077", 2, [[1], [2]]), ("DOC-0077", 1, [[3]])]
    assert all(box.w > 60 for box in qualifier.evidence[0].boxes)  # the whole row, J and L included
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=3").text
    assert "reason L" in page and "L means" not in page


def test_item_4_says_which_pages_were_checked_for_jt01(db: psycopg.Connection) -> None:
    """D-108: DOC-0041 p. 3, DOC-0077 p. 3 and DOC-0005, each linked; DOC-0077 p. 3 is shown with JT01 boxed."""
    prepared(db)
    page = signed_in(REVIEWER).get("/review/C22A016?tab=items&item=4").text
    assert re.search(r'Checked: <a href="/batches/C22A016/documents/DOC-0041\?page=3" data-peek="[^"]+">DOC-0041 p. 3</a>',
                     page)
    assert re.search(r'href="/batches/C22A016/documents/DOC-0077\?page=3" data-peek="[^"]+">DOC-0077 p. 3</a>', page)
    assert re.search(r'<a href="https://[^"]+" target="_blank" rel="noopener">DOC-0005</a>', page)
    assert [(e.doc_code, e.page_number, e.box_rows) for e in items_of(db)[3].evidence] == [
        ("DOC-0041", 3, [[1]]), ("DOC-0077", 3, [[1]])]


def test_spot_checks_show_the_page_as_printed_and_the_codes_reading_in_one_form(db: psycopg.Connection) -> None:
    """APC's notes on items 5 and 9: the unit as printed and the Q column; the code's reading always says detected
    or not, the value and unit, and the qualifier."""
    prepared(db)
    for check in items_of(db)[4:]:
        printed, read = check.rows[0][1], check.rows[1][1]
        assert re.fullmatch(r"\S+ (ug/L|mg/L), (Q: \S+|no qualifier)", printed), printed
        assert re.fullmatch(r"(Detected|Not detected) at \S+ (µg/L|mg/L) \((\S+|no qualifier)\)", read), read
        # The value's row, its unit's heading and the Q heading, all row 1 "Printed on the page" (ETC's note: the
        # printed form names the qualifier, so its heading is boxed too, even when the Q cell is blank).
        assert all(rows == [1] for rows in check.evidence[0].box_rows)
        row, unit, q = check.evidence[0].boxes
        assert abs(unit.y - q.y) < 1 and unit.x < q.x and q.w < 6 and q.y < row.y
        assert check.evidence[0].badges_right[2]


def test_fixing_a_spot_check_edits_the_codes_reading_and_keeps_a_non_detect_a_non_detect(
        db: psycopg.Connection) -> None:
    """The Fix form offers only the code's reading, prefilled in the form app/rules.py reads back; the evidence
    sentence on item 3 is not a field. A non-detect fixed to another limit stays a non-detect (R9)."""
    from app.rules import FixedReading, parse_fix, read_fixed_value

    outcome = prepared(db)
    client = signed_in(REVIEWER)
    form = client.get("/review/C22A016?tab=items&item=5&answer=fix").text
    prefill = re.search(r'name="row_0" value="([^"]+)"', form)
    assert prefill is not None and 'name="row_1"' not in form and prefill.group(1).startswith("Not detected at ")
    edited = re.sub(r"\d+\.\d+", "9.99", prefill.group(1))
    assert "error" not in answer(client, 5, "fix", "The page prints 9.99.", row_0=edited)
    saved = db.execute("SELECT corrected_value FROM decisions d JOIN review_items i ON i.id = d.review_item_id "
                       "WHERE i.run_id = %s AND d.choice = 'correct'", (outcome.run_id,)).fetchone()
    assert saved is not None
    assert read_fixed_value(parse_fix(saved[0])["Read by the code"]) == FixedReading(None, "9.99", "U")
    qualifier_form = client.get("/review/C22A016?tab=items&item=3&answer=fix").text
    assert 'name="row_1"' in qualifier_form and 'name="row_2"' not in qualifier_form


def test_previous_and_next_buttons_and_the_folding_question_panel(db: psycopg.Connection) -> None:
    """APC's notes: quiet Previous and Next buttons before Background (J and K still work); the question panel
    folds like the list, and stays open while an answer is being given."""
    prepared(db)
    client = signed_in(REVIEWER)
    first = client.get("/review/C22A016?tab=items&item=1").text
    assert '<span class="btn-quiet off" aria-disabled="true">' in first
    assert 'href="/review/C22A016?tab=items&amp;item=2" rel="next" aria-keyshortcuts="j">Next item' in first
    assert first.index('class="q-nav"') < first.index('class="bg"')
    assert 'id="qfold" aria-controls="q-body"' in first and '"question-panel-folded"' in first
    assert 'grid.classList.toggle("q-folded", true &&' in first and 'e.key === "j"' in first
    last = client.get("/review/C22A016?tab=items&item=9").text
    assert 'rel="prev" aria-keyshortcuts="k">' in last and 'Next item' in last and 'rel="next"' not in last
    answering = client.get("/review/C22A016?tab=items&item=1&answer=match").text
    assert 'grid.classList.toggle("q-folded", false &&' in answering
    assert 'data-tip="The samples one lab reported together" data-tip-at="start">Lab batch <span' in first


def test_each_review_request_runs_a_fixed_number_of_statements(db: psycopg.Connection,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """APC's note on lag: each statement is a round trip to the database, so a page builds the pages of the one item
    shown, in one query, and the other items only from their state. Before, an item cost 33 statements."""
    prepared(db)
    client = signed_in(REVIEWER)
    ran: list[str] = []
    execute = psycopg.Cursor.execute

    def counted(self: psycopg.Cursor[Any], query: Any, *args: Any, **kwargs: Any) -> psycopg.Cursor[Any]:
        ran.append(str(query))
        return execute(self, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Cursor, "execute", counted)
    for n in range(1, 10):
        ran.clear()
        assert client.get(f"/review/C22A016?tab=items&item={n}").status_code == 200
        assert len(ran) <= 14, (n, len(ran))
        assert sum("FROM unnest(" in q for q in ran) <= 2, n  # its pages, and the validator's sentence on item 3
        assert not any("FROM run_steps" in q for q in ran)  # the recorded run is read on its own tab only
    ran.clear()
    assert "error" not in answer(client, 1, "match")
    assert len(ran) <= 14


def test_choosing_an_answer_opens_its_form_without_loading_the_page(db: psycopg.Connection) -> None:
    """APC's note on lag: every answer's form is on the page, hidden until chosen; the link still opens it without
    scripts. Cancel marks the saved answer again, which each choice carries, not the one the address opened."""
    prepared(db)
    client = signed_in(REVIEWER)
    item = client.get("/review/C22A016?tab=items&item=5").text
    forms = re.findall(r'<form method="post" action="/review/C22A016/items/5/answer" class="answer-form" '
                       r'data-answer="(\w+)"( hidden)?>', item)
    assert forms == [("match", " hidden"), ("fix", " hidden"), ("cant", " hidden")]
    assert "autofocus" not in item and 'name="row_0"' in item and "What would you need to decide?" in item
    assert 'c.addEventListener("click"' in item and "history.replaceState" in item
    assert re.findall(r'data-answer="(\w+)" data-saved="(\w+)"', item) == [
        ("match", "false"), ("fix", "false"), ("cant", "false")]
    assert "error" not in answer(client, 5, "match")
    fixing = client.get("/review/C22A016?tab=items&item=5&answer=fix").text
    shown = re.findall(r'class="answer-form" data-answer="(\w+)">', fixing)
    assert shown == ["fix"] and fixing.count("autofocus") == 1
    assert re.findall(r'data-answer="(\w+)" data-saved="(\w+)"', fixing) == [
        ("match", "true"), ("fix", "false"), ("cant", "false")]
    assert 'c.dataset.saved === "true"' in fixing


def test_reviews_references_open_in_the_peek_pop_up(db: psycopg.Connection) -> None:
    """D-156: the pages Review cites open in the peek pop-up, never leaving the item; the link stays the page itself
    for a new tab. The rulebook and the PDF icon stay ordinary links."""
    prepared(db)
    client = signed_in(REVIEWER)
    item = client.get("/review/C22A016?tab=items&item=4").text
    assert item.count('<dialog class="peek" id="peek"') == 1 and '/static/peek.js' in item
    assert 'href="/batches/C22A016/documents/DOC-0041" data-peek="/peek/DOC-0041/1?batch=C22A016' in item  # header
    checked = re.search(r'href="/batches/C22A016/documents/DOC-0077\?page=3" data-peek="([^"]+)"', item)
    assert checked is not None and "term=220113-I1-JT01" in checked.group(1)
    assert 'data-peek="/rulebook' not in item and re.search(r'class="pdfgo"[^>]*data-peek', item) is None
    rows = client.get("/review/C22A016?tab=rows").text
    first = re.search(r'data-peek="(/peek/DOC-0041/\d+\?[^"]+sample=[^"]+)"', rows)
    assert first is not None
    peek = client.get(first.group(1).replace("&amp;", "&"))
    assert peek.status_code == 200 and peek.text.count('class="ann box show"') == 1  # the row, boxed
    assert "can't place this value" not in peek.text
    facts = client.get("/review/C22A016?tab=facts").text
    assert "data-peek=\"/peek/DOC-0077/2?batch=C22A016&amp;term=220113-I1-IT01&amp;across=1" in facts
