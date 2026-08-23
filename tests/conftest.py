"""Fixtures: a hand-built tiny cohort for exact assertions, and the real CSV for end-to-end checks."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from teiko.db import loader

CSV_COLUMNS = (
    "project",
    "subject",
    "condition",
    "age",
    "sex",
    "treatment",
    "response",
    "sample",
    "sample_type",
    "time_from_treatment_start",
    "b_cell",
    "cd8_t_cell",
    "cd4_t_cell",
    "nk_cell",
    "monocyte",
)


# Counts sum to 1000 per sample so every percentage is exact in decimal and in
# binary floating point, which lets the tests assert equality rather than a
# tolerance.
def _row(
    subject: str,
    sample: str,
    *,
    project="prj1",
    condition="melanoma",
    age=50,
    sex="M",
    treatment="miraclib",
    response="yes",
    sample_type="PBMC",
    time=0,
    counts=(100, 200, 300, 250, 150),
) -> dict:
    b_cell, cd8, cd4, nk, mono = counts
    return {
        "project": project,
        "subject": subject,
        "condition": condition,
        "age": age,
        "sex": sex,
        "treatment": treatment,
        "response": response,
        "sample": sample,
        "sample_type": sample_type,
        "time_from_treatment_start": time,
        "b_cell": b_cell,
        "cd8_t_cell": cd8,
        "cd4_t_cell": cd4,
        "nk_cell": nk,
        "monocyte": mono,
    }


def write_csv(path: Path, rows: list[dict]) -> Path:
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def make_db(tmp_path):
    """Build a database from explicit rows and return its path."""

    def _make(rows: list[dict]) -> Path:
        csv_path = write_csv(tmp_path / "cells.csv", rows)
        db_path = tmp_path / "cells.db"
        loader.load(csv_path, db_path)
        return db_path

    return _make


@pytest.fixture(scope="session")
def real_db(tmp_path_factory) -> Path:
    """The full cell-count.csv loaded once, for end-to-end assertions."""
    db_path = tmp_path_factory.mktemp("real") / "cell-count.db"
    loader.load(loader.CSV_PATH, db_path)
    return db_path
