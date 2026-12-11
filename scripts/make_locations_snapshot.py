"""Write data/locations_I1.csv: every place the Zone I1 flushing results name, with its coordinates.

Navy places are the location IDs printed in DOC-0005 (the Navy's "Sampling Results for Zone I1
Emergency Response, 07 March 2022"), joined by location ID, never by address, to the Safe Waters
dashboard's AllLocations table (pulled 2026-12-03; the dashboard marks most coordinates estimated).
DOH places are the three street intersections placed manually in the Address Lookup app on
2026-12-03, because DOH printed only a street and its closest cross street (D-046).

Run from the repository root with the archive folder and the two working files:

    uv run python scripts/make_locations_snapshot.py <archive root> <all_locations.csv> \
        <flush_zones_per_address.csv> data/locations_I1.csv
"""

import csv
import re
import sys
from pathlib import Path

import pymupdf

TYPES = {"RE": "residential", "NR": "non_residential", "SC": "school", "HY": "hydrant"}
FIELDS = ["location_code", "address", "latitude", "longitude", "location_type", "coordinate_source", "source"]


def doc_0005_location_ids(archive: Path) -> list[str]:
    with (archive / "registry/documents.csv").open(encoding="utf-8-sig", newline="") as file:
        [path] = [row["local_path"] for row in csv.DictReader(file) if row["doc_id"] == "DOC-0005"]
    with pymupdf.open(archive / path) as document:
        text = "\n".join(page.get_text() for page in document.pages())
    return sorted(set(re.findall(r"(?<![\w-])I1-[A-Z]+[0-9]+[A-Z]?\b", text)))


def navy_rows(location_ids: list[str], all_locations: Path) -> list[dict[str, str]]:
    with all_locations.open(encoding="utf-8-sig", newline="") as file:
        dashboard = {row["Location"]: row for row in csv.DictReader(file)}
    missing = [code for code in location_ids if code not in dashboard]
    if missing:
        sys.exit(f"Not in the dashboard: {', '.join(missing)}. Nothing was written.")
    return [{
        "location_code": code,
        "address": dashboard[code]["Location_Description"],
        "latitude": dashboard[code]["Y_Coord_Lat"],
        "longitude": dashboard[code]["X_Coord_Long"],
        "location_type": TYPES[dashboard[code]["Location_Type"]],
        "coordinate_source": "safe_waters_dashboard",
        "source": f"Safe Waters dashboard AllLocations, pulled 2026-12-03 ({dashboard[code]['Coordinate_Method']})",
    } for code in location_ids]


def doh_rows(markers: Path) -> list[dict[str, str]]:
    with markers.open(encoding="utf-8-sig", newline="") as file:
        return [{
            # The seed's form, such as DOH-ICARUS-WAY-FORWARD-AVE for "Icarus Way and Forward Ave".
            "location_code": "DOH-" + re.sub(r"[^A-Z0-9]+", "-", row["address"].upper().replace(" AND ", " ")).strip("-"),
            "address": row["address"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "location_type": "street_intersection",
            "coordinate_source": "manual_marker",
            "source": "Placed manually in the Address Lookup app, 2026-12-03 (DOH printed street and cross street)",
        } for row in csv.DictReader(file)]


def main(archive: Path, all_locations: Path, markers: Path, out: Path) -> None:
    rows = navy_rows(doc_0005_location_ids(archive), all_locations) + doh_rows(markers)
    with out.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {out}: {len(rows)} places")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
