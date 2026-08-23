"""Part 1: schema construction and CSV loading."""

from __future__ import annotations

import sqlite3

import pytest

from teiko.db import loader

from .conftest import _row, write_csv


def test_load_reports_row_counts(tmp_path):
    rows = [_row("sbj0", "s0"), _row("sbj0", "s1", time=7), _row("sbj1", "s2")]
    csv_path = write_csv(tmp_path / "in.csv", rows)
    stats = loader.load(csv_path, tmp_path / "out.db")
    assert stats == {"subjects": 2, "samples": 3, "cell_counts": 15}


def test_repeated_subject_collapses_to_one_row(make_db):
    """A subject's attributes repeat on every sample row; only one subject row results."""
    db = make_db([_row("sbj0", "s0", time=0), _row("sbj0", "s1", time=7)])
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM subject").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 2
    conn.close()


def test_blank_response_becomes_null_not_no(make_db):
    """Untreated controls have no response; that must not be read as non-responding."""
    db = make_db(
        [_row("sbj0", "s0", treatment="none", condition="healthy", response="")]
    )
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT response FROM subject").fetchone()[0] is None
    conn.close()


def test_every_population_is_stored_per_sample(make_db):
    db = make_db([_row("sbj0", "s0", counts=(1, 2, 3, 4, 5))])
    conn = sqlite3.connect(db)
    stored = dict(conn.execute("SELECT population, count FROM cell_count").fetchall())
    conn.close()
    assert stored == {
        "b_cell": 1,
        "cd8_t_cell": 2,
        "cd4_t_cell": 3,
        "nk_cell": 4,
        "monocyte": 5,
    }


def test_load_is_idempotent(tmp_path):
    """Rerunning the pipeline must not append to or duplicate the previous database."""
    csv_path = write_csv(tmp_path / "in.csv", [_row("sbj0", "s0")])
    db_path = tmp_path / "out.db"
    first = loader.load(csv_path, db_path)
    second = loader.load(csv_path, db_path)
    assert first == second

    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM cell_count").fetchone()[0] == 5
    conn.close()


def test_foreign_keys_and_check_constraints_are_declared(make_db):
    """The schema is the guard against orphaned samples and impossible values."""
    db = make_db([_row("sbj0", "s0")])
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO sample VALUES ('sX', 'ghost', 'PBMC', 0)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO cell_count VALUES ('s0', 'b_cell', -1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO cell_count VALUES ('s0', 'b_cell', 5)")
    conn.close()


def test_real_csv_loads_completely(real_db):
    """Every row of cell-count.csv reaches the database."""
    conn = sqlite3.connect(real_db)
    n_samples = conn.execute("SELECT COUNT(*) FROM sample").fetchone()[0]
    n_counts = conn.execute("SELECT COUNT(*) FROM cell_count").fetchone()[0]
    orphans = conn.execute(
        "SELECT COUNT(*) FROM sample s LEFT JOIN subject su"
        " ON su.subject_id = s.subject_id WHERE su.subject_id IS NULL"
    ).fetchone()[0]
    conn.close()

    assert n_samples == 10_500
    assert n_counts == n_samples * len(loader.POPULATIONS)
    assert orphans == 0
