"""Local dashboard serving Parts 2, 3 and 4 over JSON to a static page."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from teiko.analysis import response, subsets
from teiko.db.loader import DB_PATH, POPULATIONS

STATIC_DIR = Path(__file__).parent / "static"

# Populations are reported in declaration order rather than alphabetically
_POPULATION_ORDER = f"""CASE population {
    " ".join(f"WHEN '{p}' THEN {i}" for i, p in enumerate(POPULATIONS))
} END"""

_SAMPLES_QUERY = "SELECT DISTINCT sample FROM population_frequency ORDER BY sample"

_SAMPLE_QUERY = f"""
SELECT population, count, percentage, total_count
FROM population_frequency
WHERE sample = ?
ORDER BY {_POPULATION_ORDER}
"""

# Cohort-wide context for a single sample: how its populations compare overall
_SUMMARY_QUERY = f"""
SELECT population,
       ROUND(AVG(percentage), 4),
       ROUND(MIN(percentage), 4),
       ROUND(MAX(percentage), 4)
FROM population_frequency
GROUP BY population
ORDER BY {_POPULATION_ORDER}
"""

_TOTALS_QUERY = """
SELECT COUNT(DISTINCT sample), COUNT(*), ROUND(AVG(total_count), 1)
FROM population_frequency
"""

app = FastAPI(title="Teiko cell population dashboard")


def _query(sql: str, params: tuple = ()) -> list[tuple]:
    conn = sqlite3.connect(DB_PATH)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


@app.get("/api/samples")
def samples() -> dict:
    """Sample identifiers for the Part 2 selector, plus cohort-level context."""
    n_samples, n_rows, mean_total = _query(_TOTALS_QUERY)[0]
    return {
        "samples": [row[0] for row in _query(_SAMPLES_QUERY)],
        "populations": list(POPULATIONS),
        "summary": {
            "n_samples": n_samples,
            "n_rows": n_rows,
            "mean_total_count": mean_total,
            "populations": [
                {"population": p, "mean": mean, "min": low, "max": high}
                for p, mean, low, high in _query(_SUMMARY_QUERY)
            ],
        },
    }


@app.get("/api/samples/{sample_id}")
def sample(sample_id: str) -> dict:
    """One sample's five populations, straight from the population_frequency view."""
    rows = _query(_SAMPLE_QUERY, (sample_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="unknown sample")
    return {
        "sample": sample_id,
        "total_count": rows[0][3],
        "rows": [
            {"population": p, "count": count, "percentage": percentage}
            for p, count, percentage, _ in rows
        ],
    }


@app.get("/api/response")
def response_comparison() -> dict:
    """Part 3 statistics plus the per-subject values behind the boxplot, per stratum."""
    by_stratum = response.compare_all()
    first = next(iter(by_stratum.values()))[0]

    strata = {}
    for stratum, results in by_stratum.items():
        grouped = response.subject_frequencies(stratum=stratum)
        strata[stratum] = {
            "label": response.STRATUM_LABELS[stratum],
            # scipy returns numpy scalars for the adjusted p-values; JSON needs Python types
            "statistics": [
                {
                    **result,
                    "u_statistic": float(result["u_statistic"]),
                    "p_value_adjusted": float(result["p_value_adjusted"]),
                    "significant": bool(result["significant"]),
                }
                for result in results
            ],
            "subject_values": {
                population: {
                    group: [value for _, value in grouped[population][group]]
                    for group in ("yes", "no")
                }
                for population in POPULATIONS
            },
        }

    return {
        "alpha": response.ALPHA,
        "labels": response.GROUP_LABELS,
        "colors": response.GROUP_COLORS,
        "n_responder": first["n_responder"],
        "n_non_responder": first["n_non_responder"],
        "strata": strata,
    }


@app.get("/api/baseline")
def baseline() -> dict:
    """Part 4 breakdowns, each carrying the unit it counts."""
    cohort_rows = subsets.cohort()
    return {
        "n_samples": len(cohort_rows),
        "n_subjects": len({row["subject"] for row in cohort_rows}),
        "counts": subsets.counts(),
        "b_cell_average": subsets.male_responder_b_cell_average(),
    }


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


def _check_database() -> None:
    """Fail with an actionable message rather than a 500 on the first request.

    sqlite3.connect creates an empty file when the path is missing, and a
    partial run can leave one without the schema, so probe the view itself.
    """
    try:
        _query("SELECT 1 FROM population_frequency LIMIT 1")
    except sqlite3.Error:
        raise SystemExit(
            f"{DB_PATH.name} is missing or incomplete. Run 'make pipeline' first."
        ) from None


def main() -> None:
    import os

    import uvicorn

    _check_database()

    # Loopback locally; all interfaces in a container, where the forwarded port
    # is proxied from outside the process and 127.0.0.1 would be unreachable.
    host = "0.0.0.0" if os.environ.get("CODESPACES") else "127.0.0.1"
    uvicorn.run(app, host=host, port=8000)


if __name__ == "__main__":
    main()
