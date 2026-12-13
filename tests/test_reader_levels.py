"""The DOC-0005 screening-level reader (D-140), on the stored text of DOC-0005 pp. 1 and 2."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.readers import LayoutError
from app.readers.levels import PrintedLevel, read_levels

FIXTURES = Path(__file__).parent / "fixtures"


def text(page: int) -> str:
    return (FIXTURES / f"doc_0005_p{page}_text.txt").read_text(encoding="utf-8")


def test_p1_prints_toc_at_2000_ppb_isp_and_the_metals_at_their_mcls() -> None:
    levels = {level.analyte_printed: level for level in read_levels(text(1))}
    assert levels["Total Organic Carbon"] == PrintedLevel("Total Organic Carbon", Decimal(2000), "ISP")
    assert levels["Lead"] == PrintedLevel("Lead", Decimal(15), "MCL")
    assert levels["Benzo(a)pyrene"].value == Decimal("0.2")
    assert levels["Naphthalene"] == PrintedLevel("Naphthalene", Decimal(17), "EAL")
    assert levels["Hexachlorobenzene"] == PrintedLevel("Hexachlorobenzene", None, None)  # printed "--"
    assert levels["1,1,2-Trichloroethane"].value == Decimal(5)


def test_p2_reads_every_voc_row_and_no_result_cell() -> None:
    levels = read_levels(text(2))
    names = [level.analyte_printed for level in levels]
    assert names[0] == "1,1-Dichloroethene" and names[-1] == "Xylenes, Total"
    assert len(names) == 22
    assert {level.basis for level in levels} == {"MCL", None}
    assert next(lv for lv in levels if lv.analyte_printed == "Tetrachloroethene (PCE)").value == Decimal(5)
    assert all(lv.unit == "ppb" for lv in levels)


def test_a_page_without_the_level_columns_is_not_read() -> None:
    with pytest.raises(LayoutError):
        read_levels("Results\nBenzene\n5\nMCL\n")
