"""Run the full analysis pipeline: load the database, then produce every output."""

from __future__ import annotations

from teiko.analysis import frequency, response, subsets
from teiko.db.loader import DB_PATH, ROOT, load


def main() -> None:
    stats = load()
    print(f"Part 1: created {DB_PATH.name}")
    for table, n in stats.items():
        print(f"  {table}: {n:,}")

    n_rows = frequency.export()
    print(f"Part 2: wrote {frequency.OUTPUT_PATH.relative_to(ROOT)} ({n_rows:,} rows)")

    by_stratum = response.export()
    first = next(iter(by_stratum.values()))[0]
    print(
        f"Part 3: melanoma / miraclib / PBMC, {first['n_responder']} responders vs "
        f"{first['n_non_responder']} non-responders"
    )
    print("  Mann-Whitney U on subject means, BH-corrected within each timepoint stratum")
    for stratum, results in by_stratum.items():
        print(f"  {response.STRATUM_LABELS[stratum]}")
        for result in results:
            flag = " *" if result["significant"] else ""
            print(
                f"    {result['population']:<12} "
                f"median {result['median_responder']:>7.3f} vs "
                f"{result['median_non_responder']:>7.3f}  "
                f"p={result['p_value']:.4f}  q={result['p_value_adjusted']:.4f}{flag}"
            )
        significant = [r["population"] for r in results if r["significant"]]
        print(
            f"    significant at q<{response.ALPHA}: "
            f"{', '.join(significant) if significant else 'none'}"
        )
    for path in (response.STATS_PATH, response.FREQUENCY_PATH, response.BOXPLOT_PATH):
        print(f"  wrote {path.relative_to(ROOT)}")

    count_rows, b_cell = subsets.export()
    cohort_rows = subsets.cohort()
    n_subjects = len({row["subject"] for row in cohort_rows})
    print(
        f"Part 4: melanoma / miraclib / PBMC at baseline, "
        f"{len(cohort_rows)} samples from {n_subjects} subjects"
    )
    for breakdown in ("project", "response", "sex"):
        rows = [row for row in count_rows if row["breakdown"] == breakdown]
        unit = rows[0]["unit"]
        summary = ", ".join(f"{row['category']} {row['count']}" for row in rows)
        print(f"  {breakdown} ({unit}): {summary}")
    print(
        f"  melanoma males, responders, time 0, all sample and treatment types: "
        f"average b_cell = {b_cell['average_b_cell_count']:.2f} "
        f"({b_cell['n_samples']} samples from {b_cell['n_subjects']} subjects)"
    )
    for path in (subsets.COHORT_PATH, subsets.COUNTS_PATH, subsets.B_CELL_PATH):
        print(f"  wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
