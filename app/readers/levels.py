"""The screening levels DOC-0005 prints beside each analyte (D-140): "DOH Project Screening Level" and its "Basis".

Reads the page's stored text, where each analyte's row starts with three lines: the analyte, its level (or "--") and
its basis (MCL, EAL or ISP, or "--"), followed by that row's results. The page states its unit once, in its notes
("All Results shown in Parts per Billion (ppb)"). A page without that note or that header is not this layout.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.readers import LayoutError

BASES = ("MCL", "EAL", "ISP")
UNIT_NOTE = "All Results shown in Parts per Billion (ppb)"
HEADER = "Basis of Project"
NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class PrintedLevel:
    analyte_printed: str
    value: Decimal | None  # None where the page prints "--": no level for that analyte
    basis: str | None
    unit: str = "ppb"


def _is_row_start(lines: list[str], i: int) -> bool:
    level, basis = lines[i + 1], lines[i + 2]
    name = lines[i]
    # A result cell (ND, --, a number) or a basis is never an analyte name, so a row's results can't start a row.
    return (basis in BASES or basis == "--") and (NUMBER.fullmatch(level) is not None or level == "--") \
        and name not in ("ND", "--", *BASES) and NUMBER.fullmatch(name.rstrip(" §")) is None \
        and not name.endswith("(ppb)")


def read_levels(text: str) -> list[PrintedLevel]:
    """Every analyte row on the page, in page order, with its printed level and basis."""
    if UNIT_NOTE not in text or HEADER not in text:
        raise LayoutError("This page does not print DOC-0005's screening-level columns.")
    lines = [line.strip() for line in text.splitlines()]
    start = next(i for i, line in enumerate(lines) if line.startswith(HEADER))
    levels = []
    for i in range(start, len(lines) - 2):
        if _is_row_start(lines, i):
            level, basis = lines[i + 1], lines[i + 2]
            levels.append(PrintedLevel(lines[i], None if level == "--" else Decimal(level),
                                       None if basis == "--" else basis))
    return levels
