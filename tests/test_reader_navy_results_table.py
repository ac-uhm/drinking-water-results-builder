"""The DOC-0005 header reader, on word positions saved from DOC-0005 pp. 1, 3 and 8 (the rows above y = 380)."""

import json
from pathlib import Path

import pytest

from app.readers import LayoutError, Word, as_words
from app.readers.navy_results_table import (
    SampleColumn,
    read_sample_columns,
    split_columns,
)

FIXTURES = Path(__file__).parent / "fixtures"


def header(page: int) -> list[Word]:
    return as_words(json.loads((FIXTURES / f"doc_0005_p{page}_header_words.json").read_text(encoding="utf-8")))


def placed(columns: list[SampleColumn]) -> list[tuple[str | None, str]]:
    return [(column.sample_code, column.location_code) for column in columns]


def test_p1_one_location_over_two_samples_and_the_72_hour_samples() -> None:
    columns = read_sample_columns(header(1))
    assert placed(columns) == [
        ("220113-I1-IT02", "I1-BUTT1502"),
        ("220113-I1-JT07", "I1-CONI1749"), ("220114-I1-HT04", "I1-CONI1749"),
        ("220113-I1-FT03", "I1-COWS1614"), ("220115-I1-ET03", "I1-COWS1614"),
        ("220115-I1-ET04", "I1-COWS1616"),
        ("220113-I1-IT01", "I1-COWS1628"),
        ("220113-I1-JT03", "I1-COWS1632"),
    ]
    assert [column.type_printed for column in columns][4:6] == ["N (72 Hour Stagnation)"] * 2
    assert columns[0].date_printed == "2022-01-13"


def test_p8_a_field_duplicate_and_one_location_over_three_samples() -> None:
    columns = read_sample_columns(header(8))
    assert placed(columns) == [
        ("220113-I1-HT03", "I1-MADR1832"),
        ("220113-I1-HT02", "I1-MADR1839"),
        ("220113-I1-HT04", "I1-PAPA1809"), ("220113-I1-HT05", "I1-PAPA1809"),
        ("220112-I1-BT01", "I1-TAMP1558"), ("220114-I1-JT02", "I1-TAMP1558"), ("220114-I1-JT03", "I1-TAMP1558"),
        ("220113-I1-IT04", "I1-TAMP1612"),
    ]
    assert columns[3].type_printed.startswith("FD")


def test_p3_a_wrapped_id_is_joined_and_an_id_across_two_columns_is_left_empty() -> None:
    columns = read_sample_columns(header(3))
    assert placed(columns) == [
        ("220114-I1-HT03", "I1-EAGL1308"),
        ("220118-I1-WT07", "I1-FH1324"),
        ("220113-I1-IT03", "I1-HOPS1202"),
        # The same sample is printed again under the hydrant's other location ID.
        ("220118-I1-WT07", "I1-HYD1324A"),
        ("I1-DWS-I1-1324-122821-A", "I1-HYD1324A"),
        (None, "I1-HYD1324A"),
        (None, "I1-HYD1324A"),
        ("220114-I1-JT01", "I1-ICAR1217"),
    ]
    # Printed as 2021, though the sample IDs say December 2021: kept as printed.
    assert columns[4].date_printed == "2021-01-28"


def test_columns_are_split_left_to_right_around_each_location_centre() -> None:
    assert split_columns([10, 20, 30, 40], [10, 25, 40]) == [[0], [1, 2], [3]]
    assert split_columns([10, 20, 30, 40, 50], [10, 30, 50]) == [[0], [1, 2, 3], [4]]


def test_a_location_with_no_columns_centred_under_it_is_a_layout_error() -> None:
    with pytest.raises(LayoutError):
        split_columns([10, 20, 30], [10, 40])
    with pytest.raises(LayoutError):  # a column left over after the last location
        split_columns([10, 20, 30], [10, 20])
    with pytest.raises(LayoutError):
        read_sample_columns([])
