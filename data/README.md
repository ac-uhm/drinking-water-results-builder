# Reference data

Reference files kept in the repository, each with its source. The loader copies the locations into the database. The zone boundary is kept for a later map; version one doesn't use it, and no code reads it.

| File | What it is | Source |
| --- | --- | --- |
| `flushing_zone_I1.geojson` | The boundary of Navy flushing zone I1 (Red Hill Housing), one MultiPolygon in WGS 84, kept for a later map (not used in version one) | Georeferenced and digitized for the Address Lookup app (`app/data/navy_flushing_zones_4326.gpkg`, SHA-256 `47e9ccba091e697acf8eed20960ac0d438f52f73890747a7b368c1cb20f47a1d`). Exported on 2026-12-09 with `scripts/export_flushing_zone.py`; the geometry is unchanged. |
| `locations_I1.csv` | Every place the Zone I1 flushing results name: the 17 Navy location IDs printed in DOC-0005, and the 3 street intersections DOH samples were taken at. Loaded into `locations` by `python -m loader` (D-046). | Navy places: the Safe Waters dashboard's `AllLocations` table, pulled 2026-12-03, joined by location ID, never by address; the dashboard marks these coordinates estimated (`ESTIM`). DOH places: placed manually in the Address Lookup app on 2026-12-03, because DOH printed only a street and its closest cross street. Written on 2026-12-11 with `scripts/make_locations_snapshot.py`. |

To rebuild `locations_I1.csv` from the archive and the two working files of the 2026-12-03 pull:

```bash
uv run python scripts/make_locations_snapshot.py <archive root> <all_locations.csv> \
    <flush_zones_per_address.csv> data/locations_I1.csv
```

To rebuild `flushing_zone_I1.geojson`:

```bash
uv run --no-project --with geopandas --with pyogrio python -I scripts/export_flushing_zone.py \
    <path to navy_flushing_zones_4326.gpkg> I1 data/flushing_zone_I1.geojson
```
