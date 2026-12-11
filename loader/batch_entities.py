"""The analytes and samples a read batch needs before it can be prepared, added as the owner role.

Analytes take the lab's printed name as their standard name and the printed CAS number once it passes its
check digit (D-109); no glossary is used. A sample the lab report lists but no other loaded page places gets
no type (D-108) and the status not_in_navy_results_table (R13). A sample's collection date is the lab
report's "Sampled:" date (D-105), set only where none is stored.
"""

import psycopg

from app.batch_rows import READ_COPY, collected_on, read_batch_rows
from app.rules import cas_is_valid


def upsert_analyte(conn: psycopg.Connection, name: str, cas_printed: str) -> None:
    cas = cas_printed.strip() if cas_is_valid(cas_printed) else None
    conn.execute(
        """
        INSERT INTO analytes (standard_name, cas_number) VALUES (%s, %s)
        ON CONFLICT (standard_name) DO UPDATE SET cas_number = coalesce(analytes.cas_number, EXCLUDED.cas_number)
        """,
        (name, cas),
    )
    conn.execute(
        "INSERT INTO analyte_aliases (analyte_id, alias) SELECT id, %s FROM analytes WHERE standard_name = %s "
        "ON CONFLICT (alias) DO NOTHING", (name, name))


def upsert_sample(conn: psycopg.Connection, code: str, sampled_printed: str) -> None:
    conn.execute(
        """
        INSERT INTO samples (sample_code, sample_type, collected_on, location_status)
        VALUES (%s, NULL, %s, 'not_in_navy_results_table')
        ON CONFLICT (sample_code) DO UPDATE SET collected_on = coalesce(samples.collected_on, EXCLUDED.collected_on)
        """,
        (code, collected_on(sampled_printed)),
    )


def load_batch_entities(conn: psycopg.Connection) -> str:
    lines = []
    for batch_code in READ_COPY:
        with conn.transaction():
            rows = read_batch_rows(conn, batch_code)
            for batch_row in rows:
                upsert_analyte(conn, batch_row.row.analyte_printed, batch_row.row.cas_printed)
            samples = {r.row.sample_code: r.row.sampled_printed for r in rows}
            for code, sampled in samples.items():
                upsert_sample(conn, code, sampled)
        lines.append(f"{batch_code}: {len(rows)} rows read; "
                     f"{len({r.row.analyte_printed for r in rows})} analytes and {len(samples)} samples in place")
    return "\n".join(lines)
