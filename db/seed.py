"""Load a small, real slice of sample rows into an empty database. Stops if rows already exist.

Every value comes from a public report page checked as an image on 2026-12-08, and each
row names its page. Page text here is a short verbatim excerpt; the document loader
replaces it with the full page text later. The run is labelled as sample data and is
not an agent run: delete it (its results, steps, facts and review items go with it)
before the demo.

Left empty on purpose: passages (they need real embeddings, from the document loader)
and screening_levels (their pages are not yet checked as images).

Run once on an empty database: uv run python db/seed.py
"""

import os
import sys

import psycopg
from dotenv import load_dotenv

load_dotenv()

DOCUMENTS = [
    ("DOC-0041", "Laboratory Report, SDG C22A016, Level 2, Revision 2", 2956),
    ("DOC-0077", "Data Validation Report, Level S2AVEM, SDG C22A016", 2992),
    ("DOC-0111", "Zone I1 - Data Review Report - SDG C22A016", 3026),
    ("DOC-0128", "DVC_Stage 2A_JBPHH_981907_final", 6420),
]
LIBRARY = "https://jbphh-safewaters.org/public/library/StreamResource.axd?DSN=PUB&Mode=FileImage_Inline&ID="

# (document, page number, verbatim excerpt)
PAGES = [
    ("DOC-0077", 1,
     ("No qualification of data was required for VOCs in laboratory groups C22A016.\n"
     "A method blank was not prepped and analyzed with the batch for TOC samples, results were flagged J.")),
    ("DOC-0077", 2,
     ("C22A016 220113-I1-IT01 C22A016-06 415.3 Total Organic Carbon 1.88 mg/L 1.88 J L\n"
     "C22A016 220113-I1-IT02 C22A016-07 415.3 Total Organic Carbon 2.28 mg/L 2.28 J L")),
    ("DOC-0077", 3,
     "Samples: 220113-I1-HT01, 220113-I1-IT05, and 220113-I1-JT02 are identified as trip blank samples."),
    ("DOC-0111", 1,
     ("The review of the data validation report (DVR) and laboratory data package indicates that the data "
     "belong in category 1. There are no issues with the data package/DVR and the results should be "
     "accepted as qualified in the DVR.")),
    ("DOC-0128", 5,
     ("J - The analyte was either detected at or greater than the MDL and less than the MRL, or did not "
     "meet any one of the required QC criteria.")),
]


def insert_id(conn: psycopg.Connection, sql: str, values: tuple[object, ...]) -> int:
    """Run an INSERT ... RETURNING id and return the new id."""
    row = conn.execute(sql, values).fetchone()
    assert row is not None
    return int(row[0])


def load_sources(conn: psycopg.Connection) -> dict[str, int]:
    """Documents, their excerpt pages, batches and links. Returns ids by name."""
    ids: dict[str, int] = {}
    for code, title, library_id in DOCUMENTS:
        ids[code] = insert_id(conn, "INSERT INTO documents (doc_code, title, url) VALUES (%s, %s, %s) RETURNING id",
                              (code, title, f"{LIBRARY}{library_id}"))
    for code, number, text in PAGES:
        ids[f"{code} p{number}"] = insert_id(
            conn, "INSERT INTO pages (document_id, page_number, text) VALUES (%s, %s, %s) RETURNING id",
            (ids[code], number, text))
    ids["C22A016"] = insert_id(
        conn, "INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES (%s, %s, %s, %s) RETURNING id",
        ("C22A016", "EPA PHILIS mobile laboratory", "Navy", 4))
    # A DOH batch with no runs yet (DOC-0128 p. 1).
    ids["981907"] = insert_id(
        conn, "INSERT INTO batches (batch_code, lab, agency, flushing_stage) VALUES (%s, %s, %s, %s) RETURNING id",
        ("981907", "Eurofins Eaton Analytical, LLC and ASSET Laboratories", "DOH", 4))
    links = [("C22A016", "DOC-0041", "lab_report"), ("C22A016", "DOC-0077", "validation_report"),
             ("C22A016", "DOC-0111", "review_report"), ("981907", "DOC-0128", "validation_report")]
    for batch, doc, role in links:
        conn.execute("INSERT INTO batch_documents (batch_id, document_id, role) VALUES (%s, %s, %s)",
                     (ids[batch], ids[doc], role))
    return ids


def load_places_and_samples(conn: psycopg.Connection, ids: dict[str, int]) -> None:
    """The DOH intersection placed by hand, and the samples (DOC-0077 pp. 1 and 3; DOC-0126 p. 2)."""
    ids["Icarus Way"] = insert_id(
        conn,
        "INSERT INTO locations (location_code, address, latitude, longitude, location_type, coordinate_source) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        ("DOH-ICARUS-WAY-FORWARD-AVE", "Icarus Way and Forward Ave", 21.369109710004892, -157.90628016873026,
         "street_intersection", "manual_marker"))
    pending = "Location not loaded yet: it comes from the Navy results table (DOC-0005) in the document load."
    samples = [
        ("220113-I1-IT01", None, "normal", "2022-01-13", "other", pending),
        ("220113-I1-IT02", None, "normal", "2022-01-13", "other", pending),
        ("220113-I1-HT01", None, "trip_blank", "2022-01-13", "not_applicable_trip_blank", None),
        ("220113-I1-IT05", None, "trip_blank", "2022-01-13", "not_applicable_trip_blank", None),
        ("220113-I1-JT02", None, "trip_blank", "2022-01-13", "not_applicable_trip_blank", None),
        ("011822-48-04", ids["Icarus Way"], "normal", "2022-01-18", "approximate_intersection", None),
    ]
    for code, location, sample_type, collected, status, note in samples:
        ids[code] = insert_id(
            conn,
            "INSERT INTO samples (sample_code, location_id, sample_type, collected_on, location_status, location_note) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (code, location, sample_type, collected, status, note))


def load_reference(conn: psycopg.Connection, ids: dict[str, int]) -> None:
    """Analytes with their printed names, and one printed qualifier definition (R8)."""
    ids["TOC"] = insert_id(conn, "INSERT INTO analytes (standard_name) VALUES (%s) RETURNING id",
                           ("Total Organic Carbon",))
    # An analyte with no results yet.
    ids["Naphthalene"] = insert_id(conn, "INSERT INTO analytes (standard_name, cas_number) VALUES (%s, %s) RETURNING id",
                                   ("Naphthalene", "91-20-3"))
    for analyte, alias in [("TOC", "Total Organic Carbon"), ("TOC", "TOC"), ("Naphthalene", "Naphthalene")]:
        conn.execute("INSERT INTO analyte_aliases (analyte_id, alias) VALUES (%s, %s)", (ids[analyte], alias))
    conn.execute("INSERT INTO qualifier_definitions (page_id, code, meaning) VALUES (%s, %s, %s)",
                 (ids["DOC-0128 p5"], "J",
                  ("The analyte was either detected at or greater than the MDL and less than the MRL, or did not "
                  "meet any one of the required QC criteria.")))


def load_run(conn: psycopg.Connection, ids: dict[str, int]) -> None:
    """One sample run of C22A016 with results, steps, facts, review items and one decision."""
    reviewer = insert_id(conn, "INSERT INTO users (name, role) VALUES (%s, %s) RETURNING id",
                         ("Sample reviewer", "reviewer"))
    insert_id(conn, "INSERT INTO users (name, role) VALUES (%s, %s) RETURNING id", ("Sample maintainer", "maintainer"))
    run = insert_id(conn, "INSERT INTO runs (batch_id, model) VALUES (%s, %s) RETURNING id",
                    (ids["C22A016"], "sample data (no model call)"))
    result_ids = {}
    for sample, value in [("220113-I1-IT01", 1.88), ("220113-I1-IT02", 2.28)]:
        result_ids[sample] = insert_id(
            conn,
            "INSERT INTO results (run_id, sample_id, analyte_id, page_id, analyte_printed, method_printed, value, unit, "
            "validator_qualifier, final_qualifier) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (run, ids[sample], ids["TOC"], ids["DOC-0077 p2"], "Total Organic Carbon", "415.3", value, "mg/L", "J", "J"))
    steps = [(1, "list_batch_documents", None, "3 documents: DOC-0041, DOC-0077, DOC-0111"),
             (2, "read_page", "DOC-0077 p1", "TOC results flagged J: no method blank with the TOC batch"),
             (3, "read_page", "DOC-0077 p2", "220113-I1-IT01 and IT02: Total Organic Carbon, final J, reason L"),
             (4, "read_page", "DOC-0077 p3", "Trip blanks: 220113-I1-HT01, IT05 and JT02")]
    for number, tool, page, summary in steps:
        conn.execute("INSERT INTO run_steps (run_id, step_number, tool_name, page_id, summary) VALUES (%s, %s, %s, %s, %s)",
                     (run, number, tool, ids[page] if page else None, summary))
    trip_fact = insert_id(
        conn, "INSERT INTO facts (run_id, page_id, sample_id, kind, reason) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (run, ids["DOC-0077 p3"], ids["220113-I1-HT01"], "sample_type", "Identified as a trip blank sample."))
    toc_fact = insert_id(
        conn,
        "INSERT INTO facts (run_id, page_id, sample_id, kind, analyte_printed, method_printed, value_printed, "
        "qualifier_printed, reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (run, ids["DOC-0077 p2"], ids["220113-I1-IT01"], "qualifier", "Total Organic Carbon", "415.3", "1.88", "J",
         ("A method blank was not prepped and analyzed with the batch for TOC samples, results were flagged J "
         "(reason code L).")))
    confirmed = insert_id(
        conn, "INSERT INTO review_items (run_id, kind, page_id, description) VALUES (%s, %s, %s, %s) RETURNING id",
        (run, "fact", ids["DOC-0077 p3"], "220113-I1-HT01 is a trip blank"))
    toc_item = insert_id(
        conn, "INSERT INTO review_items (run_id, kind, page_id, description) VALUES (%s, %s, %s, %s) RETURNING id",
        (run, "fact", ids["DOC-0077 p2"], "Validator's J on Total Organic Carbon in 220113-I1-IT01"))
    for item, fact in [(confirmed, trip_fact), (toc_item, toc_fact)]:
        conn.execute("INSERT INTO review_item_facts (review_item_id, fact_id) VALUES (%s, %s)", (item, fact))
    conn.execute("INSERT INTO review_items (run_id, kind, result_id, page_id, description) VALUES (%s, %s, %s, %s, %s)",
                 (run, "transcription_check", result_ids["220113-I1-IT02"], ids["DOC-0077 p2"],
                  "Check that 220113-I1-IT02's Total Organic Carbon was read as 2.28 mg/L"))
    conn.execute("INSERT INTO decisions (review_item_id, decided_by, choice, note) VALUES (%s, %s, %s, %s)",
                 (confirmed, reviewer, "confirm", "Matches the validator's list of trip blanks on p. 3."))


with psycopg.connect(os.environ["DATABASE_URL"]) as conn:  # one transaction: all or nothing
    first = conn.execute("SELECT count(*) FROM documents").fetchone()
    if first is not None and first[0] > 0:
        sys.exit("documents already has rows, so nothing was changed.")
    ids = load_sources(conn)
    load_places_and_samples(conn, ids)
    load_reference(conn, ids)
    load_run(conn, ids)
print("Sample rows loaded.")
