#!/usr/bin/env python
"""Initialize the SQLite database and load cell-count.csv.

Run directly from the repository root:

    python load_data.py
"""

from teiko.db.loader import DB_PATH, load

if __name__ == "__main__":
    stats = load()
    print(f"Created {DB_PATH.name}")
    for table, n in stats.items():
        print(f"  {table}: {n:,}")
