"""Run the full analysis pipeline: load the database, then produce every output."""

from __future__ import annotations

from teiko.analysis import frequency
from teiko.db.loader import DB_PATH, ROOT, load


def main() -> None:
    stats = load()
    print(f"Part 1: created {DB_PATH.name}")
    for table, n in stats.items():
        print(f"  {table}: {n:,}")

    n_rows = frequency.export()
    print(f"Part 2: wrote {frequency.OUTPUT_PATH.relative_to(ROOT)} ({n_rows:,} rows)")


if __name__ == "__main__":
    main()
