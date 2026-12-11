"""Load the Zone I1 flushing reports from the archive into the database (D-044, D-080, D-082 to D-089).

Reads ARCHIVE_ROOT (the archive folder holding registry/documents.csv) and DATABASE_URL (the
owner role, never results_app) from the environment or .env. Prints one line per document.
Safe to run again: rows already there keep their ids, and documents already loaded are skipped.

Run from the repository root:

    uv run python -m loader
"""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from loader.run import load_all

load_dotenv()
root = Path(os.environ["ARCHIVE_ROOT"])
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
    loaded = load_all(conn, root)
print(f"Done: {sum(1 for item in loaded if not item.skipped)} documents loaded, "
      f"{sum(1 for item in loaded if item.skipped)} already loaded, "
      f"{sum(item.pages for item in loaded)} pages, {sum(item.images for item in loaded)} page images.")
