"""Part 3: responder vs non-responder comparison."""

from __future__ import annotations

import csv

import pytest

from teiko.analysis import response
from teiko.db.loader import POPULATIONS

from .conftest import _row


def _cohort_rows() -> list[dict]:
    """Two responders and two non-responders, three PBMC timepoints each."""
    rows = []
    for index, (subject, resp) in enumerate(
        [("r0", "yes"), ("r1", "yes"), ("n0", "no"), ("n1", "no")]
    ):
        for step, time in enumerate((0, 7, 14)):
            # Every subject differs from every other, so no population is fully
            # tied; a fully tied population makes Mann-Whitney return NaN.
            shift = 10 * index + step
            rows.append(
                _row(
                    subject,
                    f"{subject}_t{time}",
                    response=resp,
                    time=time,
                    counts=(
                        100 + shift,
                        200 + 2 * shift,
                        300 - shift,
                        250 + 3 * shift,
                        400 - 2 * shift,
                    ),
                )
            )
    return rows


def test_only_melanoma_miraclib_pbmc_subjects_are_included(make_db):
    """Every other condition, treatment and sample type is excluded from the cohort."""
    rows = _cohort_rows() + [
        _row("other0", "o0", condition="carcinoma"),
        _row("other1", "o1", treatment="phauximab"),
        _row("other2", "o2", sample_type="WB"),
        _row("other3", "o3", treatment="none", condition="healthy", response=""),
    ]
    db = make_db(rows)
    grouped = response.subject_frequencies(db)
    subjects = {
        subject
        for groups in grouped.values()
        for values in groups.values()
        for subject, _ in values
    }
    assert subjects == {"r0", "r1", "n0", "n1"}


def test_each_subject_contributes_one_value_per_population(make_db):
    """Three samples per subject collapse to one mean, so the test stays independent."""
    db = make_db(_cohort_rows())
    grouped = response.subject_frequencies(db)
    for population in POPULATIONS:
        assert len(grouped[population]["yes"]) == 2
        assert len(grouped[population]["no"]) == 2


def test_subject_value_is_the_mean_of_its_samples(make_db):
    """A subject whose timepoints differ is averaged, not counted three times."""
    rows = [
        _row("r0", "a0", response="yes", time=0, counts=(100, 200, 300, 250, 150)),
        _row("r0", "a1", response="yes", time=7, counts=(300, 200, 300, 100, 100)),
        _row("n0", "b0", response="no", time=0, counts=(100, 200, 300, 250, 150)),
    ]
    db = make_db(rows)
    grouped = response.subject_frequencies(db, "all_timepoints")
    # b_cell is 10% at t=0 and 30% at t=7, so the subject's value is 20%.
    assert grouped["b_cell"]["yes"] == [("r0", 20.0)]


def test_strata_select_the_right_timepoints(make_db):
    """Baseline uses t=0 only, post-treatment uses t>0, pooled uses both."""
    rows = [
        _row("r0", "a0", response="yes", time=0, counts=(100, 200, 300, 250, 150)),
        _row("r0", "a1", response="yes", time=7, counts=(300, 200, 300, 100, 100)),
        _row("n0", "b0", response="no", time=0, counts=(100, 200, 300, 250, 150)),
        _row("n0", "b1", response="no", time=7, counts=(100, 200, 300, 250, 150)),
    ]
    db = make_db(rows)
    assert response.subject_frequencies(db, "baseline")["b_cell"]["yes"] == [
        ("r0", 10.0)
    ]
    assert response.subject_frequencies(db, "post_treatment")["b_cell"]["yes"] == [
        ("r0", 30.0)
    ]
    assert response.subject_frequencies(db, "all_timepoints")["b_cell"]["yes"] == [
        ("r0", 20.0)
    ]


def test_compare_reports_one_result_per_population(make_db):
    db = make_db(_cohort_rows())
    results = response.compare(db)
    assert [result["population"] for result in results] == list(POPULATIONS)
    for result in results:
        assert result["n_responder"] == 2
        assert result["n_non_responder"] == 2
        assert 0.0 <= result["p_value"] <= 1.0


def test_median_difference_matches_the_reported_medians(make_db):
    db = make_db(_cohort_rows())
    for result in response.compare(db):
        # Each median is rounded independently before the difference is taken,
        # so the two agree only to within that rounding.
        assert result["median_difference"] == pytest.approx(
            result["median_responder"] - result["median_non_responder"], abs=1e-3
        )


def test_adjusted_p_values_are_never_smaller_than_raw(make_db):
    """Benjamini-Hochberg only ever moves a p-value up."""
    db = make_db(_cohort_rows())
    for result in response.compare(db):
        assert result["p_value_adjusted"] >= result["p_value"] - 1e-12


def test_significance_flag_follows_the_adjusted_p_value(real_db):
    for results in response.compare_all(real_db).values():
        for result in results:
            assert result["significant"] == (
                result["p_value_adjusted"] < response.ALPHA
            )


def test_each_stratum_is_corrected_within_itself(real_db):
    """Correction is applied per stratum, so each returns exactly five results."""
    by_stratum = response.compare_all(real_db)
    assert set(by_stratum) == set(response.STRATA)
    for results in by_stratum.values():
        assert len(results) == len(POPULATIONS)


def test_identical_groups_are_not_significant(make_db):
    """A population identical in both groups must yield no finding, not an exception."""
    rows = [
        _row(subject, f"{subject}_t0", response=resp, time=0)
        for subject, resp in [("r0", "yes"), ("r1", "yes"), ("n0", "no"), ("n1", "no")]
    ]
    db = make_db(rows)
    results = response.compare(db, "baseline")

    for result in results:
        # Identical distributions carry no evidence of a difference.
        assert result["p_value"] == 1.0
        assert result["median_difference"] == 0.0
        assert not result["significant"]


def test_a_tied_population_does_not_suppress_a_real_finding(make_db):
    """One degenerate population must not blank out the other four."""
    rows = []
    for index, (subject, resp) in enumerate(
        [
            ("r0", "yes"),
            ("r1", "yes"),
            ("r2", "yes"),
            ("n0", "no"),
            ("n1", "no"),
            ("n2", "no"),
        ]
    ):
        # nk_cell is constant everywhere; b_cell separates cleanly by group.
        b_cell = 100 + index if resp == "yes" else 400 + index
        rows.append(
            _row(
                subject,
                f"{subject}_t0",
                response=resp,
                time=0,
                counts=(b_cell, 200, 300, 250, 1000 - b_cell),
            )
        )
    db = make_db(rows)
    results = {r["population"]: r for r in response.compare(db, "baseline")}

    assert results["nk_cell"]["p_value"] == 1.0
    assert results["b_cell"]["p_value"] < 1.0
    assert results["b_cell"]["median_difference"] != 0.0


def test_export_writes_stats_and_subject_frequencies(make_db, tmp_path, monkeypatch):
    monkeypatch.setattr(response, "STATS_PATH", tmp_path / "stats.csv")
    monkeypatch.setattr(response, "FREQUENCY_PATH", tmp_path / "freq.csv")
    db = make_db(_cohort_rows())
    response.export(db)

    with (tmp_path / "stats.csv").open() as fh:
        stats = list(csv.DictReader(fh))
    assert len(stats) == len(response.STRATA) * len(POPULATIONS)
    assert {row["significant"] for row in stats} <= {"yes", "no"}

    with (tmp_path / "freq.csv").open() as fh:
        frequencies = list(csv.DictReader(fh))
    assert {row["stratum"] for row in frequencies} == set(response.STRATA)


def test_export_boxplot_honours_the_patched_path(make_db, tmp_path, monkeypatch):
    monkeypatch.setattr(response, "BOXPLOT_PATH", tmp_path / "box.html")
    monkeypatch.setattr(response, "STATS_PATH", tmp_path / "stats.csv")
    monkeypatch.setattr(response, "FREQUENCY_PATH", tmp_path / "freq.csv")
    response.export(make_db(_cohort_rows()))
    assert (tmp_path / "box.html").exists()


def test_boxplot_renders_a_panel_per_stratum(make_db, tmp_path):
    db = make_db(_cohort_rows())
    output = response.boxplot(db, tmp_path / "box.html")
    html = output.read_text()
    for label in response.STRATUM_LABELS.values():
        assert label in html
