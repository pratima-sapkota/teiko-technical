"""The pipeline entry point: `make pipeline` must produce every deliverable unattended."""

from __future__ import annotations

import subprocess
import sys

import pytest

from teiko.db.loader import ROOT

OUTPUTS = (
    "cell-count.db",
    "data/outputs/population_frequency.csv",
    "data/outputs/response_statistics.csv",
    "data/outputs/response_subject_frequency.csv",
    "data/outputs/response_boxplot.html",
    "data/outputs/baseline_cohort.csv",
    "data/outputs/baseline_counts.csv",
    "data/outputs/baseline_male_responder_b_cell.csv",
)


@pytest.fixture(scope="module")
def pipeline_run():
    """Run the real pipeline once against the repository."""
    result = subprocess.run(
        [sys.executable, "-m", "teiko.pipeline"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result


def test_pipeline_writes_every_output(pipeline_run):
    missing = [name for name in OUTPUTS if not (ROOT / name).exists()]
    assert missing == []
    assert all((ROOT / name).stat().st_size > 0 for name in OUTPUTS)


def test_pipeline_reports_each_part(pipeline_run):
    for part in ("Part 1:", "Part 2:", "Part 3:", "Part 4:"):
        assert part in pipeline_run.stdout


def test_pipeline_reports_the_stated_b_cell_answer(pipeline_run):
    assert "10206.15" in pipeline_run.stdout


def test_load_data_script_runs_standalone():
    """Part 1 requires `python load_data.py` to work from the repository root."""
    result = subprocess.run(
        [sys.executable, "load_data.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (ROOT / "cell-count.db").exists()
