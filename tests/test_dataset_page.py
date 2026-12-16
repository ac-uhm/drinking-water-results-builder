"""The Dataset page, through the app (slice 3, D-128, D-136 to D-149): the empty state, the approved rows with their
pages, rows waiting for review, filters, columns, Export and the practice preview. A scripted model prepares C22A016;
every database test is rolled back. No real model is called."""

import re
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.dataset import category, run_dataset_rows
from app.dataset_page import Ask, Links, ask_from, query
from app.main import app, connection
from tests.test_dataset import ISP, approved_run, without_an_approved_c22a016
from tests.test_review_items import prepared

TOC = "Total organic carbon"


@pytest.fixture
def app_db(loaded_db: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """The app's requests use the test's own connection, so they see its rows and nothing outlives the test."""
    if loaded_db.execute("SELECT count(*) FROM users WHERE role = 'practice'").fetchone() == (0,):
        loaded_db.execute("INSERT INTO users (name, role) VALUES ('Practice reviewer', 'practice')")
    app.dependency_overrides[connection] = lambda: loaded_db
    yield loaded_db
    app.dependency_overrides.clear()


def c22a016_rows(page: str) -> list[str]:
    """The table rows of C22A016's samples that a Dataset page shows. Every row is on the page so its script can
    filter as the user types (D-157); the ones the filters leave out carry the hidden attribute."""
    rows = re.findall(r"<tr[^>]*>.*?</tr>", page, re.DOTALL)
    return [r for r in rows if "220113-I1-" in r and " hidden>" not in r.split(">", 1)[0] + ">"]


# ---------- Without the database ----------

def test_d147_category_comes_from_the_printed_method_never_the_method_an_answer_set() -> None:
    assert category("EPA 524.2") == "Volatile organic compounds"
    assert category("TOC by  415.3") == TOC
    assert category("HACH 10267") is None  # the method used after an answer is not what groups the row


def test_the_query_reads_back_what_it_writes_and_the_switch_flips_reviewed_only() -> None:
    ask = Ask(q="benzene", categories=(TOC,), reviewed_only=False, columns=("category",), sort="result", desc=True,
              batches=("C22A016",))
    params: dict[str, list[str]] = {}
    for pair in query(ask)[1:].split("&"):
        name, _, value = pair.partition("=")
        params.setdefault(name, []).append(value.replace("+", " ").replace("%2C", ","))
    assert ask_from(params) == ask
    assert ask_from({}).reviewed_only and not ask_from({"flip": ["1"]}).reviewed_only
    assert ask_from({"reviewed": ["0"], "flip": ["1"]}).reviewed_only
    assert ask_from({"sort": ["no such column"]}).sort == "analyte"


# ---------- Through the app ----------

def test_the_dataset_opens_on_the_empty_state_with_both_ways_on(app_db: psycopg.Connection) -> None:
    """D-138: Reviewed only is on by default, so before an approval the page says what to do next."""
    without_an_approved_c22a016(app_db)
    prepared(app_db)
    page = TestClient(app).get("/dataset").text
    assert "No reviewed rows yet" in page and "The 332 rows from C22A016 appear here once the batch is approved" in page
    assert 'href="/review/C22A016"' in page and 'href="/dataset?reviewed=0"' in page
    assert "Show the 332 rows waiting for review" in page
    assert 'href="/dataset" class="step on" aria-current="page"' in page  # the header's third step is linked
    assert "export=1" not in page and "/dataset/export" not in page


def test_rows_waiting_for_review_are_marked_in_blue_only_with_reviewed_only_off(app_db: psycopg.Connection) -> None:
    """D-129, D-149: the bar and tint come from the row's class; the clock and the words say it without colour."""
    without_an_approved_c22a016(app_db)
    prepared(app_db)
    page = TestClient(app).get("/dataset?reviewed=0").text
    rows = c22a016_rows(page)
    assert len(rows) == 332 and all(r.startswith('<tr class="waiting"') for r in rows)
    assert all('<span class="wait-tag">' in r for r in rows)  # always visible in the pinned Sample column (D-157)
    assert all(">Not reviewed yet</a>" in r and 'data-tip="Open C22A016 in Review"' in r for r in rows)
    assert 'role="switch" aria-checked="false"' in page and "waiting for review." in page
    # Nothing is reviewed yet, so Export is off and says what to do, rather than opening a dialog that can't download
    assert "export=1" not in page and 'data-tip="Nothing is reviewed yet: approve a batch on Review"' in page


def test_an_approved_batch_shows_its_rows_each_value_linked_to_its_page(app_db: psycopg.Connection) -> None:
    """D-136: a fixed method shows the reviewer's value, links to the page the answer took it from, and the Review
    column says Fixed and links to the decision."""
    approved_run(app_db, {2: "Method used: HACH 10267 → HACH Method 10267"})
    page = TestClient(app).get("/dataset").text
    rows = c22a016_rows(page)
    assert len(rows) == 332 and not any('class="waiting"' in r for r in rows)
    assert "reviewed rows from C22A016" in page and "approved by TSR on" in page
    assert 'href="/review/C22A016?tab=items">See the 9 review decisions' in page
    toc = [r for r in rows if "Total Organic Carbon" in r]
    assert len(toc) == 2
    for row in toc:
        assert 'href="/batches/C22A016/documents/DOC-0041?page=2"' in row and "HACH Method 10267" in row
        assert 'href="/review/C22A016?tab=items&amp;item=2"' in row and ">Fixed<" in row
        # its results page, opening with its row found
        assert re.search(r'href="/batches/C22A016/documents/DOC-0041\?page=3[89]&amp;sample=220113-I1-IT0[12]&amp;'
                         r'analyte=Total\+Organic\+Carbon"', row)
    assert all('class="c-docid" href="/batches/C22A016/documents/DOC-0041?page=' in r for r in rows)
    for row in toc:  # TOC's MRL is the HACH 10267 floor from p. 2's statement (D-028), and says so
        assert re.search(r'data-tip="Set by decision D-028 from DOC-0041 p. 2"[^>]*>1.5<', row)
    benzene = next(r for r in rows if "220113-I1-HT02" in r and ">Benzene<" in r)
    assert re.search(r'href="/batches/C22A016/documents/DOC-0041\?page=\d+"[^>]* data-tip="From DOC-0041 p. \d+"[^>]*>0\.',
                     benzene)  # the MDL and MRL link to the limits page that prints them
    trip = next(r for r in rows if "220113-I1-HT01" in r)
    assert 'href="/batches/C22A016/documents/DOC-0077?page=3"' in trip and ">Trip blank<" in trip
    assert "Not mapped" in trip and "Trip blank: no location" in trip


def test_a_screening_level_links_to_the_page_that_prints_it(app_db: psycopg.Connection) -> None:
    """Levels compared: each level opens its own page; a document not read for the batch opens its public PDF."""
    from app.dataset_page import BY_KEY

    run_id = approved_run(app_db)
    rows = run_dataset_rows(app_db, run_id, "approved", {"total organic carbon": [ISP]})
    it02 = next(r for r in rows if r.sample_id == "220113-I1-IT02" and r.analyte_printed == "Total Organic Carbon")
    links = Links({"C22A016": frozenset({"DOC-0041"})}, {"DOC-0005": "https://example.org/doc-0005.pdf"})
    [level] = BY_KEY["levels"].cell(it02, links).parts
    assert (level.text, level.href, level.outside) == ("2000 ppb ISP", "https://example.org/doc-0005.pdf#page=1", True)
    # D-156: a click peeks at DOC-0005's row for the analyte
    assert level.peek.startswith("/peek/DOC-0005/1?batch=C22A016&level=Total+Organic+Carbon&label=ISP+2000+ppb")
    assert BY_KEY["exceeds"].cell(it02, links).parts[0].text == "Yes"
    assert BY_KEY["result_ug"].cell(it02, links).parts[0].text == "2280"


def test_the_filters_keep_their_rows_and_count_each_choice(app_db: psycopg.Connection) -> None:
    approved_run(app_db)
    client = TestClient(app)
    toc = client.get("/dataset", params={"category": TOC}).text
    assert len(c22a016_rows(toc)) == 2 and '<strong id="ds-n">2</strong> <span id="ds-n-w">rows</span>' in toc
    assert re.search(r"Volatile organic compounds</span><span class=\"n\">330<", toc)
    assert f'Category<span class="chip-v">: {TOC}</span>' in toc and "Clear all" in toc
    benzene = client.get("/dataset", params={"q": "benzene"}).text
    assert c22a016_rows(benzene) and all(">Benzene<" in r or "benzene" in r.lower() for r in c22a016_rows(benzene))
    unmapped = client.get("/dataset", params={"location": "Not mapped"}).text
    assert c22a016_rows(unmapped) and all("Not mapped" in r for r in c22a016_rows(unmapped))
    nothing = client.get("/dataset", params={"q": "no such analyte"}).text
    assert "No rows match these filters." in nothing and "Clear all filters" in nothing
    for off in ("Stage", "Agency", "Date", "Lab"):
        assert f'aria-disabled="true" tabindex="0" data-tip="Not used in v1">{off}' in toc


def test_the_batch_filter_keeps_one_batchs_rows_and_every_link_keeps_it(app_db: psycopg.Connection) -> None:
    """APC's note: Explore's approved batch opens the Dataset on its own rows (/dataset?batch=C22A016). The Batch menu
    works like Category and Location; sorting and Export keep the batch; its Clear drops it."""
    approved_run(app_db)
    client = TestClient(app)
    page = client.get("/dataset", params={"batch": "C22A016"}).text
    assert len(c22a016_rows(page)) == 332 and '<strong id="ds-n">332</strong>' in page
    assert 'Batch<span class="chip-v">: C22A016</span>' in page and "Clear all" in page
    assert re.search(r'name="batch" value="C22A016" checked><span>C22A016</span><span class="n">332<', page)
    assert all('data-batch="C22A016"' in r for r in c22a016_rows(page))
    assert 'href="/dataset?batch=C22A016&amp;sort=' in page  # a column's sort link
    assert "/dataset?batch=C22A016&amp;export=1" in page  # Export keeps the batch
    clear = re.search(r'<a class="clear" href="([^"]*)" data-clear="batch">', page)
    assert clear is not None and "batch=" not in clear.group(1)
    other = client.get("/dataset", params={"batch": "NOT-A-BATCH"}).text
    assert "No rows match these filters." in other and 'name="batch" value="NOT-A-BATCH" checked' in other


def test_the_columns_picker_adds_columns_with_data_and_keeps_others_off(app_db: psycopg.Connection) -> None:
    approved_run(app_db)
    page = TestClient(app).get("/dataset", params=[("cols", "1"), ("col", "category"), ("col", "analyte")]).text
    header = page[page.index("<thead>"):page.index("</thead>")]
    assert ">Category<" in header and ">Sample<" in header and ">Source<" in header and ">Result<" not in header
    assert 'data-tip="Printed as EPA 524.2, DOC-0041 p. 4"' in page
    # Off columns are grouped under a heading that says why, not greyed with a hover label (D-157)
    menu = page[page.index('class="pop pop-cols"'):]
    assert menu.index("No values in these rows") < menu.index(">Lab package level<") < menu.index("Not used in v1")
    assert menu.index("Not used in v1") < menu.index(">Level in DOC-0004<")


def test_export_offers_one_row_per_result_and_never_rows_waiting_for_review(app_db: psycopg.Connection) -> None:
    """D-139, D-148: one format and Everything reviewed are live; the rest are shown off."""
    approved_run(app_db)
    page = TestClient(app).get("/dataset?export=1").text
    dialog = page[page.index('role="dialog"'):]
    assert 'href="/dataset/export"' in dialog and "332 rows, all reviewed batches" in dialog
    assert dialog.count('data-tip="Not used in v1"') == 3  # One row per sample, Analyte list, Current view
    assert "Rows waiting for review are never exported" in dialog
    assert all(f in dialog for f in ("results.csv", "level_comparisons.csv", "data_dictionary.csv", "manifest.csv"))


def test_the_practice_preview_shows_the_practice_answers_and_never_exports(app_db: psycopg.Connection) -> None:
    """D-128: reached from the Practice finished pop-up; the rows under a Practice copy banner, Export off."""
    without_an_approved_c22a016(app_db)
    prepared(app_db)
    practice = TestClient(app)
    practice.post("/sign-in/practice")
    practice.get("/review/C22A016?tab=items")
    for n in range(1, 10):
        practice.post(f"/review/C22A016/items/{n}/answer", data={"answer": "match", "note": ""})
    assert 'href="/dataset/practice"' in practice.get("/review/C22A016?tab=items&confirm=1").text
    preview = practice.get("/dataset/practice").text
    assert "Practice copy" in preview and "with your practice answers" in preview
    assert len(c22a016_rows(preview)) == 332 and "Practice answer" in preview
    assert "/dataset/export" not in preview and "export=1" not in preview
    assert "Practice copy: nothing is exported" in preview
    assert "/dataset/export" not in practice.get("/dataset/practice?export=1").text


def test_the_practice_preview_is_the_practice_reviewers_own(app_db: psycopg.Connection) -> None:
    prepared(app_db)
    anonymous = TestClient(app).get("/dataset/practice", follow_redirects=False)
    assert anonymous.headers["location"].startswith("/sign-in")
    practice = TestClient(app)
    practice.post("/sign-in/practice")
    assert practice.get("/dataset/practice", follow_redirects=False).headers["location"] == "/review"  # no copy yet


def test_toc_finds_the_toc_rows_and_numbers_sort_highest_first(app_db: psycopg.Connection) -> None:
    """D-157: "TOC" finds the rows the lab printed as "TOC by 415.3"; a number column's first click sorts it highest
    first; every sortable header shows the sort icon; the page filters in place (its script is on the page)."""
    approved_run(app_db)
    client = TestClient(app)
    toc = client.get("/dataset", params={"q": "TOC"}).text
    assert len(c22a016_rows(toc)) == 2 and all("Total Organic Carbon" in r for r in c22a016_rows(toc))
    for words in ("VOC", "volatile organic"):  # the short name DOC-0077 p. 1 prints, and the label
        assert len(c22a016_rows(client.get("/dataset", params={"q": words}).text)) == 330
    page = client.get("/dataset").text
    assert re.search(r'href="/dataset\?sort=result&amp;dir=desc" data-sort', page)
    assert re.search(r'href="/dataset\?sort=location&amp;dir=asc" data-sort', page)
    assert page.count('class="sort-i"') == 19 and 'addEventListener("input", apply)' in page
    assert "<tr" in page and 'data-text="' in page and 'data-cat="Total organic carbon"' in page


def test_no_level_says_why_for_its_analyte(app_db: psycopg.Connection) -> None:
    """D-153: DOC-0005 prints "--" for 1,1,1-Trichloroethane; it prints Ethylbenzene's level under another name, which
    waits for ETC."""
    approved_run(app_db)
    rows = c22a016_rows(TestClient(app).get("/dataset", params={"q": "220113-I1-HT02"}).text)
    tca = next(r for r in rows if ">1,1,1-Trichloroethane<" in r)
    assert "None printed" in tca and "DOC-0005 p. 1 prints no level for it (--)" in tca
    ethyl = next(r for r in rows if ">Ethyl benzene<" in r)
    assert "Waiting for ETC" in ethyl and "Ethylbenzene" in ethyl

def test_every_value_link_peeks_at_its_page_with_what_to_box(app_db: psycopg.Connection) -> None:
    """D-156: each value link and the Source chip open the peek pop-up, which is told what to box on the page; the
    link's own address stays the page, for a new tab. Links that peek no longer carry the small PDF icon."""
    approved_run(app_db)
    page = TestClient(app).get("/dataset", params={"q": "220113-I1-IT02"}).text
    assert 'id="peek"' in page and 'src="/static/peek.js"' in page
    toc = next(r for r in c22a016_rows(page) if "Total Organic Carbon" in r)
    peeks = re.findall(r'data-peek="([^"]+)"', toc)
    source = ("/peek/DOC-0041/39?batch=C22A016&amp;sample=220113-I1-IT02&amp;analyte=Total+Organic+Carbon"
              "&amp;label=Total+Organic+Carbon%2C+TOC+by+415.3")
    assert source in peeks  # the Source chip: the results row, captioned as the page prints it
    assert any(p.startswith("/peek/DOC-0041/2?batch=C22A016&amp;term=1.5+mg%2FL") for p in peeks)  # D-028's floor
    assert any(p.startswith("/peek/DOC-0005/1?batch=C22A016&amp;term=220113-I1-IT02&amp;term=I1-") for p in peeks)
    assert 'class="pdf-i"' not in page
    benzene = next(r for r in c22a016_rows(page) if ">Benzene<" in r)
    assert re.search(r'data-peek="/peek/DOC-0041/\d+\?batch=C22A016&amp;analyte=Benzene&amp;method=EPA\+524.2', benzene)
