"""The header of the Navy's Zone I1 results table (DOC-0005): which sample was taken at which place.

Each page has one column per sample, under rows labelled "Location ID:", "Field Sample ID:",
"Sample Date:" and "Sample Type:". A location ID is printed once, centred over the columns of all
the samples taken there, so the columns are split among the locations, left to right, so that each
location's ID sits at the centre of its columns. The date row has one date in every column, so it
fixes where the columns are.

Cells are read as printed. A sample ID that wraps onto a second line is joined; one that runs across
two columns can't be placed and is left empty.
"""

import re
from dataclasses import dataclass
from itertools import pairwise

from app.readers import LayoutError, Word, centre

DATA_STARTS_AT_X = 500  # the row labels end at about x = 495 on every page
LOCATION_ID = re.compile(r"I1-[A-Z]+[0-9]+[A-Z]?")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TOLERANCE = 3.0  # points between a location ID's centre and the centre of its columns


@dataclass(frozen=True)
class SampleColumn:
    column: int  # 1-based, left to right
    location_code: str
    sample_code: str | None  # None when the printed ID couldn't be placed in one column
    date_printed: str
    type_printed: str


def _label_y(words: list[Word], first: str, last: str, after: float = 0.0) -> float:
    """The top of a row label such as "Sample" ... "Date:", found as two words on one line left of the data."""
    for word in words:
        if (word[4] == first and word[0] < DATA_STARTS_AT_X and word[1] > after
                and any(other[4] == last and abs(other[1] - word[1]) < 2 and other[0] > word[0] for other in words)):
            return word[1]
    raise LayoutError(f'no "{first} ... {last}" row label')


def _in_band(words: list[Word], top: float, bottom: float) -> list[Word]:
    return [w for w in words if w[0] >= DATA_STARTS_AT_X and top - 2 <= w[1] < bottom - 2]


def split_columns(column_centres: list[float], location_centres: list[float]) -> list[list[int]]:
    """Contiguous groups of column indexes, one per location, each centred under its location ID."""
    groups: list[list[int]] = []
    start = 0
    for number, target in enumerate(location_centres):
        locations_left = len(location_centres) - number - 1
        for end in range(start + 1, len(column_centres) - locations_left + 1):
            mean = sum(column_centres[start:end]) / (end - start)
            if abs(mean - target) <= TOLERANCE:
                groups.append(list(range(start, end)))
                start = end
                break
        else:
            raise LayoutError(f"no run of columns is centred under the location ID at x = {target:.1f}")
    if start != len(column_centres):
        raise LayoutError("some columns have no location ID above them")
    return groups


def _cell(words: list[Word], at: float, half_width: float, joiner: str) -> str:
    """The words lying wholly inside one column, in reading order. A word that runs into the next column is left out."""
    inside = sorted((w for w in words if w[0] >= at - half_width - 1 and w[2] <= at + half_width + 1),
                    key=lambda w: (round(w[1]), w[0]))
    return joiner.join(w[4] for w in inside)


def read_sample_columns(words: list[Word]) -> list[SampleColumn]:
    """Every sample column on one page of the table."""
    location_y = _label_y(words, "Location", "ID:")
    id_y = _label_y(words, "Field", "ID:", after=location_y)
    date_y = _label_y(words, "Sample", "Date:", after=id_y)
    type_y = _label_y(words, "Sample", "Type:", after=date_y)
    end_y = _label_y(words, "DOH", "Project", after=type_y)

    dates = sorted((w for w in _in_band(words, date_y, date_y + 4) if DATE.fullmatch(w[4])), key=lambda w: w[0])
    locations = sorted((w for w in _in_band(words, location_y, location_y + 4) if LOCATION_ID.fullmatch(w[4])),
                       key=lambda w: w[0])
    if not dates or not locations:
        raise LayoutError("no sample dates or no location IDs in the header")
    centres = [centre(w) for w in dates]
    half_width = min((b - a for a, b in pairwise(centres)), default=86.0) / 2
    groups = split_columns(centres, [centre(w) for w in locations])

    id_words = _in_band(words, id_y, date_y)
    type_words = _in_band(words, type_y, end_y)
    columns = []
    for location, group in zip(locations, groups):
        for index in group:
            sample = _cell(id_words, centres[index], half_width, "")
            columns.append(SampleColumn(
                column=index + 1, location_code=location[4], sample_code=sample or None,
                date_printed=dates[index][4], type_printed=_cell(type_words, centres[index], half_width, " ")))
    return columns
