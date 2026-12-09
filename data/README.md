# Reference data

Files the app reads as they are. They are not saved records, so they are not in the database.

| File | What it is | Source |
| --- | --- | --- |
| `flushing_zone_I1.geojson` | The boundary of Navy flushing zone I1 (Red Hill Housing), one MultiPolygon in WGS 84, for the map | Georeferenced and digitized for the Address Lookup app (`app/data/navy_flushing_zones_4326.gpkg`, SHA-256 `47e9ccba091e697acf8eed20960ac0d438f52f73890747a7b368c1cb20f47a1d`). Exported on 2026-12-09 with `scripts/export_flushing_zone.py`; the geometry is unchanged. |

To rebuild `flushing_zone_I1.geojson`:

```bash
uv run --no-project --with geopandas --with pyogrio python -I scripts/export_flushing_zone.py \
    <path to navy_flushing_zones_4326.gpkg> I1 data/flushing_zone_I1.geojson
```
