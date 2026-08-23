"""Part 4: baseline subset breakdowns and the closing B cell question."""

from __future__ import annotations

import csv

from teiko.analysis import subsets

from .conftest import _row


def _baseline_rows() -> list[dict]:
    """Two baseline melanoma/miraclib PBMC subjects, plus rows that must be excluded."""
    return [
        _row("s0", "a0", project="prj1", sex="M", response="yes", time=0),
        _row("s1", "a1", project="prj2", sex="F", response="no", time=0),
        # Same subjects at a later timepoint: not baseline.
        _row("s0", "a2", project="prj1", sex="M", response="yes", time=7),
        # Excluded for condition, treatment and sample type respectively.
        _row("x0", "b0", condition="carcinoma", time=0),
        _row("x1", "b1", treatment="phauximab", time=0),
        _row("x2", "b2", sample_type="WB", time=0),
    ]


def test_cohort_selects_only_baseline_melanoma_miraclib_pbmc(make_db):
    db = make_db(_baseline_rows())
    rows = subsets.cohort(db)
    assert [row["sample"] for row in rows] == ["a0", "a1"]


def test_cohort_rows_carry_the_reported_columns(make_db):
    db = make_db(_baseline_rows())
    assert subsets.cohort(db)[0] == {
        "sample": "a0",
        "subject": "s0",
        "project": "prj1",
        "sex": "M",
        "response": "yes",
    }


def test_project_breakdown_counts_samples(make_db):
    """A subject with two baseline samples counts twice for its project."""
    rows = _baseline_rows() + [
        _row("s0", "a3", project="prj1", sex="M", response="yes", time=0)
    ]
    db = make_db(rows)
    counts = {
        row["category"]: row
        for row in subsets.counts(db)
        if row["breakdown"] == "project"
    }
    assert counts["prj1"]["count"] == 2
    assert counts["prj1"]["unit"] == "samples"
    assert counts["prj2"]["count"] == 1


def test_response_and_sex_breakdowns_count_distinct_subjects(make_db):
    """The same subject sampled twice must not be counted as two patients."""
    rows = _baseline_rows() + [
        _row("s0", "a3", project="prj1", sex="M", response="yes", time=0)
    ]
    db = make_db(rows)
    by_breakdown: dict[str, dict[str, int]] = {}
    for row in subsets.counts(db):
        by_breakdown.setdefault(row["breakdown"], {})[row["category"]] = row["count"]
        if row["breakdown"] in ("response", "sex"):
            assert row["unit"] == "subjects"

    assert by_breakdown["response"] == {"yes": 1, "no": 1}
    assert by_breakdown["sex"] == {"M": 1, "F": 1}


def test_b_cell_average_spans_all_sample_types_and_treatments(make_db):
    """The closing question constrains only condition, sex, response and timepoint."""
    rows = [
        _row("m0", "c0", sex="M", response="yes", time=0, counts=(100, 1, 1, 1, 1)),
        _row(
            "m1",
            "c1",
            sex="M",
            response="yes",
            time=0,
            sample_type="WB",
            treatment="phauximab",
            counts=(200, 1, 1, 1, 1),
        ),
        # Excluded: female, non-responder, and a later timepoint.
        _row("m2", "c2", sex="F", response="yes", time=0, counts=(999, 1, 1, 1, 1)),
        _row("m3", "c3", sex="M", response="no", time=0, counts=(999, 1, 1, 1, 1)),
        _row("m4", "c4", sex="M", response="yes", time=7, counts=(999, 1, 1, 1, 1)),
    ]
    db = make_db(rows)
    result = subsets.male_responder_b_cell_average(db)
    assert result["n_samples"] == 2
    assert result["n_subjects"] == 2
    assert result["average_b_cell_count"] == 150.0


def test_b_cell_average_matches_the_stated_answer(real_db):
    """The assignment states the expected value for this query."""
    result = subsets.male_responder_b_cell_average(real_db)
    assert f"{result['average_b_cell_count']:.2f}" == "10206.15"


def test_real_baseline_cohort_is_pbmc_melanoma_miraclib_only(real_db):
    import sqlite3

    conn = sqlite3.connect(real_db)
    samples = {row["sample"] for row in subsets.cohort(real_db)}
    mismatches = conn.execute(
        "SELECT COUNT(*) FROM sample s JOIN subject su"
        " ON su.subject_id = s.subject_id"
        " WHERE s.sample_id IN ({})".format(",".join("?" * len(samples)))
        + " AND (su.condition != 'melanoma' OR su.treatment != 'miraclib'"
        "      OR s.sample_type != 'PBMC' OR s.time_from_treatment_start != 0)",
        tuple(samples),
    ).fetchone()[0]
    conn.close()
    assert samples
    assert mismatches == 0


def test_export_writes_all_three_files(make_db, tmp_path, monkeypatch):
    monkeypatch.setattr(subsets, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(subsets, "COHORT_PATH", tmp_path / "cohort.csv")
    monkeypatch.setattr(subsets, "COUNTS_PATH", tmp_path / "counts.csv")
    monkeypatch.setattr(subsets, "B_CELL_PATH", tmp_path / "b_cell.csv")

    db = make_db(_baseline_rows())
    count_rows, b_cell = subsets.export(db)

    with (tmp_path / "cohort.csv").open() as fh:
        assert next(csv.reader(fh)) == list(subsets.COHORT_COLUMNS)
    with (tmp_path / "counts.csv").open() as fh:
        assert len(list(csv.DictReader(fh))) == len(count_rows)
    with (tmp_path / "b_cell.csv").open() as fh:
        written = next(csv.DictReader(fh))
    assert float(written["average_b_cell_count"]) == b_cell["average_b_cell_count"]
