"""Part 3: responder vs non-responder comparison for melanoma patients on miraclib.

Unit of analysis is the subject, not the sample. Every subject in this cohort
contributes three PBMC samples (t=0, 7, 14), which are repeated measurements of
the same patient. Mann-Whitney U assumes independent observations, so each
subject's three timepoints are averaged into a single value before testing.
"""

from __future__ import annotations

import csv
import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path

import plotly.graph_objects as go
from scipy.stats import false_discovery_control, mannwhitneyu

from teiko.db.loader import DB_PATH, POPULATIONS, ROOT

OUTPUT_DIR = ROOT / "data" / "outputs"
STATS_PATH = OUTPUT_DIR / "response_statistics.csv"
FREQUENCY_PATH = OUTPUT_DIR / "response_subject_frequency.csv"
BOXPLOT_PATH = OUTPUT_DIR / "response_boxplot.html"

ALPHA = 0.05

GROUP_LABELS = {"yes": "Responder", "no": "Non-responder"}
GROUP_COLORS = {"yes": "#2E86AB", "no": "#E4572E"}

STATS_COLUMNS = (
    "population",
    "n_responder",
    "n_non_responder",
    "median_responder",
    "median_non_responder",
    "median_difference",
    "u_statistic",
    "p_value",
    "p_value_adjusted",
    "significant",
)

# The view owns the percentage definition; this query only selects the cohort.
_QUERY = """
SELECT pf.population, su.subject_id, su.response, pf.percentage
FROM population_frequency pf
JOIN sample s ON s.sample_id = pf.sample
JOIN subject su ON su.subject_id = s.subject_id
WHERE su.condition = 'melanoma'
  AND su.treatment = 'miraclib'
  AND s.sample_type = 'PBMC'
  AND su.response IN ('yes', 'no')
"""


def subject_frequencies(db_path: Path = DB_PATH) -> dict[str, dict[str, list[tuple[str, float]]]]:
    """Collapse each subject's repeated samples to one mean frequency per population."""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(_QUERY).fetchall()
    finally:
        conn.close()

    per_subject: defaultdict[tuple[str, str, str], list[float]] = defaultdict(list)
    for population, subject_id, response, percentage in rows:
        per_subject[(population, subject_id, response)].append(percentage)

    grouped: dict[str, dict[str, list[tuple[str, float]]]] = {
        population: {"yes": [], "no": []} for population in POPULATIONS
    }
    for (population, subject_id, response), values in per_subject.items():
        grouped[population][response].append((subject_id, statistics.mean(values)))

    for groups in grouped.values():
        for values in groups.values():
            values.sort()
    return grouped


def compare(db_path: Path = DB_PATH) -> list[dict]:
    """Mann-Whitney U per population, with Benjamini-Hochberg control across the five."""
    grouped = subject_frequencies(db_path)

    results = []
    for population in POPULATIONS:
        responders = [value for _, value in grouped[population]["yes"]]
        non_responders = [value for _, value in grouped[population]["no"]]
        u_statistic, p_value = mannwhitneyu(
            responders, non_responders, alternative="two-sided"
        )
        median_responder = statistics.median(responders)
        median_non_responder = statistics.median(non_responders)
        results.append(
            {
                "population": population,
                "n_responder": len(responders),
                "n_non_responder": len(non_responders),
                "median_responder": round(median_responder, 4),
                "median_non_responder": round(median_non_responder, 4),
                "median_difference": round(median_responder - median_non_responder, 4),
                "u_statistic": u_statistic,
                "p_value": p_value,
            }
        )

    adjusted = false_discovery_control([r["p_value"] for r in results], method="bh")
    for result, q_value in zip(results, adjusted):
        result["p_value_adjusted"] = q_value
        result["significant"] = q_value < ALPHA
    return results


def boxplot(db_path: Path = DB_PATH, output_path: Path = BOXPLOT_PATH) -> Path:
    """One grouped boxplot: responders vs non-responders across all five populations."""
    grouped = subject_frequencies(db_path)

    figure = go.Figure()
    for response in ("yes", "no"):
        x_values: list[str] = []
        y_values: list[float] = []
        for population in POPULATIONS:
            for _, value in grouped[population][response]:
                x_values.append(population)
                y_values.append(value)
        figure.add_trace(
            go.Box(
                x=x_values,
                y=y_values,
                name=GROUP_LABELS[response],
                marker_color=GROUP_COLORS[response],
                boxpoints="outliers",
            )
        )

    figure.update_layout(
        title=(
            "Immune cell population frequencies by miraclib response"
            "<br><sub>Melanoma PBMC samples; one mean value per subject "
            "across timepoints 0, 7 and 14</sub>"
        ),
        xaxis_title="Cell population",
        yaxis_title="Relative frequency (%)",
        boxmode="group",
        template="plotly_white",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.write_html(output_path)
    return output_path


def export(db_path: Path = DB_PATH) -> list[dict]:
    """Write the test statistics, the per-subject frequencies behind them, and the plot."""
    results = compare(db_path)

    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with STATS_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=STATS_COLUMNS)
        writer.writeheader()
        for result in results:
            writer.writerow(
                {**result, "significant": "yes" if result["significant"] else "no"}
            )

    grouped = subject_frequencies(db_path)
    with FREQUENCY_PATH.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(("subject", "response", "population", "mean_percentage"))
        for population in POPULATIONS:
            for response in ("yes", "no"):
                for subject_id, value in grouped[population][response]:
                    writer.writerow((subject_id, response, population, round(value, 4)))

    boxplot(db_path)
    return results
