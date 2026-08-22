"""Part 4: baseline subset counts for melanoma patients on miraclib.

The cohort is melanoma + miraclib + PBMC at time_from_treatment_start = 0.
Samples and subjects are counted separately: the per-project breakdown is a
sample count, while the response and sex breakdowns are subject counts, since
those attributes describe the patient rather than the specimen.

The closing question uses a deliberately wider cohort: melanoma males who
responded, at baseline, across every sample type and treatment. Only the
condition, sex, response and timepoint are constrained, so PBMC and WB samples
from both treatments all contribute.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from teiko.db.loader import DB_PATH, ROOT

OUTPUT_DIR = ROOT / "data" / "outputs"
COHORT_PATH = OUTPUT_DIR / "baseline_cohort.csv"
COUNTS_PATH = OUTPUT_DIR / "baseline_counts.csv"
B_CELL_PATH = OUTPUT_DIR / "baseline_male_responder_b_cell.csv"

COHORT_COLUMNS = ("sample", "subject", "project", "sex", "response")
COUNTS_COLUMNS = ("breakdown", "unit", "category", "count")
B_CELL_COLUMNS = ("cohort", "n_samples", "n_subjects", "average_b_cell_count")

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


# No sample_type or treatment filter: the question spans all of both.
_B_CELL_QUERY = """
SELECT COUNT(*), COUNT(DISTINCT su.subject_id), AVG(cc.count)
FROM cell_count cc
JOIN sample s ON s.sample_id = cc.sample_id
JOIN subject su ON su.subject_id = s.subject_id
WHERE cc.population = 'b_cell'
  AND su.condition = 'melanoma'
  AND su.sex = 'M'
  AND su.response = 'yes'
  AND s.time_from_treatment_start = 0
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


def male_responder_b_cell_average(db_path: Path = DB_PATH) -> dict:
    """Average b_cell count for melanoma male responders at baseline, all sample types."""
    conn = sqlite3.connect(db_path)
    try:
        n_samples, n_subjects, average = conn.execute(_B_CELL_QUERY).fetchone()
    finally:
        conn.close()
    return {
        "cohort": "melanoma male responders at time 0, all sample and treatment types",
        "n_samples": n_samples,
        "n_subjects": n_subjects,
        "average_b_cell_count": round(average, 2),
    }


def export(db_path: Path = DB_PATH) -> tuple[list[dict], dict]:
    """Write the filtered cohort, its breakdown counts and the baseline B cell average."""
    cohort_rows = cohort(db_path)
    count_rows = counts(db_path)
    b_cell = male_responder_b_cell_average(db_path)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with COHORT_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COHORT_COLUMNS)
        writer.writeheader()
        writer.writerows(cohort_rows)

    with COUNTS_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COUNTS_COLUMNS)
        writer.writeheader()
        writer.writerows(count_rows)

    with B_CELL_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=B_CELL_COLUMNS)
        writer.writeheader()
        writer.writerow(b_cell)

    return count_rows, b_cell
