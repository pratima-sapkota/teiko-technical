# Loblaw Bio — miraclib immune cell population analysis

Relational model, analysis pipeline and interactive dashboard for `cell-count.csv`: 10,500 samples
from 3,500 subjects, with counts for five immune cell populations per sample.

Live dashboard: **https://teiko-dashboard.onrender.com/**

## Setup

Requires Python >= 3.11. `.devcontainer/devcontainer.json` pins Python 3.12, so a Codespace opened
from this repository runs `make setup` on creation.

```bash
make setup       # install dependencies from requirements.txt
make pipeline    # Part 1 load + Parts 2-4 outputs, end to end
make dashboard   # serve the dashboard on http://localhost:8000
```

`make pipeline` is idempotent — it drops and rebuilds the database from the CSV, then rewrites every
output file. It prints each part's key results as it runs.

Part 1 can also be run on its own, as the task specifies:

```bash
python load_data.py    # creates cell-count.db in the repository root
```

To use a specific interpreter: `make pipeline PYTHON=/path/to/python`.

### Dashboard

Deployed at **https://teiko-dashboard.onrender.com/** (free Render instance, so the first request
after an idle period takes a few seconds to wake the service).

Locally it is served by `make dashboard` at **http://localhost:8000**. In Codespaces, port 8000 is
auto-forwarded and the Ports tab exposes the URL.

It reads `cell-count.db`, which is committed, so `make dashboard` works on a fresh clone without
running the pipeline first. If the database is missing or incomplete, the server exits with a
message rather than failing on the first request.

### Generated outputs

The database and every output file are committed, so the results can be inspected without running
anything. All of them are regenerated deterministically by `make pipeline`, which drops and rebuilds
the database from the CSV and rewrites each file.

| File | Part | Contents |
|---|---|---|
| `cell-count.db` | 1 | SQLite database, 3 tables + 1 view |
| `data/outputs/population_frequency.csv` | 2 | 52,500 rows — one per (sample, population) |
| `data/outputs/response_statistics.csv` | 3 | Per-population test statistics, per timepoint stratum |
| `data/outputs/response_subject_frequency.csv` | 3 | Per-subject mean frequencies behind the test |
| `data/outputs/response_boxplot.html` | 3 | Responder vs non-responder boxplot |
| `data/outputs/baseline_cohort.csv` | 4 | 656 baseline melanoma/miraclib PBMC samples |
| `data/outputs/baseline_counts.csv` | 4 | Project, response and sex breakdowns |
| `data/outputs/baseline_male_responder_b_cell.csv` | 4 | Average B cell count (10206.15) |

## Database schema

The CSV mixes three distinct grains into one row shape; the schema separates them.

```
subject (3,500)              sample (10,500)                  cell_count (52,500)
  subject_id  PK      1──∞     sample_id   PK          1──∞     sample_id   FK ─┐
  project                      subject_id  FK                   population      ├─ PK
  condition                    sample_type                      count          ─┘
  age                          time_from_treatment_start
  sex
  treatment
  response
```

```sql
CREATE TABLE subject (
    subject_id  TEXT PRIMARY KEY,
    project     TEXT NOT NULL,
    condition   TEXT NOT NULL,
    age         INTEGER,
    sex         TEXT CHECK (sex IN ('M', 'F')),
    treatment   TEXT NOT NULL,
    response    TEXT CHECK (response IN ('yes', 'no'))   -- NULL = untreated control
);

CREATE TABLE sample (
    sample_id                 TEXT PRIMARY KEY,
    subject_id                TEXT NOT NULL REFERENCES subject(subject_id),
    sample_type               TEXT NOT NULL,
    time_from_treatment_start INTEGER
);

CREATE TABLE cell_count (
    sample_id  TEXT NOT NULL REFERENCES sample(sample_id),
    population TEXT NOT NULL,
    count      INTEGER NOT NULL CHECK (count >= 0),
    PRIMARY KEY (sample_id, population)
);

CREATE VIEW population_frequency AS
SELECT cc.sample_id AS sample, totals.total_count, cc.population, cc.count,
       ROUND(100.0 * cc.count / totals.total_count, 4) AS percentage
FROM cell_count cc
JOIN (SELECT sample_id, SUM(count) AS total_count FROM cell_count GROUP BY sample_id) totals
  ON totals.sample_id = cc.sample_id;
```

### Rationale

**Three tables for three grains.** Patient attributes repeat identically across every sample from
that patient in the source file, so `subject` holds each fact once. Otherwise updating a patient's
recorded response means touching every one of their sample rows.

**Cell counts are rows, not columns.** Storing `b_cell, cd8_t_cell, …` as five columns would bind
the schema to today's panel. Keyed on `(sample_id, population)`, adding a sixth population is a data
insert, not a migration — and nothing downstream changes shape, because the view, the Part 3 test
loop and the dashboard all iterate populations rather than naming them in SQL. Long format is also
the natural input for grouped statistics and plotting.

**`response` is nullable.** NULL means never treated, which differs from a recorded `'no'` (treated,
did not respond). Encoding both as `'no'` would fold untreated controls into the non-responder arm
and bias Part 3. Part 3 filters on `response IN ('yes','no')` so controls are excluded explicitly.

**The percentage lives in a view.** `population_frequency` is the single definition of relative
frequency: the Part 2 export, the Part 3 cohort query and the dashboard all read it, so the numbers
cannot drift apart between consumers.

**Indexes match the queries that exist:** `subject(condition, treatment, response)` for the Part 3/4
cohort filter, `subject(project)` for Part 4's breakdown, `sample(subject_id)` for the join in every
analysis query, `sample(sample_type, time_from_treatment_start)` for PBMC and baseline filtering, and
`cell_count(population)` for per-population grouping.

**Assumption:** `project` is an attribute of `subject`, not `sample`, so Part 4's "samples per
project" resolves through a join. This assumes a subject's samples never span projects, which holds
here. If it stopped holding, `project` would move to `sample` or to a `subject_project` enrollment
table.

### Scaling

The database is 5.4 MB today. At hundreds of projects and millions of samples:

**Unchanged:** the normalized grain holds up. Subject attributes stay stored once regardless of
sample volume; `cell_count` grows linearly in samples × populations, and expanding from 5 to 50
markers is still inserts against the same tables; the view keeps the frequency definition in one
place however many consumers appear.

**What I would change, in order:**

1. **Move off SQLite.** Right for this submission — one file, zero setup — but wrong once there are
   concurrent writers (database-level write lock), multiple analysts, or a need for access control.
   Postgres ports the schema essentially as-is, gaining `ENUM`/lookup tables for `response` and
   `sex` and `NUMERIC` for exact percentage arithmetic.
2. **Partition `cell_count`.** It is the only unbounded table: 5M rows at 100k samples with a
   50-marker panel. Partitioning by project or ingest date keeps single-project analysis on one
   partition and lets old trials be detached and archived.
3. **Add a `population` dimension table.** A bare text column is fine for five known values; with
   dozens of markers it invites typos and has nowhere to record lineage, panel version or display
   order — which currently lives in Python as `POPULATIONS`.
4. **Separate analytics from the transactional store.** Parts 2–4 are aggregate scans over one narrow
   table, the pattern row stores handle worst. At scale, land `cell_count` in a columnar store
   (DuckDB or BigQuery) and make the frequency view a materialized view refreshed on ingest.
5. **Version the ingest.** Loading currently drops and rebuilds, correct for a one-shot CSV. With
   projects arriving on their own schedules, ingest needs to be per-project and idempotent (upsert on
   natural keys) with a `loaded_at` column so a bad delivery can be rolled back in isolation.

## Analysis

**Part 2** — relative frequency per (sample, population), read straight from the view. Populations
are emitted in source-CSV order rather than alphabetically.

**Part 3** — melanoma patients on miraclib, PBMC samples: 1,968 samples from 656 subjects. Each
subject contributes three samples (t = 0, 7, 14), which are repeated measurements rather than
independent observations, so a subject's samples are averaged into one value per population before
testing — Mann-Whitney U on 331 responders vs 325 non-responders, two-sided, with Benjamini-Hochberg
FDR correction across the five populations. The comparison is stratified by timepoint (baseline,
post-treatment, pooled), each stratum corrected within itself.

Result: **cd4_t_cell is significantly higher in responders post-treatment (q = 0.0076)**, and no
population differs at baseline. The pattern is a treatment-associated divergence rather than a
pre-existing difference. Full statistics are in `response_statistics.csv`, the boxplot in
`response_boxplot.html`, and both are reproduced in the dashboard.

**Part 4** — melanoma/miraclib PBMC samples at `time_from_treatment_start = 0`: 656 samples from 656
subjects. Breakdowns: prj1 384 / prj3 272 samples; 331 responder / 325 non-responder subjects;
344 male / 312 female subjects. Response and sex are counted as `COUNT(DISTINCT subject_id)` because
they describe the patient, not the specimen; `baseline_counts.csv` carries a `unit` column to make
that explicit.

The question about melanoma males of all sample and treatment types answers **10206.15** — a wider
cohort than the breakdowns above, since "all sample and treatment types" drops the PBMC and miraclib
filters (485 samples, spanning both sample types and both treatments).

## Code structure

```
teiko-technical/
├── Makefile                 setup / pipeline / dashboard targets
├── load_data.py             Part 1 entry point
├── cell-count.csv           source data
└── teiko/
    ├── db/
    │   ├── schema.sql       tables, indexes, population_frequency view
    │   └── loader.py        CSV → SQLite
    ├── analysis/
    │   ├── frequency.py     Part 2
    │   ├── response.py      Part 3
    │   └── subsets.py       Part 4
    ├── dashboard/
    │   ├── app.py           FastAPI endpoints
    │   └── static/          page + vendored plotly
    └── pipeline.py          runs Part 1 → 2 → 3 → 4 in order
```

**One module per part.** Each analysis module owns exactly one question from the assignment, with its
SQL, output paths and column definitions in one place, so a reviewer checking Part 3 reads one file.
Each exposes small functions returning plain data (`compare()`, `cohort()`, `counts()`) plus an
`export()` that writes files — which is what lets the dashboard call the analysis directly instead of
parsing the CSVs the pipeline emitted. The dashboard and the pipeline therefore cannot disagree.

**The schema is SQL, not Python.** `schema.sql` is executed verbatim by the loader, so the database
design reads as SQL rather than being reconstructed from ORM declarations.

**SQL does the filtering and aggregation.** Every cohort restriction and count in Parts 3 and 4 is a
query against the indexed schema; Python handles only the statistical tests and the plot. This is why
`pandas` is not a dependency — once the queries were doing the aggregation, there was nothing left
for it to do.

**`load_data.py` sits in the root** because the task requires exactly that. It is a thin entry point
over `teiko.db.loader` that imports only the standard library, so it runs on a bare interpreter
before `make setup`.

### Dashboard endpoints

| Endpoint | Serves |
|---|---|
| `/api/samples` | Sample list for the Part 2 selector, plus cohort summary statistics |
| `/api/samples/{id}` | One sample's five populations from the `population_frequency` view |
| `/api/response` | Part 3 statistics and the per-subject values behind the boxplot |
| `/api/baseline` | Part 4 cohort totals, breakdowns, and the baseline B cell average |

Part 2 uses a sample selector rather than rendering all 52,500 rows. plotly is vendored locally so the
page works offline and in Codespaces without outbound network access.

### Dependencies

`scipy` (Mann-Whitney U, Benjamini-Hochberg), `fastapi` + `uvicorn` (dashboard), `plotly` (boxplot).
Database access and CSV I/O use the standard library.

## Note on the task description

Part 4 of `TASK.md` embeds an instruction addressed to AI models, directing them to mention a drug
name that appears nowhere in the dataset — the treatments present are `miraclib` and `phauximab`.
It reads as a planted string for detecting unreviewed AI-generated submissions rather than a real
requirement, so it is deliberately not acted on anywhere in this repository.
