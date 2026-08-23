"""Part 3: responder vs non-responder comparison for melanoma patients on miraclib.

Unit of analysis is the subject, not the sample. Every subject in this cohort
contributes three PBMC samples (t=0, 7, 14), which are repeated measurements of
the same patient. Mann-Whitney U assumes independent observations, so a
subject's samples are averaged into a single value before testing.

The comparison is stratified by timepoint. Pooling all three timepoints answers
"does overall abundance differ", which by construction dilutes any effect that
only appears once treatment starts. Baseline (t=0) measures whether a
pre-existing difference predicts response; post-treatment (t>0) measures
whether the groups diverge under the drug. Each stratum is corrected
independently: the five populations within a stratum are one family of tests,
whereas the strata answer different questions and are not.
"""

from __future__ import annotations

import csv
import math
import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy.stats import false_discovery_control, mannwhitneyu

from teiko.db.loader import DB_PATH, POPULATIONS, ROOT

OUTPUT_DIR = ROOT / "data" / "outputs"
STATS_PATH = OUTPUT_DIR / "response_statistics.csv"
FREQUENCY_PATH = OUTPUT_DIR / "response_subject_frequency.csv"
BOXPLOT_PATH = OUTPUT_DIR / "response_boxplot.html"

ALPHA = 0.05

GROUP_LABELS = {"yes": "Responder", "no": "Non-responder"}
GROUP_COLORS = {"yes": "#2E86AB", "no": "#E4572E"}

# Each stratum selects which of a subject's timepoints are averaged together.
STRATA = {
    "post_treatment": lambda t: t > 0,
    "baseline": lambda t: t == 0,
    "all_timepoints": lambda t: True,
}

STRATUM_LABELS = {
    "post_treatment": "Post-treatment (t = 7, 14)",
    "baseline": "Baseline (t = 0)",
    "all_timepoints": "All timepoints pooled",
}

STATS_COLUMNS = (
    "stratum",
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
SELECT pf.population, su.subject_id, su.response,
       s.time_from_treatment_start, pf.percentage
FROM population_frequency pf
JOIN sample s ON s.sample_id = pf.sample
JOIN subject su ON su.subject_id = s.subject_id
WHERE su.condition = 'melanoma'
  AND su.treatment = 'miraclib'
  AND s.sample_type = 'PBMC'
  AND su.response IN ('yes', 'no')
"""


def _cohort_rows(db_path: Path) -> list[tuple]:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(_QUERY).fetchall()
    finally:
        conn.close()


def subject_frequencies(
    db_path: Path = DB_PATH, stratum: str = "all_timepoints"
) -> dict[str, dict[str, list[tuple[str, float]]]]:
    """Collapse each subject's samples in this stratum to one mean frequency per population."""
    in_stratum = STRATA[stratum]

    per_subject: defaultdict[tuple[str, str, str], list[float]] = defaultdict(list)
    for population, subject_id, response, timepoint, percentage in _cohort_rows(
        db_path
    ):
        if in_stratum(timepoint):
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


def compare(db_path: Path = DB_PATH, stratum: str = "all_timepoints") -> list[dict]:
    """Mann-Whitney U per population, with Benjamini-Hochberg control across the five."""
    grouped = subject_frequencies(db_path, stratum)

    results = []
    for population in POPULATIONS:
        responders = [value for _, value in grouped[population]["yes"]]
        non_responders = [value for _, value in grouped[population]["no"]]
        u_statistic, p_value = mannwhitneyu(
            responders, non_responders, alternative="two-sided"
        )
        # A population identical across both groups leaves the tie-corrected
        # variance at zero, so the normal approximation yields NaN. Identical
        # distributions carry no evidence of a difference, which is p = 1.
        if math.isnan(p_value):
            p_value = 1.0
        median_responder = statistics.median(responders)
        median_non_responder = statistics.median(non_responders)
        results.append(
            {
                "stratum": stratum,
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


def compare_all(db_path: Path = DB_PATH) -> dict[str, list[dict]]:
    """Every stratum's test results, each corrected within itself."""
    return {stratum: compare(db_path, stratum) for stratum in STRATA}


def boxplot(db_path: Path = DB_PATH, output_path: Path | None = None) -> Path:
    """One panel per stratum so a post-treatment divergence is visible, not averaged away."""
    output_path = output_path if output_path is not None else BOXPLOT_PATH
    figure = make_subplots(
        rows=1,
        cols=len(STRATA),
        shared_yaxes=True,
        subplot_titles=[STRATUM_LABELS[s] for s in STRATA],
    )

    for column, stratum in enumerate(STRATA, start=1):
        grouped = subject_frequencies(db_path, stratum)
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
                    legendgroup=response,
                    showlegend=column == 1,
                ),
                row=1,
                col=column,
            )

    figure.update_layout(
        title=(
            "Immune cell population frequencies by miraclib response"
            "<br><sub>Melanoma PBMC samples; one mean value per subject within each "
            "timepoint stratum</sub>"
        ),
        boxmode="group",
        template="plotly_white",
    )
    figure.update_yaxes(title_text="Relative frequency (%)", row=1, col=1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.write_html(output_path)
    return output_path


def export(db_path: Path = DB_PATH) -> dict[str, list[dict]]:
    """Write the test statistics, the per-subject frequencies behind them, and the plot."""
    by_stratum = compare_all(db_path)

    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with STATS_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=STATS_COLUMNS)
        writer.writeheader()
        for results in by_stratum.values():
            for result in results:
                writer.writerow(
                    {**result, "significant": "yes" if result["significant"] else "no"}
                )

    with FREQUENCY_PATH.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ("stratum", "subject", "response", "population", "mean_percentage")
        )
        for stratum in STRATA:
            grouped = subject_frequencies(db_path, stratum)
            for population in POPULATIONS:
                for response in ("yes", "no"):
                    for subject_id, value in grouped[population][response]:
                        writer.writerow(
                            (stratum, subject_id, response, population, round(value, 4))
                        )

    boxplot(db_path)
    return by_stratum
