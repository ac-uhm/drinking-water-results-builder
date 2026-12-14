"""The Dataset and the export (slice 3, D-136 to D-141): what a run's answers do to its rows, the screening-level
comparisons, and the four exported files. A scripted model prepares C22A016; every database test is rolled back."""

import csv
import io
import zipfile
from datetime import UTC, datetime
from decimal import Decimal

import psycopg

from app.dataset import dataset, run_dataset_rows
from app.export import DICTIONARY, RESULT_COLUMNS, build_export
from app.review_items import copy_for_practice
from app.rules import (
    FactRef,
    FixedReading,
    ItemAnswer,
    Level,
    Source,
    bias,
    changes_from_answers,
    compare,
    detected,
    final_qualifier,
    parse_fix,
    qualifier_from_fix,
    read_fixed_value,
    sample_type_code,
)
from db.dataset_queries import dataset_runs
from db.queries import approve_run, item_result_ids, run_items, save_answer
from tests.test_review_items import prepared, user

P3 = Source("DOC-0077", 3)
TRIP = tuple(FactRef("sample_type", s, None, None, None, "Identified as a trip blank sample.", P3)
             for s in ("220113-I1-HT01", "220113-I1-IT05"))
METHOD = (FactRef("method_used", None, "Total Organic Carbon", "HACH 10267", None, "Run by HACH 10267.",
                  Source("DOC-0041", 2)),)
TOC_J = (FactRef("qualifier", "220113-I1-IT01", "Total Organic Carbon", None, "J", "J, reason L.",
                 Source("DOC-0077", 2)),)


# ---------- Rules: what an answer changes (D-136) ----------

def test_a_fix_is_read_back_from_its_saved_lines() -> None:
    saved = "Method used: HACH 10267 → HACH Method 10267\n220113-I1-HT01: Trip blank → Normal"
    assert parse_fix(saved) == {"Method used": "HACH Method 10267", "220113-I1-HT01": "Normal"}
    assert parse_fix(None) == {} and parse_fix("no arrow here") == {}


def test_r04_sample_types_are_stored_as_codes_and_unknown_text_is_kept() -> None:
    assert sample_type_code("Identified as a trip blank sample.") == "trip_blank"
    assert sample_type_code("Field duplicate") == "field_duplicate"
    assert sample_type_code("Equipment blank") == "Equipment blank"
    assert sample_type_code("  ") is None


def test_matches_applies_what_the_item_showed_with_its_page() -> None:
    changes = changes_from_answers([ItemAnswer("fact", "confirm", None, TRIP), ItemAnswer("fact", "confirm", None, METHOD),
                                    ItemAnswer("fact", "confirm", None, TOC_J)])
    assert changes.sample_types["220113-I1-IT05"].value == "trip_blank"
    assert changes.sample_types["220113-I1-IT05"].source == P3
    assert changes.methods["total organic carbon"].value == "HACH 10267"
    assert changes.validator_qualifiers[("220113-I1-IT01", "total organic carbon")].value == "J"
    assert not any(r.fixed for r in changes.sample_types.values())


def test_fix_the_value_applies_the_reviewers_value_and_is_marked_fixed() -> None:
    changes = changes_from_answers([
        ItemAnswer("fact", "correct", "220113-I1-HT01: Trip blank → Normal", TRIP),
        ItemAnswer("fact", "correct", "Method used: HACH 10267 → HACH Method 10267", METHOD),
        ItemAnswer("fact", "correct", "220113-I1-IT01, Total Organic Carbon: 1.88 mg/L, final qualifier J → "
                   "1.88 mg/L, final qualifier UJ", TOC_J),
        ItemAnswer("transcription_check", "correct", "Read by the code: 0.5 → 0.82 µg/L", result_id=7, source=P3),
    ])
    assert (changes.sample_types["220113-I1-HT01"].value, changes.sample_types["220113-I1-HT01"].fixed) == ("normal", True)
    assert changes.sample_types["220113-I1-IT05"].fixed is False  # only the row the reviewer changed
    assert changes.methods["total organic carbon"].value == "HACH Method 10267"
    assert changes.validator_qualifiers[("220113-I1-IT01", "total organic carbon")].value == "UJ"
    assert changes.values[7].value == "0.82 µg/L"


def test_cant_tell_and_unanswered_items_change_nothing() -> None:
    changes = changes_from_answers([ItemAnswer("fact", "cant_tell", None, TRIP), ItemAnswer("fact", None, None, METHOD)])
    assert (changes.sample_types, changes.methods) == ({}, {})


def test_jt01s_type_stays_blank_when_its_item_matches() -> None:
    """D-108: no report states 220113-I1-JT01's type, so Matches leaves it blank; a fix sets the reviewer's type."""
    blank = changes_from_answers([ItemAnswer("unstated_value", "confirm", None, sample_code="220113-I1-JT01",
                                             source=Source("DOC-0041", 3))])
    assert blank.sample_types["220113-I1-JT01"].value is None
    typed = changes_from_answers([ItemAnswer("unstated_value", "correct", "Sample type: Not stated → Trip blank",
                                             sample_code="220113-I1-JT01")])
    assert typed.sample_types["220113-I1-JT01"].value == "trip_blank"


def test_r09_a_fixed_spot_check_is_read_the_way_review_writes_values() -> None:
    assert read_fixed_value("Not detected (U) at 1.00 µg/L") == FixedReading(None, "1.00", "U")
    assert read_fixed_value("0.82 µg/L (J)") == FixedReading(Decimal("0.82"), "0.82", "J")
    assert read_fixed_value("2.28") == FixedReading(Decimal("2.28"), "2.28", None)


def test_qualifier_from_a_fix_reads_the_final_qualifier() -> None:
    assert qualifier_from_fix("1.88 mg/L, final qualifier UJ") == "UJ"
    assert qualifier_from_fix("J-") == "J-"


def test_r06_final_qualifier_and_bias() -> None:
    assert final_qualifier("U", "UJ") == "UJ"
    assert final_qualifier("U", None) == "U"
    assert final_qualifier(None, " ") is None
    assert (bias("J+"), bias("J-"), bias("J−"), bias("J"), bias(None)) == ("high", "low", "low", None, None)


def test_r08_r09_detected() -> None:
    assert detected("U", None) == "no" and detected("UJ", None) == "no"
    assert detected("J", Decimal("1.88")) == "yes" and detected(None, Decimal(2)) == "yes"
    assert detected("R", Decimal(2)) == "rejected"
    assert detected(None, None) == "unknown"


# ---------- Screening levels (R11, R15) ----------

ISP = Level(Decimal(2000), "ppb", "ISP", Source("DOC-0005", 1))
MCL = Level(Decimal(5), "ppb", "MCL", Source("DOC-0005", 1))


def test_r11_toc_in_mg_per_l_is_compared_in_ppb() -> None:
    """D-079: IT02's 2.28 mg/L is 2,280 ppb, above the 2,000 ppb ISP printed in DOC-0005; IT01's 1.88 mg/L is not."""
    assert [c.above for c in compare(Decimal("2.28"), "mg/L", True, None, [ISP])] == [True]
    assert [c.above for c in compare(Decimal("1.88"), "mg/L", True, None, [ISP])] == [False]


def test_r11_a_non_detect_is_never_an_exceedance_and_r15_flags_its_limit() -> None:
    [c] = compare(None, "ug/L", False, Decimal(10), [MCL])
    assert (c.above, c.limit_above) == (False, True)
    [c] = compare(None, "ug/L", False, Decimal("0.5"), [MCL])
    assert (c.above, c.limit_above) == (False, False)


def test_r11_every_level_is_kept() -> None:
    assert len(compare(Decimal(6), "ug/L", True, None, [MCL, Level(Decimal(17), "ppb", "EAL", P3)])) == 2


# ---------- The Dataset from the database ----------

def answer_all(conn: psycopg.Connection, run_id: int, reviewer: int, fixes: dict[int, str] | None = None) -> None:
    for n, item in enumerate(run_items(conn, run_id), start=1):
        fixed = (fixes or {}).get(n)
        save_answer(conn, item.item_id, reviewer, "correct" if fixed else "confirm", fixed, "Checked." if fixed else None)


def approved_run(conn: psycopg.Connection, fixes: dict[int, str] | None = None) -> int:
    outcome = prepared(conn)
    reviewer = user(conn, "tsr", "reviewer")
    answer_all(conn, outcome.run_id, reviewer, fixes)
    approve_run(conn, outcome.run_id, reviewer)
    return outcome.run_id


def without_an_approved_c22a016(conn: psycopg.Connection) -> None:
    """Inside the test's rolled-back transaction, sets any approved C22A016 run back to draft, so a test of a batch
    with no approved run also holds on a database where the reviewer has approved it."""
    conn.execute("UPDATE runs SET status = 'draft', approved_by = NULL, approved_at = NULL WHERE status = 'approved' "
                 "AND batch_id = (SELECT id FROM batches WHERE batch_code = 'C22A016')")


def practice_user(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT id FROM users WHERE role = 'practice' ORDER BY id LIMIT 1").fetchone()
    return int(row[0]) if row else user(conn, "Practice reviewer", "practice")


def test_approval_applies_the_answers_to_c22a016s_rows(loaded_db: psycopg.Connection) -> None:
    run_id = approved_run(loaded_db)
    rows = run_dataset_rows(loaded_db, run_id, "approved")
    assert len(rows) == 332
    toc = [r for r in rows if r.analyte_printed == "Total Organic Carbon"]
    assert {(r.sample_id, r.method, r.method_printed, r.final_qualifier, r.validator_qualifier) for r in toc} == {
        ("220113-I1-IT01", "HACH 10267", "TOC by 415.3", "J", "J"),
        ("220113-I1-IT02", "HACH 10267", "TOC by 415.3", "J", "J")}
    assert all(r.sources["method"] == Source("DOC-0041", 2) for r in toc)
    types = {r.sample_id: r.sample_type for r in rows}
    assert types["220113-I1-HT01"] == types["220113-I1-IT05"] == types["220113-I1-JT02"] == "trip_blank"
    assert types["220113-I1-JT01"] is None  # D-108
    assert types["220113-I1-HT02"] == "normal"
    assert {r.review_status for r in rows} == {"approved"}
    assert all(r.source_url.endswith(f"#page={r.source_page}") for r in rows)
    assert {r.validation_stage for r in rows} == {"Stage 2A"}


def test_a_fixed_method_reaches_the_rows_marked_fixed(loaded_db: psycopg.Connection) -> None:
    run_id = approved_run(loaded_db, {2: "Method used: HACH 10267 → HACH Method 10267"})
    rows = run_dataset_rows(loaded_db, run_id, "approved")
    toc = [r for r in rows if r.analyte_printed == "Total Organic Carbon"]
    assert {(r.method, r.review_status) for r in toc} == {("HACH Method 10267", "fixed")}
    assert all(r.fixed_by == {"method": 2} for r in toc)  # the Dataset links Fixed to item 2's decision
    assert sum(r.review_status == "fixed" for r in rows) == 2


def test_a_fixed_sample_type_and_a_fixed_spot_check_reach_their_rows(loaded_db: psycopg.Connection) -> None:
    """The trip blanks are already stored as trip blanks, so only a fix shows the answer reaching the row."""
    outcome = prepared(loaded_db)
    spot = run_items(loaded_db, outcome.run_id)[4]
    result = item_result_ids(loaded_db, outcome.run_id)[spot.item_id]
    reviewer = user(loaded_db, "tsr", "reviewer")
    answer_all(loaded_db, outcome.run_id, reviewer, {1: "220113-I1-HT01: Trip blank → Normal",
                                                     5: "Read by the code: as read → 0.82 µg/L (J)"})
    approve_run(loaded_db, outcome.run_id, reviewer)
    rows = run_dataset_rows(loaded_db, outcome.run_id, "approved")
    ht01 = [r for r in rows if r.sample_id == "220113-I1-HT01"]
    assert {(r.sample_type, r.review_status) for r in ht01} == {("normal", "fixed")}
    assert all(r.sources["sample_type"] == P3 for r in ht01)
    assert {r.sample_type for r in rows if r.sample_id == "220113-I1-IT05"} == {"trip_blank"}
    checked = loaded_db.execute("SELECT s.sample_code, x.analyte_printed FROM results x JOIN samples s ON s.id = "
                                "x.sample_id WHERE x.id = %s", (result,)).fetchone()
    [row] = [r for r in rows if checked == (r.sample_id, r.analyte_printed)]
    assert (row.value, row.lab_qualifier, row.final_qualifier, row.detected, row.review_status) == (
        Decimal("0.82"), "J", "J", "yes", "fixed")


def test_drafts_show_only_with_reviewed_only_off(loaded_db: psycopg.Connection) -> None:
    """D-138: a batch still waiting for review is left out of the reviewed Dataset and shown, marked, with it off."""
    without_an_approved_c22a016(loaded_db)
    outcome = prepared(loaded_db)
    assert outcome.run_id not in [r.run_id for r in dataset(loaded_db).runs]
    waiting = dataset(loaded_db, reviewed_only=False)
    mine = [r for r in waiting.runs if r.run_id == outcome.run_id]
    assert len(mine) == 1 and mine[0].status == "draft"
    c22 = [r for r in waiting.rows if r.batch_id == "C22A016"]
    assert len(c22) == 332 and {r.review_status for r in c22} == {"waiting"}


def test_an_approved_run_stays_until_a_newer_one_is_approved(loaded_db: psycopg.Connection) -> None:
    first = approved_run(loaded_db)
    prepared(loaded_db, seed=2)  # a re-run: a new draft
    runs = [r for r in dataset_runs(loaded_db) if r.batch_code == "C22A016"]
    assert [(r.run_id, r.status) for r in runs] == [(first, "approved")]


def test_the_practice_preview_uses_the_practice_answers_over_the_real_rows(loaded_db: psycopg.Connection) -> None:
    outcome = prepared(loaded_db)
    copy = copy_for_practice(loaded_db, outcome.run_id)
    answer_all(loaded_db, copy, practice_user(loaded_db), {2: "Method used: HACH 10267 → Practice method"})
    rows = run_dataset_rows(loaded_db, copy, "practice")
    assert len(rows) == 332 and {r.review_status for r in rows} == {"practice"}
    assert {r.method for r in rows if r.analyte_printed == "Total Organic Carbon"} == {"Practice method"}
    real = run_dataset_rows(loaded_db, outcome.run_id, "draft")
    assert {r.method for r in real if r.analyte_printed == "Total Organic Carbon"} == {"TOC by 415.3"}


# ---------- The export (D-139 to D-141) ----------

def files(body: bytes) -> dict[str, list[dict[str, str]]]:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        return {name: list(csv.DictReader(io.StringIO(archive.read(name).decode()))) for name in archive.namelist()}


def test_the_export_has_four_files_with_the_approved_rows_and_who_approved_them(loaded_db: psycopg.Connection) -> None:
    run_id = approved_run(loaded_db)
    levels = {"total organic carbon": [ISP]}
    out = files(build_export(loaded_db, "v3.1", datetime(2026, 12, 14, 20, 0, tzinfo=UTC), levels))
    assert sorted(out) == ["data_dictionary.csv", "level_comparisons.csv", "manifest.csv", "results.csv"]
    mine = [r for r in out["results.csv"] if r["batch_id"] == "C22A016"]
    assert len(mine) == 332
    assert list(mine[0]) == RESULT_COLUMNS
    assert all(r["source_url"].endswith("#page=" + r["source_page"]) for r in mine)
    it02 = next(r for r in mine if r["sample_id"] == "220113-I1-IT02" and r["analyte"] == "Total Organic Carbon")
    assert (it02["value"], it02["unit"], it02["final_qualifier"], it02["exceeds_any_level"]) == ("2.28", "mg/L", "J", "yes")
    assert it02["category"] == "Total organic carbon"  # D-152
    assert next(r for r in mine if r["sample_id"] == "220113-I1-HT02")["exceeds_any_level"] == ""  # no level loaded
    comparisons = [c for c in out["level_comparisons.csv"] if c["batch_id"] == "C22A016"]
    assert len(comparisons) == 2 and {c["level_basis"] for c in comparisons} == {"ISP"}
    [manifest] = [m for m in out["manifest.csv"] if m["batch_id"] == "C22A016"]
    assert (manifest["reviewed_by"], manifest["decision_count"], manifest["rulebook_version"], manifest["row_count"]) == (
        "TSR", "9", "v3.1", "332")
    assert manifest["prices_as_of"] == "2026-12-11" and manifest["exported_at"] == "2026-12-14T10:00:00-10:00"
    assert run_id in [r.run_id for r in dataset_runs(loaded_db)]
    assert {d["column_name"] for d in out["data_dictionary.csv"]} == set(RESULT_COLUMNS) == {d[0] for d in DICTIONARY}


def test_a_draft_is_never_exported(loaded_db: psycopg.Connection) -> None:
    without_an_approved_c22a016(loaded_db)
    prepared(loaded_db)
    out = files(build_export(loaded_db, "v3.1", datetime.now(UTC)))
    assert [r for r in out["results.csv"] if r["batch_id"] == "C22A016"] == []
    assert {r["review_status"] for r in out["results.csv"]} <= {"approved", "fixed"}
