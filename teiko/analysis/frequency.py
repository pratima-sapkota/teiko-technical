"""Part 2: relative frequency of each cell population per sample."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from teiko.db.loader import DB_PATH, POPULATIONS, ROOT

OUTPUT_PATH = ROOT / "data" / "outputs" / "population_frequency.csv"

COLUMNS = ("sample", "total_count", "population", "count", "percentage")

# Report populations in the order the CSV declares them rather than alphabetically
_QUERY = f"""
SELECT sample, total_count, population, count, percentage
FROM population_frequency
ORDER BY sample, CASE population {
    " ".join(f"WHEN '{p}' THEN {i}" for i, p in enumerate(POPULATIONS))
} END
"""


def fetch(db_path: Path = DB_PATH) -> list[tuple]:
    """Read the summary table from the database view shared by every consumer."""
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(_QUERY).fetchall()
    finally:
        conn.close()


def export(db_path: Path = DB_PATH, output_path: Path = OUTPUT_PATH) -> int:
    rows = fetch(db_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    return len(rows)
