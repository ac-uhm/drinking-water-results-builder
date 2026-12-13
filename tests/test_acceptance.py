"""The proposal's acceptance criteria (docs/proposal.md, "Three acceptance criteria"). No real model is called."""

import psycopg

from app.prepare import prepare
from tests.agent_scripts import TOC_J, TRIP_BLANKS, call, final, scripted, slow_after


def test_c22a016_draft_shows_trip_blanks_and_toc_j(loaded_db: psycopg.Connection) -> None:
    """1. Given the three public C22A016 reports, when the batch is prepared, then the draft holds source-linked
    results and the agent's facts, including the three trip blanks and the validator's J on both TOC results."""
    model = scripted(
        lambda info: [call("list_batch_documents")],
        lambda info: [call("read_page", doc_id="DOC-0077", page=3), call("read_page", doc_id="DOC-0077", page=2)],
        lambda info: [final(info, TRIP_BLANKS + TOC_J)],
    )
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model)

    assert (outcome.status, outcome.results, outcome.facts) == ("draft", 332, 5)
    # Review gets the sample types, the validator qualifiers, JT01's missing type and 5 spot checks.
    assert outcome.items == 8
    linked = loaded_db.execute(
        "SELECT count(*), count(DISTINCT r.page_id) FROM results r WHERE r.run_id = %s", (outcome.run_id,)).fetchone()
    assert linked == (332, 17)  # every row links to its page: pp. 4-18 and 38-39
    facts = loaded_db.execute(
        "SELECT f.kind, s.sample_code, f.qualifier_printed, d.doc_code, p.page_number, f.check_note FROM facts f "
        "JOIN pages p ON p.id = f.page_id JOIN documents d ON d.id = p.document_id "
        "LEFT JOIN samples s ON s.id = f.sample_id WHERE f.run_id = %s ORDER BY f.id", (outcome.run_id,)).fetchall()
    assert facts == [
        ("sample_type", "220113-I1-HT01", None, "DOC-0077", 3, None),
        ("sample_type", "220113-I1-IT05", None, "DOC-0077", 3, None),
        ("sample_type", "220113-I1-JT02", None, "DOC-0077", 3, None),
        ("qualifier", "220113-I1-IT01", "J", "DOC-0077", 2, None),
        ("qualifier", "220113-I1-IT02", "J", "DOC-0077", 2, None),
    ]
    run = loaded_db.execute("SELECT status, model, requests FROM runs WHERE id = %s", (outcome.run_id,)).fetchone()
    assert run == ("draft", "claude-haiku-5.5", 3)


def test_timeout_keeps_draft_out_of_export(loaded_db: psycopg.Connection) -> None:
    """3. Given a C22A016 draft with rule-read rows, when the model times out, then the run says so, and the draft
    and its source links stay so they can be reopened. Its rows can't be exported: only approved runs are
    (the export itself is checked here once it exists, in slice 3)."""
    model = slow_after(lambda info: [call("read_page", doc_id="DOC-0077", page=1)], seconds=5)
    outcome = prepare(loaded_db, "C22A016", "claude-haiku-5.5", model=model, timeout=1)

    assert outcome.status == "timed_out"
    assert outcome.message == "The model timed out while reading DOC-0077."
    run = loaded_db.execute("SELECT status, approved_at FROM runs WHERE id = %s", (outcome.run_id,)).fetchone()
    assert run == ("timed_out", None)
    kept = loaded_db.execute("SELECT count(*) FROM results r JOIN pages p ON p.id = r.page_id WHERE r.run_id = %s",
                             (outcome.run_id,)).fetchone()
    assert kept == (332,)
