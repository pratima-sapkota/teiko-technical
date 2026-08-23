"""Part 2: the per-sample relative frequency summary table."""

from __future__ import annotations

import csv

from teiko.analysis import frequency
from teiko.db.loader import POPULATIONS

from .conftest import _row


def test_percentages_are_relative_to_that_sample_only(make_db):
    """Two samples with different totals each normalise against their own total."""
    db = make_db(
        [
            _row("sbj0", "s0", counts=(100, 200, 300, 250, 150)),
            _row("sbj1", "s1", counts=(10, 20, 30, 25, 15)),
        ]
    )
    rows = frequency.fetch(db)
    by_sample = {}
    for sample, total, population, count, percentage in rows:
        by_sample.setdefault(sample, {})[population] = (total, count, percentage)

    assert by_sample["s0"]["b_cell"] == (1000, 100, 10.0)
    assert by_sample["s1"]["b_cell"] == (100, 10, 10.0)
    assert by_sample["s0"]["cd4_t_cell"] == (1000, 300, 30.0)


def test_percentages_sum_to_100_per_sample(real_db):
    """Every sample in the real data sums to 100% within rounding."""
    totals: dict[str, float] = {}
    for sample, _total, _population, _count, percentage in frequency.fetch(real_db):
        totals[sample] = totals.get(sample, 0.0) + percentage
    assert totals
    assert all(abs(total - 100.0) < 0.01 for total in totals.values())


def test_total_count_is_the_sum_of_the_five_populations(real_db):
    per_sample: dict[str, tuple[int, int]] = {}
    for sample, total, _population, count, _percentage in frequency.fetch(real_db):
        summed, declared = per_sample.get(sample, (0, total))
        per_sample[sample] = (summed + count, declared)
    assert all(summed == declared for summed, declared in per_sample.values())


def test_every_sample_reports_all_five_populations(real_db):
    rows = frequency.fetch(real_db)
    seen: dict[str, set[str]] = {}
    for sample, _total, population, _count, _percentage in rows:
        seen.setdefault(sample, set()).add(population)
    assert all(populations == set(POPULATIONS) for populations in seen.values())


def test_rows_are_ordered_by_sample_then_declaration_order(make_db):
    """Populations report in CSV declaration order, not alphabetically."""
    db = make_db([_row("sbj0", "s1"), _row("sbj1", "s0")])
    rows = frequency.fetch(db)
    assert [row[0] for row in rows] == ["s0"] * 5 + ["s1"] * 5
    assert [row[2] for row in rows[:5]] == list(POPULATIONS)


def test_export_writes_the_required_columns(make_db, tmp_path):
    db = make_db([_row("sbj0", "s0")])
    output = tmp_path / "population_frequency.csv"
    n_rows = frequency.export(db, output)

    with output.open() as fh:
        reader = csv.reader(fh)
        header = next(reader)
        body = list(reader)

    assert header == ["sample", "total_count", "population", "count", "percentage"]
    assert n_rows == len(body) == 5
