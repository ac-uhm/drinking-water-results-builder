"""Rebuild the checked-in aliases from the glossary, C22A016 pages and public PubChem records.

Run as `uv run python -m scripts.load_analyte_aliases GLOSSARY_PIPELINE ARCHIVED_GLOSSARY` with
DATABASE_URL set to a local database with the reports. The loader reads the database and writes the alias CSV.
"""

import argparse
import csv
import json
import os
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from urllib.request import urlopen

import psycopg
from openpyxl import load_workbook

from app.aliases import DATA, Alias, name_key, read_aliases
from app.readers import as_words
from app.readers.philis import read_results
from app.rules import cas_is_valid

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid"
INTERIM = Path("data/02_interim/20260302")
PAGE_PAIRS = (
    (Alias("Total Organic Carbon", "TOC", "confirmed (page)", "DOC-0077 p. 1"), ("DOC-0077", 1)),
    (Alias("Volatile organic compounds", "VOCs", "confirmed (page)", "DOC-0077 p. 1"), ("DOC-0077", 1)),
    (Alias("Tetrachloroethene", "PCE", "confirmed (page)", "DOC-0005 p. 2; DOC-0041 p. 4", "127-18-4", "31373"),
     ("DOC-0005", 2)),
    (Alias("Trichloroethene", "TCE", "confirmed (page)", "DOC-0005 p. 2; DOC-0041 p. 4", "79-01-6", "6575"),
     ("DOC-0005", 2)),
)


@dataclass(frozen=True)
class Entry:
    name: str
    cas: str
    aka: tuple[str, ...]


@dataclass(frozen=True)
class Compound:
    cid: str
    registry_ids: frozenset[str]
    names: frozenset[str]


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def names(cell: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in cell.split("|") if part.strip() not in ("", "NA"))


def workbook_entries(pipeline: Path) -> list[Entry]:
    workbook = load_workbook(pipeline / "data/01_raw/contaminant_glossary.xlsx", read_only=True, data_only=True)
    try:
        rows = iter(workbook["Glossary"].values)
        header = list(next(rows))
        columns = [header.index(key) for key in ("Compound name given in datasets", "CASRN", "a.k.a.s")]
        return [Entry(str(row[columns[0]]).strip(), str(row[columns[1]] or "").strip(),
                      names(str(row[columns[2]] or ""))) for row in rows if row[columns[0]]]
    finally:
        workbook.close()


def verified_glossary(pipeline: Path, archive: Path, lab: dict[str, str]) -> list[tuple[Entry, str]]:
    interim = {name_key(row["name"]): row for row in csv_rows(pipeline / INTERIM / "casrns.csv")}
    keys = {name_key(row["name"]): row for row in csv_rows(pipeline / INTERIM / "inchikeys.csv")}
    corrections = {(name_key(row["name"]), row["wrong_casrn"]): row["correct_casrn"]
                   for row in csv_rows(archive / "casrn_corrections_applied.csv")}
    candidates = []
    for entry in workbook_entries(pipeline):
        name = name_key(entry.name)
        record = interim.get(name, {})
        cid = record.get("cid", "")
        cas = corrections.get((name, entry.cas), entry.cas)
        if cas in lab and cas == record.get("casrn_queried") == keys.get(name, {}).get("casrn_queried") and cid.isdigit():
            candidates.append((Entry(entry.name, cas, entry.aka), cid))
    return candidates


def pubchem_compounds(cids: set[str]) -> dict[str, Compound]:
    path = f"{PUBCHEM}/{','.join(sorted(cids, key=int))}"
    with urlopen(f"{path}/identifiers/JSON?identifier_type=CAS", timeout=30) as response:
        records = json.load(response)["InformationList"]["Information"]
    with urlopen(f"{path}/synonyms/JSON", timeout=30) as response:
        synonyms = json.load(response)["InformationList"]["Information"]
    by_cid = {str(row["CID"]): frozenset(name_key(s) for s in row["Synonym"]) for row in synonyms}
    return {str(row["CID"]): Compound(str(row["CID"]), frozenset(s["Identifier"] for s in row.get("Identifiers", [])),
                                      by_cid.get(str(row["CID"]), frozenset())) for row in records}


def unique_lab_names(conn: psycopg.Connection) -> dict[str, str]:
    result = conn.execute("""
        SELECT p.words FROM pages p JOIN documents d ON d.id = p.document_id
        WHERE d.doc_code = 'DOC-0041' AND p.page_number BETWEEN 4 AND 18 ORDER BY p.page_number
        """).fetchall()
    if len(result) != 15:
        raise ValueError("Load DOC-0041 pp. 4–18 to check the printed CAS numbers.")
    printed: dict[str, set[str]] = defaultdict(set)
    registered: dict[str, set[str]] = defaultdict(set)
    for (words,) in result:
        for row in read_results(as_words(words)):
            cas = row.cas_printed.strip()
            if cas_is_valid(cas):
                printed[cas].add(row.analyte_printed)
                registered[name_key(row.analyte_printed)].add(cas)
    return {cas: analyte for cas, analytes in printed.items() if len(analytes) == 1
            for analyte in analytes if len(registered[name_key(analyte)]) == 1}


def page_pairs(conn: psycopg.Connection, compounds: dict[str, Compound], lab: dict[str, str]) -> list[Alias]:
    pairs = []
    for pair, (doc, number) in PAGE_PAIRS:
        source = conn.execute("""
            SELECT p.text FROM pages p JOIN documents d ON d.id = p.document_id
            WHERE d.doc_code = %s AND p.page_number = %s
            """, (doc, number)).fetchone()
        phrase = name_key(f"{pair.analyte} ({pair.alternate})")
        if source is None or phrase not in name_key(source[0]):
            raise ValueError(f"Cannot verify {phrase} on {doc} p. {number}")
        if pair.cas and not supported_pair(pair, lab, compounds, pair.analyte):
            raise ValueError(f"Cannot verify CAS or PubChem for {phrase}")
        pairs.append(pair)
    return pairs


def supported_pair(pair: Alias, lab: dict[str, str], compounds: dict[str, Compound], pubchem_name: str) -> bool:
    compound = compounds.get(pair.pubchem_cid)
    return (compound is not None and pair.cas in compound.registry_ids
            and name_key(lab.get(pair.cas, "")) == name_key(pair.analyte)
            and name_key(pubchem_name) in compound.names)


def suggested_pairs(entries: list[tuple[Entry, str]], compounds: dict[str, Compound],
                    lab: dict[str, str], pipeline: Path) -> list[Alias]:
    queried = {(name_key(row["name"]), row["casrn_queried"]): names(row["name_akas_queried"])
               for row in csv_rows(pipeline / INTERIM / "name_akas.csv")}
    owners: dict[str, set[str]] = defaultdict(set)
    for entry in workbook_entries(pipeline):
        for word in (entry.name, *entry.aka):
            owners[name_key(word)].add(name_key(entry.name))
    for (name, _), words in queried.items():
        for word in words:
            owners[name_key(word)].add(name)
    candidates = []
    for entry, cid in entries:
        analyte = lab[entry.cas]
        key = name_key(entry.name)
        for word in (entry.name, *entry.aka, *queried.get((key, entry.cas), ())):
            source = "Glossary workbook" if word in (entry.name, *entry.aka) else "Glossary name_akas.csv"
            pair = Alias(analyte, word, "suggested", f"{source}; DOC-0041 p. 4", entry.cas, cid)
            if name_key(word) != name_key(analyte) and owners[name_key(word)] == {key}:
                candidates.append(pair)
    return [pair for pair in candidates if supported_pair(pair, lab, compounds, pair.alternate)]


def rebuild(conn: psycopg.Connection, pipeline: Path, archive: Path, output: Path) -> None:
    lab = unique_lab_names(conn)
    entries = verified_glossary(pipeline, archive, lab)
    compounds = pubchem_compounds({cid for _, cid in entries} | {row.pubchem_cid for row, _ in PAGE_PAIRS if row.cas})
    suggested = suggested_pairs(entries, compounds, lab, pipeline)
    approved = [row for row in read_aliases(output) if row.status == "confirmed (ETC)"] if output.exists() else []
    if any(row.cas and not supported_pair(row, lab, compounds, row.analyte) for row in approved):
        raise ValueError("An ETC confirmation conflicts with the lab or PubChem record.")
    pairs: dict[tuple[str, str], Alias] = {}
    for row in (*approved, *page_pairs(conn, compounds, lab), *suggested):
        pairs.setdefault((name_key(row.analyte), name_key(row.alternate)), row)
    ordered = sorted(pairs.values(), key=lambda row: (name_key(row.analyte), name_key(row.alternate)))
    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, [field.name for field in fields(Alias)], lineterminator="\n")
        writer.writeheader()
        writer.writerows(asdict(row) for row in ordered)
    print(f"{len(ordered)} alias pairs, {len(ordered) - sum(row.status == 'suggested' for row in ordered)} confirmed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pipeline", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=DATA)
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        rebuild(conn, args.pipeline, args.archive, args.output)


if __name__ == "__main__":
    main()
