"""Build the SQLite database from cell-count.csv."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = ROOT / "cell-count.csv"
DB_PATH = ROOT / "cell-count.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

POPULATIONS = ("b_cell", "cd8_t_cell", "cd4_t_cell", "nk_cell", "monocyte")


def _nullable(value: str) -> str | None:
    """Blank response marks an untreated control, which is not the same as 'no'."""
    value = value.strip()
    return value or None


def load(csv_path: Path = CSV_PATH, db_path: Path = DB_PATH) -> dict[str, int]:
    with csv_path.open(newline="") as fh:
        rows = list(csv.DictReader(fh))

    subjects: dict[str, tuple] = {}
    samples: list[tuple] = []
    counts: list[tuple] = []

    for row in rows:
        # Subject attributes repeat across that subject's samples; first one wins
        subjects.setdefault(
            row["subject"],
            (
                row["subject"],
                row["project"],
                row["condition"],
                int(row["age"]),
                row["sex"],
                row["treatment"],
                _nullable(row["response"]),
            ),
        )
        samples.append(
            (
                row["sample"],
                row["subject"],
                row["sample_type"],
                int(row["time_from_treatment_start"]),
            )
        )
        counts.extend(
            (row["sample"], population, int(row[population]))
            for population in POPULATIONS
        )

    db_path.unlink(missing_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text())
        conn.executemany("INSERT INTO subject VALUES (?,?,?,?,?,?,?)", subjects.values())
        conn.executemany("INSERT INTO sample VALUES (?,?,?,?)", samples)
        conn.executemany("INSERT INTO cell_count VALUES (?,?,?)", counts)
        conn.commit()
    finally:
        conn.close()

    return {
        "subjects": len(subjects),
        "samples": len(samples),
        "cell_counts": len(counts),
    }
