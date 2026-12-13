"""The review items made at the end of Prepare (D-112, D-118), the practice copy (D-075) and the queries Review
reads. A scripted model stands in for the real one; every test is rolled back."""

import random

import psycopg
import pytest
from psycopg.errors import CheckViolation

from app.prepare import Prepared, prepare
from app.review_items import copy_for_practice, practice_source
from app.rules import answer_problem, approval_blockers, context_problem
from db.queries import (
    practice_queue,
    review_progress,
    review_queue,
    run_cost_line,
    run_facts,
    run_items,
    run_steps,
)
from tests.agent_scripts import (
    METHOD_USED,
    TOC_J,
    TRIP_BLANKS,
    call,
    final,
    scripted,
    slow_after,
)


def prepared(conn: psycopg.Connection, seed: int = 1, extra: list[dict[str, str]] | None = None) -> Prepared:
    coverage = [{"kind": "coverage", "reason": "All 15 samples were reported.", "evidence_id": "DOC-0077:p1"}]
    model = scripted(
        lambda info: [call("list_batch_documents")],
        lambda info: [call("read_page", doc_id="DOC-0077", page=1), call("read_page", doc_id="DOC-0077", page=2),
                      call("read_page", doc_id="DOC-0077", page=3), call("read_page", doc_id="DOC-0041", page=2)],
        lambda info: [final(info, TRIP_BLANKS + TOC_J + METHOD_USED + coverage + (extra or []))],
    )
    return prepare(conn, "C22A016", "claude-haiku-5.5", model=model, rng=random.Random(seed))


def one(conn: psycopg.Connection, sql: str, values: tuple[object, ...] = ()) -> int:
    row = conn.execute(sql, values).fetchone()
    assert row is not None
    return int(row[0])


def user(conn: psycopg.Connection, name: str, role: str) -> int:
    return one(conn, "INSERT INTO users (name, role) VALUES (%s, %s) RETURNING id", (name, role))


def test_c22a016_gets_nine_review_items_in_the_order_review_shows_them(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    assert (outcome.status, outcome.facts, outcome.items) == ("draft", 7, 9)
    items = run_items(loaded_db, outcome.run_id)
    assert [(i.kind, i.description) for i in items[:4]] == [
        ("fact", "Sample types the reports state: 3 facts"),
        ("fact", "The method the reports say was used: 1 fact"),
        ("fact", "Validator qualifiers the reports apply: 2 facts"),
        ("unstated_value", "220113-I1-JT01 is listed, but no report states its sample type"),
    ]
    assert [i.kind for i in items[4:]] == ["transcription_check"] * 5
    assert [len(i.fact_ids) for i in items[:3]] == [3, 1, 2]  # the coverage fact has no item
    assert items[3].sample_code == "220113-I1-JT01"
    assert (items[3].doc_code, items[3].page_number) == ("DOC-0041", 3)
    assert all(i.state.latest is None for i in items)


def test_the_five_spot_checks_cover_both_layouts_and_repeat_for_the_same_seed(loaded_db: psycopg.Connection) -> None:
    def checks(seed: int) -> list[tuple[str, str]]:  # (analyte, sample)
        outcome = prepared(loaded_db, seed)
        return [(str(analyte), str(sample)) for analyte, sample in loaded_db.execute(
            "SELECT r.analyte_printed, s.sample_code FROM review_items i JOIN results r ON r.id = i.result_id "
            "JOIN samples s ON s.id = r.sample_id WHERE i.run_id = %s AND i.kind = 'transcription_check' "
            "ORDER BY i.id", (outcome.run_id,)).fetchall()]

    first = checks(5)
    assert len(first) == 5
    assert any(analyte == "Total Organic Carbon" for analyte, _ in first)
    assert any(analyte != "Total Organic Carbon" for analyte, _ in first)
    assert checks(5) == first
    assert any(checks(seed) != first for seed in (6, 7, 8))


def test_a_spot_check_says_what_to_check_beside_the_page_the_value_was_read_from(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    rows = loaded_db.execute(
        "SELECT i.description, i.page_id = r.page_id, s.sample_code FROM review_items i "
        "JOIN results r ON r.id = i.result_id JOIN samples s ON s.id = r.sample_id "
        "WHERE i.run_id = %s AND i.kind = 'transcription_check'", (outcome.run_id,)).fetchall()
    assert len(rows) == 5
    for description, same_page, sample in rows:
        assert same_page
        assert description.startswith(f"Check that {sample}'s ") and " was read as " in description


def test_a_fact_that_failed_its_checks_stays_in_its_groups_item_with_its_note(loaded_db: psycopg.Connection) -> None:
    outside = [{"kind": "qualifier", "sample_id": "220113-I1-IT01", "qualifier_printed": "J",
                "reason": "The results table prints J.", "evidence_id": "DOC-0005:p3"}]
    # DOC-0005 isn't one of the batch's pages and doesn't print that sample ID there, so the fact fails its checks
    # twice and is kept with a note (D-094).
    model = scripted(
        lambda info: [call("read_page", doc_id="DOC-0005", page=3), call("read_page", doc_id="DOC-0077", page=2)],
        lambda info: [final(info, TOC_J + outside)])
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model, rng=random.Random(1))
    items = run_items(loaded_db, outcome.run_id)
    qualifier = next(i for i in items if i.description.startswith("Validator qualifiers"))
    notes = [f.check_note for f in run_facts(loaded_db, outcome.run_id) if f.fact_id in qualifier.fact_ids]
    assert len(notes) == 3 and len([n for n in notes if n]) == 1


def test_a_run_that_timed_out_has_no_review_items(loaded_db: psycopg.Connection) -> None:
    model = slow_after(lambda info: [call("read_page", doc_id="DOC-0077", page=1)], seconds=5)
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model, timeout=1)
    assert (outcome.status, outcome.items) == ("timed_out", 0)
    assert run_items(loaded_db, outcome.run_id) == []


def test_review_reads_a_runs_facts_steps_and_cost(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    assert [f.kind for f in run_facts(loaded_db, outcome.run_id)] == [
        "sample_type", "sample_type", "sample_type", "qualifier", "qualifier", "method_used", "coverage"]
    steps = run_steps(loaded_db, outcome.run_id)
    # The model asks for four pages in one turn, and the tools run at the same time, so they finish in any order.
    assert (steps[0].tool_name, steps[0].doc_code) == ("list_batch_documents", None)
    assert sorted((s.doc_code, s.page_number) for s in steps if s.tool_name == "read_page") == [
        ("DOC-0041", 2), ("DOC-0077", 1), ("DOC-0077", 2), ("DOC-0077", 3)]
    loaded_db.execute("UPDATE runs SET cost_usd = 0.00283, requests = 6 WHERE id = %s", (outcome.run_id,))
    line = run_cost_line(loaded_db, outcome.run_id)
    assert line is not None
    assert line.text.endswith("$0.0028 (less than 1 cent)") and line.hover.endswith("$0.0028 for 6 requests")


def test_the_latest_answer_counts_and_progress_counts_items_answered_once(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    reviewer = user(loaded_db, "Test reviewer", "reviewer")
    first, second = [i.item_id for i in run_items(loaded_db, outcome.run_id)[:2]]
    for item, choice in [(first, "confirm"), (first, "cant_tell"), (first, "confirm"), (second, "cant_tell")]:
        loaded_db.execute("INSERT INTO decisions (review_item_id, decided_by, choice) VALUES (%s, %s, %s)",
                          (item, reviewer, choice))
    latest = {i.item_id: i.state.latest.choice for i in run_items(loaded_db, outcome.run_id) if i.state.latest}
    assert latest == {first: "confirm", second: "cant_tell"}
    batch = one(loaded_db, "SELECT batch_id FROM runs WHERE id = %s", (outcome.run_id,))
    assert (outcome.run_id, "draft", 9, 2) in review_progress(loaded_db, batch)
    entry = next(e for e in review_queue(loaded_db) if e.run_id == outcome.run_id)
    assert (entry.batch_code, entry.items, entry.answered, entry.cant_tell) == ("C22A016", 9, 2, 1)


def test_a_cant_tell_goes_back_to_the_reviewer_after_the_maintainers_context(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    reviewer = user(loaded_db, "Test reviewer", "reviewer")
    maintainer = user(loaded_db, "Test maintainer", "maintainer")
    item = run_items(loaded_db, outcome.run_id)[0]
    loaded_db.execute("INSERT INTO decisions (review_item_id, decided_by, choice, decided_at) VALUES (%s, %s, %s, now())",
                      (item.item_id, reviewer, "cant_tell"))
    state = run_items(loaded_db, outcome.run_id)[0].state
    assert answer_problem("draft", False, "reviewer", "confirm", None, None, state) is not None
    assert context_problem("draft", "maintainer", "DOC-0077 p. 3 lists them.", state) is None
    note = one(loaded_db, "INSERT INTO context_notes (review_item_id, written_by, note, written_at) "
                          "VALUES (%s, %s, %s, now() + interval '1 minute') RETURNING id",
               (item.item_id, maintainer, "DOC-0077 p. 3 lists them."))
    page = one(loaded_db, "SELECT page_id FROM review_items WHERE id = %s", (item.item_id,))
    loaded_db.execute("INSERT INTO context_note_pages (context_note_id, page_id) VALUES (%s, %s)", (note, page))
    state = run_items(loaded_db, outcome.run_id)[0].state
    assert answer_problem("draft", False, "reviewer", "confirm", None, None, state) is None
    assert approval_blockers("draft", False, [state]) == ["1 item with context, waiting for the reviewer to answer again."]


def test_a_note_cant_be_empty_and_a_page_is_cited_once_per_note(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    maintainer = user(loaded_db, "Test maintainer", "maintainer")
    item = run_items(loaded_db, outcome.run_id)[0].item_id
    with pytest.raises(CheckViolation), loaded_db.transaction():
        loaded_db.execute("INSERT INTO context_notes (review_item_id, written_by, note) VALUES (%s, %s, '  ')",
                          (item, maintainer))


# ---------- The practice copy (D-075) ----------

def test_a_practice_run_copies_the_items_points_back_to_the_facts_and_has_no_answers(
        loaded_db: psycopg.Connection) -> None:
    source = prepared(loaded_db)
    assert practice_source(loaded_db, "C22A016") == source.run_id
    practice = copy_for_practice(loaded_db, source.run_id)
    copied, original = run_items(loaded_db, practice), run_items(loaded_db, source.run_id)
    assert [(i.kind, i.description, i.fact_ids, i.doc_code, i.page_number) for i in copied] == [
        (i.kind, i.description, i.fact_ids, i.doc_code, i.page_number) for i in original]
    assert [i.item_id for i in copied] != [i.item_id for i in original]
    assert all(i.state.latest is None for i in copied)
    assert run_facts(loaded_db, practice) == run_facts(loaded_db, source.run_id)
    assert run_steps(loaded_db, practice) == run_steps(loaded_db, source.run_id)
    assert one(loaded_db, "SELECT count(*) FROM results WHERE run_id = %s", (practice,)) == 0
    assert one(loaded_db, "SELECT practice_of_run_id FROM runs WHERE id = %s", (practice,)) == source.run_id
    assert one(loaded_db, "SELECT requests FROM runs WHERE id = %s", (practice,)) == 0  # no model call


def test_practice_runs_stay_out_of_progress_the_queue_and_the_next_practice(loaded_db: psycopg.Connection) -> None:
    source = prepared(loaded_db)
    practice = copy_for_practice(loaded_db, source.run_id)
    batch = one(loaded_db, "SELECT batch_id FROM runs WHERE id = %s", (source.run_id,))
    assert practice not in [run for run, *_ in review_progress(loaded_db, batch)]
    assert practice not in [e.run_id for e in review_queue(loaded_db)]
    assert practice_source(loaded_db, "C22A016") == source.run_id
    with pytest.raises(ValueError):
        copy_for_practice(loaded_db, practice)


def test_a_practice_run_is_never_approved_so_no_export_can_reach_it(loaded_db: psycopg.Connection) -> None:
    source = prepared(loaded_db)
    practice = copy_for_practice(loaded_db, source.run_id)
    maintainer = user(loaded_db, "Test maintainer", "maintainer")
    with pytest.raises(CheckViolation), loaded_db.transaction():
        loaded_db.execute("UPDATE runs SET status = 'approved', approved_by = %s, approved_at = now() "
                          "WHERE id = %s", (maintainer, practice))
    loaded_db.execute("UPDATE runs SET status = 'approved', approved_by = %s, approved_at = now() WHERE id = %s",
                      (maintainer, source.run_id))  # a real run can be


def test_the_practice_queue_shows_the_testers_own_copy_and_marks_it_finished_once_every_item_is_answered(
        loaded_db: psycopg.Connection) -> None:
    source = prepared(loaded_db)

    def entry(mine: int | None) -> tuple[int, str, int, int]:
        found = next(e for e in practice_queue(loaded_db, mine) if e.batch_code == "C22A016")
        return found.run_id, found.status, found.items, found.answered

    assert entry(None) == (source.run_id, "draft", 9, 0)  # before practising, the batch to start from
    practice = copy_for_practice(loaded_db, source.run_id)
    tester = user(loaded_db, "Test practice", "practice")
    items = run_items(loaded_db, practice)
    for item in items[:8]:
        loaded_db.execute("INSERT INTO decisions (review_item_id, decided_by, choice) VALUES (%s, %s, 'confirm')",
                          (item.item_id, tester))
    assert entry(practice) == (practice, "practice", 9, 8)
    loaded_db.execute("INSERT INTO decisions (review_item_id, decided_by, choice) VALUES (%s, %s, 'confirm')",
                      (items[8].item_id, tester))
    assert entry(practice) == (practice, "practice_finished", 9, 9)
    # A second tester, with no copy yet or a copy of their own, never sees the first tester's answers.
    assert entry(None) == (source.run_id, "draft", 9, 0)
    second = copy_for_practice(loaded_db, source.run_id)
    assert entry(second) == (second, "practice", 9, 0)
    real = next(e for e in review_queue(loaded_db) if e.batch_code == "C22A016")
    assert (real.run_id, real.status, real.answered) == (source.run_id, "draft", 0)  # the real run is untouched
