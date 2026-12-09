"""Export one Navy flushing zone from A. Ceria's digitized GeoPackage to GeoJSON for the map.

The polygons were georeferenced and digitized for the Address Lookup app
(app/data/navy_flushing_zones_4326.gpkg, EPSG:4326). The geometry is copied as is.

Run from the repository root:

    uv run --no-project --with geopandas --with pyogrio python -I scripts/export_flushing_zone.py \
        <path to navy_flushing_zones_4326.gpkg> I1 data/flushing_zone_I1.geojson
"""

import hashlib
import sys
from pathlib import Path

import geopandas as gpd


def main(source: Path, zone: str, out: Path) -> None:
    zones = gpd.read_file(source)
    if str(zones.crs) != "EPSG:4326":
        sys.exit(f"Expected EPSG:4326, found {zones.crs}")
    selected = zones[zones["flush_zone"] == zone]
    if len(selected) != 1:
        sys.exit(f"Expected one row for zone {zone}, found {len(selected)}")
    if not selected.geometry.iloc[0].is_valid:
        sys.exit(f"The geometry for zone {zone} is not valid")
    selected[["flush_zone", "area", "geometry"]].to_file(out, driver="GeoJSON")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    print(f"Wrote {out} from {source.name} (SHA-256 {digest})")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
