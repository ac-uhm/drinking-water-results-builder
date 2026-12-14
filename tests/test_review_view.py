"""How Review finds and numbers its boxes, settles the TOC flag and writes spot checks (D-154, D-162). Plain
Python on stored words shaped like PyMuPDF's: x0, y0, x1, y1, text, block, line, word number."""

from decimal import Decimal

from app.review_view import (
    SAME_NAMES,
    Box,
    box_rows,
    boxes_for_terms,
    code_form,
    passage_boxes,
    plain_flag,
    printed_form,
    sentence_box,
)
from db.queries import RunFact, StoredPage


def page(*lines: tuple[int, int, float, str] | tuple[int, int, float, str, float], width: float = 612,
         height: float = 792) -> StoredPage:
    """A page of lines, each (block, line, top, text) and optionally its left edge, its words 40 points apart."""
    words: list[list[object]] = []
    for block, line, top, text, *left in lines:
        x = left[0] if left else 60
        for n, word in enumerate(text.split()):
            words.append([x + 40 * n, top, x + 35 + 40 * n, top + 8, word, block, line, n])
    return StoredPage(1, width, height, True, words, True)


# DOC-0077 p. 3's comment cell, where 220113-I1-IT05 is split over two printed lines.
COMMENT = page((8, 0, 349, "Were trip blanks present in all coolers containing"),
               (9, 0, 349, "Samples: 220113-I1-HT01, 220113-I1-"),
               (9, 1, 358, "IT05, and 220113-I1-JT02 are identified"),
               (9, 2, 366, "as trip blank samples."))
TRIP = ["220113-I1-HT01", "220113-I1-IT05", "220113-I1-JT02"]
TRIP_ROWS = [(sample, "Trip blank") for sample in TRIP]


def test_a_sample_id_split_over_two_lines_keeps_its_number_on_both_pieces() -> None:
    """APC's note on item 1: IT05's box, split over two lines, carries number 2 on each piece."""
    boxes = boxes_for_terms(COMMENT, TRIP)
    assert [box.terms for box in boxes] == [("220113-I1-HT01", "220113-I1-IT05"), ("220113-I1-IT05", "220113-I1-JT02")]
    assert box_rows(TRIP_ROWS, boxes, False) == [[1, 2], [2, 3]]
    assert boxes_for_terms(COMMENT, ["220113-I1-HT01"])[0].terms == ("220113-I1-HT01",)  # no false joins


def test_a_whole_table_row_is_boxed_for_a_qualifier_not_only_its_sample_id() -> None:
    """APC's note on item 3: DOC-0077 p. 2's table cells are separate lines to the PDF; the box spans the row."""
    table = page((10, 2, 162, "220113-I1-IT01", 140), (10, 6, 162, "1.88", 408), (11, 2, 162, "J", 514),
                 (11, 3, 162, "L", 544), (12, 0, 172, "220113-I1-IT02", 140))
    only_id, whole = boxes_for_terms(table, ["220113-I1-IT01"]), boxes_for_terms(table, ["220113-I1-IT01"], True)
    assert len(only_id) == len(whole) == 1 and whole[0].w > only_id[0].w and whole[0].y == only_id[0].y


def test_the_paragraph_naming_both_methods_gets_one_box_and_the_method_used_number() -> None:
    """APC's note on item 2: DOC-0041 p. 2's heading and paragraph, not every line naming HACH."""
    narrative = page((3, 0, 87, "TOC EPA 415.3 COMPARISON TO HACH METHOD 10267"),
                     (4, 0, 113, "Please note ... EPA 415.3 or 415.3M for TOC analyses, the"),
                     (4, 1, 127, "samples were analyzed by HACH Method 10267. The HACH method"),
                     (5, 0, 166, "The HACH Method spectrophotometer has the calibration curve"),
                     (6, 0, 275, "CSS PHILIS performs the HACH Method 10267 exactly as it is written."))
    boxes = passage_boxes(narrative, [["415.3"], ["10267"]], (2,))
    assert len(boxes) == 1 and boxes[0].rows == (2,)
    assert boxes[0].y < 87 / 792 * 100 and boxes[0].y + boxes[0].h < 166 / 792 * 100  # heading to paragraph only
    assert passage_boxes(narrative, [["415.3"], []], (2,)) == []


def test_the_validators_sentence_is_found_and_boxed_from_its_start() -> None:
    """APC's note on item 3: DOC-0077 p. 1's sentence on why the TOC results were flagged J."""
    memo = page((25, 17, 724, ""), (25, 18, 725, ("A method blank was not prepped ... TOC samples, results were "
                                                       "flagged J.")))
    found = sentence_box(memo, "flagged J", ["Total Organic Carbon", "TOC"])
    assert found is not None and found[1].startswith("A method blank") and found[1].endswith("flagged J.")
    assert sentence_box(memo, "flagged J", ["Benzene"]) is None  # a sentence about another analyte isn't used


def fact(analyte: str) -> RunFact:
    return RunFact(1, "method_used", None, "The TOC was run by HACH 10267.",
                   "the analyte printed in this fact is not on DOC-0041:p2", "DOC-0041", 2, analyte, "HACH 10267",
                   None, None)


def test_a_name_pair_the_reports_print_settles_the_not_printed_flag_at_read_time() -> None:
    """D-162: Total Organic Carbon on a page that prints TOC is no longer flagged; anything else still is."""
    assert SAME_NAMES["Total Organic Carbon"] == "TOC"
    prints_toc = page((3, 0, 87, "TOC EPA 415.3 COMPARISON TO HACH METHOD 10267"))
    assert plain_flag(fact("Total Organic Carbon"), "lab report", prints_toc) is None
    no_toc = page((3, 0, 87, "EPA 415.3 COMPARISON TO HACH METHOD 10267"))
    assert plain_flag(fact("Total Organic Carbon"), "lab report", no_toc) is not None
    flagged = plain_flag(fact("Benzene"), "lab report", prints_toc)
    assert flagged is not None and flagged.title == "Not printed on the page" and "“Benzene”" in flagged.text


def test_a_spot_check_shows_the_page_as_printed_and_the_codes_reading_in_one_form() -> None:
    """APC's notes on items 5 and 9: the unit as printed, the Q column, "no qualifier" when it is blank."""
    assert printed_form("2.00", "ug/L", "U") == "2.00 ug/L, Q: U"
    assert printed_form("1.88", "mg/L", "") == "1.88 mg/L, no qualifier"
    assert code_form("2.00", "ug/L", "U") == "Not detected at 2.00 µg/L (U)"
    assert code_form("1.88", "mg/L", " ") == "Detected at 1.88 mg/L (no qualifier)"


def test_a_fix_that_starts_from_the_codes_reading_keeps_its_qualifier_in_the_dataset() -> None:
    """A reviewer fixes a spot check by editing the code's reading; only the number changes, and app/rules.py must
    still read a non-detect as U and a J as J, or a fix would turn a non-detect into a detect at its limit."""
    from app.rules import FixedReading, read_fixed_value

    assert read_fixed_value(code_form("2.50", "ug/L", "U")) == FixedReading(None, "2.50", "U")
    assert read_fixed_value(code_form("2.50", "ug/L", "UJ")) == FixedReading(None, "2.50", "UJ")
    assert read_fixed_value(code_form("1.95", "mg/L", "J")) == FixedReading(Decimal("1.95"), "1.95", "J")
    assert read_fixed_value(code_form("1.95", "mg/L", "")) == FixedReading(Decimal("1.95"), "1.95", None)


def test_a_box_made_for_rows_keeps_them_and_a_spot_checks_boxes_are_row_1() -> None:
    rows = [("Method as printed", "TOC by 415.3"), ("Method used", "HACH 10267"),
            ("Applies to", "220113-I1-IT01 and 220113-I1-IT02")]
    boxes = [Box(0, 0, 1, 1, rows=(2,)), Box(0, 2, 1, 1, ("220113-I1-IT01", "TOC by 415.3")), Box(0, 4, 1, 1, ("x",))]
    assert box_rows(rows, boxes, False) == [[2], [1, 3], []]
    assert box_rows(rows[:1], [Box(0, 0, 1, 1, ("HT02",)), Box(0, 1, 1, 1)], True) == [[1], [1]]
