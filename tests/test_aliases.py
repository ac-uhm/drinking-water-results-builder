"""Only source-confirmed aliases affect the Dataset, Review and report queries."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.aliases import ALIASES, CONFIRMED, expand_query, names_for
from app.main import app, connection
from app.rules import cas_is_valid
from tests.test_dataset import approved_run
from tests.test_dataset_page import c22a016_rows


def test_alias_data_uses_only_confirmed_pairs_and_checks_the_rows_cas() -> None:
    assert names_for("total   organic CARBON") == ("TOC",)
    assert names_for("PCE", cas="127-18-4") == ("Tetrachloroethene",)
    assert names_for("PCE", cas="79-01-6") == ()
    assert names_for("benzol") == ()
    chemical = [row for row in ALIASES if row.cas]
    assert chemical and all(cas_is_valid(row.cas) and row.pubchem_cid.isdigit() and row.source for row in chemical)
    assert all(row.source.startswith("DOC-") for row in ALIASES if row.status in CONFIRMED)


def test_search_expands_confirmed_aliases_as_whole_words_in_both_directions() -> None:
    assert expand_query("method blank not analyzed TOC") == ("Total Organic Carbon",)
    assert expand_query("total organic carbon") == ("TOC",)
    assert expand_query("PCE and TCE") == ("Tetrachloroethene", "Trichloroethene")
    assert expand_query("TOC Total Organic Carbon") == ()
    assert expand_query("benzol and 1,1,1-TCE") == ()


def test_dataset_search_returns_the_confirmed_alias_rows(
    loaded_db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch,
) -> None:
    approved_run(loaded_db, {2: "Method used: HACH 10267 → HACH Method 10267"})
    monkeypatch.setitem(app.dependency_overrides, connection, lambda: loaded_db)
    with TestClient(app) as client:
        page = client.get("/dataset?q=PCE").text
    rows = c22a016_rows(page)
    assert len(rows) == 15
    assert all("Tetrachloroethene" in row for row in rows)
    assert 'placeholder="Search analytes or samples"' in page
    assert 'list="row-suggestions"' in page
