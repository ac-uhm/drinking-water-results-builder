"""Rule-based readers: each reads one printed layout from a page's stored word positions.

A reader never guesses. When a page doesn't fit its layout it raises LayoutError, and when one
cell can't be read the cell stays empty so the app can show it as not read.
"""

from typing import Any

# One stored word: x0, y0, x1, y1 in PDF points from the top left, the word, and its block and line numbers.
Word = tuple[float, float, float, float, str, int, int]


class LayoutError(ValueError):
    """The page does not have the layout the reader expects."""


def as_words(stored: list[list[Any]]) -> list[Word]:
    """Words as the database returns them (JSON arrays) to typed tuples."""
    return [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]), int(w[5]), int(w[6])) for w in stored]


def centre(word: Word) -> float:
    return (word[0] + word[2]) / 2
