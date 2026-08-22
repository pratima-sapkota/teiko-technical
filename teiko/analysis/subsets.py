"""Part 4: baseline subset counts for melanoma patients on miraclib.

The cohort is melanoma + miraclib + PBMC at time_from_treatment_start = 0.
Samples and subjects are counted separately: the per-project breakdown is a
sample count, while the response and sex breakdowns are subject counts, since
those attributes describe the patient rather than the specimen.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from teiko.db.loader import DB_PATH, ROOT

OUTPUT_DIR = ROOT / "data" / "outputs"
COHORT_PATH = OUTPUT_DIR / "baseline_cohort.csv"
COUNTS_PATH = OUTPUT_DIR / "baseline_counts.csv"

COHORT_COLUMNS = ("sample", "subject", "project", "sex", "response")
COUNTS_COLUMNS = ("breakdown", "unit", "category", "count")

_COHORT_QUERY = """
SELECT s.sample_id, su.subject_id, su.project, su.sex, su.response
FROM sample s
JOIN subject su ON su.subject_id = s.subject_id
WHERE su.condition = 'melanoma'
  AND su.treatment = 'miraclib'
  AND s.sample_type = 'PBMC'
  AND s.time_from_treatment_start = 0
ORDER BY s.sample_id
"""

# Each breakdown counts the unit the question is actually about: samples per
# project, distinct subjects per response and per sex.
_COUNTS_QUERY = """
WITH cohort AS (
    SELECT s.sample_id, su.subject_id, su.project, su.sex, su.response
    FROM sample s
    JOIN subject su ON su.subject_id = s.subject_id
    WHERE su.condition = 'melanoma'
      AND su.treatment = 'miraclib'
      AND s.sample_type = 'PBMC'
      AND s.time_from_treatment_start = 0
)
SELECT 'project' AS breakdown, 'samples' AS unit,
       project AS category, COUNT(*) AS count
FROM cohort GROUP BY project
UNION ALL
SELECT 'response', 'subjects',
       COALESCE(response, 'unknown'), COUNT(DISTINCT subject_id)
FROM cohort GROUP BY response
UNION ALL
SELECT 'sex', 'subjects', sex, COUNT(DISTINCT subject_id)
FROM cohort GROUP BY sex
ORDER BY breakdown, category
"""


def cohort(db_path: Path = DB_PATH) -> list[dict]:
    """The baseline melanoma/miraclib PBMC samples themselves."""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(_COHORT_QUERY).fetchall()
    finally:
        conn.close()
    return [dict(zip(COHORT_COLUMNS, row)) for row in rows]


def counts(db_path: Path = DB_PATH) -> list[dict]:
    """Samples per project, and subjects per response and per sex."""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(_COUNTS_QUERY).fetchall()
    finally:
        conn.close()
    return [dict(zip(COUNTS_COLUMNS, row)) for row in rows]


def export(db_path: Path = DB_PATH) -> list[dict]:
    """Write the filtered cohort and its breakdown counts."""
    cohort_rows = cohort(db_path)
    count_rows = counts(db_path)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with COHORT_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COHORT_COLUMNS)
        writer.writeheader()
        writer.writerows(cohort_rows)

    with COUNTS_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COUNTS_COLUMNS)
        writer.writeheader()
        writer.writerows(count_rows)

    return count_rows
