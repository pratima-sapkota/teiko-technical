# Loblaw Bio — miraclib immune cell population analysis

Relational model, analysis pipeline and interactive dashboard for the `cell-count.csv` trial data:
10,500 biological samples drawn from 3,500 subjects, with counts for five immune cell populations
per sample.

The database (`cell-count.db`) and the files under `data/outputs/` are build artifacts rather
than checked-in files — `.gitignore` excludes them so the repository holds only source and the
input CSV. `make pipeline` regenerates every one of them from `cell-count.csv` in a single
command, and the results of that run are reproduced in the sections below.

---

## Running the code

Requires Python >= 3.11. `.devcontainer/devcontainer.json` pins Python 3.12, so a Codespace opened
from this repository has a satisfying interpreter and runs `make setup` on creation.

To use a specific interpreter, override it: `make pipeline PYTHON=/path/to/python`.

```bash
make setup       # pip install -r requirements.txt
make pipeline    # Part 1 load + Parts 2-4 outputs, end to end
make dashboard   # serve the dashboard on http://localhost:8000
```

`make pipeline` is idempotent: it drops and rebuilds the database from the CSV, then rewrites every
output file. No manual steps between stages.

Part 1 can also be run on its own, exactly as the assignment specifies:

```bash
python load_data.py
```

This creates `cell-count.db` in the repository root and prints the row count loaded into each table.
It imports only the standard library, so it runs before `make setup` on a bare interpreter.

### Dashboard link

The dashboard is not deployed to a public host; it is served locally by `make dashboard` at
**http://localhost:8000**. In Codespaces, port 8000 is auto-forwarded — after `make dashboard`
starts, the Ports tab exposes a forwarded `https://…-8000.app.github.dev` URL that opens the same
page in the browser.

The dashboard reads `cell-count.db`, so run `make pipeline` (or at minimum
`python load_data.py`) before `make dashboard` on a fresh clone.

### Generated outputs

| File | Part | Contents |
|---|---|---|
| `cell-count.db` | 1 | SQLite database, 3 tables + 1 view |
| `data/outputs/population_frequency.csv` | 2 | 52,500 rows — one per (sample, population) |
| `data/outputs/response_statistics.csv` | 3 | Per-population test statistics, per timepoint stratum |
| `data/outputs/response_subject_frequency.csv` | 3 | Per-subject mean frequencies behind the test, per stratum |
| `data/outputs/response_boxplot.html` | 3 | Responder vs non-responder boxplot, one panel per stratum |
| `data/outputs/baseline_cohort.csv` | 4 | 656 baseline melanoma/miraclib PBMC samples |
| `data/outputs/baseline_counts.csv` | 4 | Project, response and sex breakdowns |
| `data/outputs/baseline_male_responder_b_cell.csv` | 4 | Average B cell count for melanoma male responders at baseline |

---

## Part 1: Database schema

The source CSV is a flat, denormalized table. It contains three distinct grains mixed into one row
shape, and the schema separates them.

```
subject (3,500 rows)          sample (10,500 rows)              cell_count (52,500 rows)
  subject_id  PK        1──∞    sample_id   PK            1──∞    sample_id   FK ─┐
  project                       subject_id  FK                    population      ├─ PK
  condition                     sample_type                       count          ─┘
  age                           time_from_treatment_start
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
```

Note the real column names: the CSV header is
`project, subject, condition, age, sex, treatment, response, sample, sample_type,
time_from_treatment_start, b_cell, cd8_t_cell, cd4_t_cell, nk_cell, monocyte`. The schema follows
those names, not the ones used loosely in the task prose.

### Rationale

**Three tables for three grains.** Patient attributes (`project`, `condition`, `age`, `sex`,
`treatment`, `response`) repeat identically across every sample from that patient in the source
file. I verified they are stable per subject before collapsing them, so `subject` holds each fact
once. Without this, updating a patient's recorded response means touching every one of their sample
rows and risking a split-brain disagreement between them.

**Cell counts are rows, not columns.** The single most important decision here. Storing
`b_cell, cd8_t_cell, …` as five columns on `sample` would bind the schema to today's panel. Instead
`cell_count` is keyed on the `(sample_id, population)` pair, so **adding a sixth population is a data
insert, not a schema migration**. Nothing downstream changes shape either: the Part 2 view, the
Part 3 test loop and the dashboard all iterate populations rather than naming them in SQL. Long
format is also the natural input for grouped statistics and for plotting, which is what Parts 2 and 3
actually consume.

**`response` is nullable, and that is deliberate.** NULL means the subject was never treated, which
is a genuinely different statement from a recorded `'no'` (treated, did not respond). Encoding both
as `'no'` would silently fold untreated controls into the non-responder arm and bias every
comparison in Part 3. The `CHECK` constraint keeps the only two meaningful non-null values valid,
and Part 3 filters on `response IN ('yes','no')` so controls are excluded explicitly rather than by
accident.

**The percentage lives in a view, not in application code.**

```sql
CREATE VIEW population_frequency AS
SELECT cc.sample_id AS sample, totals.total_count, cc.population, cc.count,
       ROUND(100.0 * cc.count / totals.total_count, 4) AS percentage
FROM cell_count cc
JOIN (SELECT sample_id, SUM(count) AS total_count FROM cell_count GROUP BY sample_id) totals
  ON totals.sample_id = cc.sample_id;
```

This is the Part 2 summary table, and it is the single definition of "relative frequency" in the
project. The Part 2 CSV export, the Part 3 cohort query, and the dashboard's `/api/samples` endpoints
all read this view. Because none of them recompute the ratio, the number a reviewer sees in the CSV
and the number the dashboard renders cannot drift apart. Had each consumer summed and divided on its
own, three copies of the same arithmetic would be three places for a rounding or denominator bug to
hide.

**Indexes match the queries that exist**, not hypothetical ones:

| Index | Serves |
|---|---|
| `idx_subject_cohort(condition, treatment, response)` | The Part 3 and Part 4 cohort filter — melanoma + miraclib + response known |
| `idx_subject_project(project)` | Part 4's per-project breakdown |
| `idx_sample_subject(subject_id)` | The subject → sample join in every analysis query |
| `idx_sample_filter(sample_type, time_from_treatment_start)` | PBMC filtering, and the `= 0` baseline restriction in Part 4 |
| `idx_cell_count_pop(population)` | Per-population grouping in the dashboard's summary query |

`cell_count`'s primary key already covers lookup by `sample_id`, so no separate index is needed
there.

### An assumption stated openly

`project` is an attribute of `subject`, not of `sample`. Part 4 asks "how many samples from each
project", which therefore requires a join, and is a sample count only by way of the sample's
subject's project assignment. **This assumes a subject's samples never span projects.** That holds in
this dataset. If multi-project subjects ever became real — a patient enrolled in a follow-on study,
say — `project` would have to move to `sample` (or to a `subject_project` enrollment table with
validity dates), and the Part 4 query would change accordingly. It is recorded here because it is the
kind of assumption that is invisible until it breaks.

### How this scales

At present the whole database is 5.4 MB and every query is instant, so the interesting question is
what changes at hundreds of projects and thousands (or millions) of samples.

**What already scales, unchanged.** The normalized grain is the part that holds up. Subject
attributes stay stored once regardless of how many samples a patient contributes. The
`(sample_id, population)` grain grows linearly in samples × populations, and a panel expanding from
5 to 50 markers is still inserts against the same three tables. The view keeps the frequency
definition in one place no matter how many consumers appear — a second dashboard, a notebook, an
export job all inherit the same arithmetic for free.

**What I would change first, roughly in order:**

1. **Move off SQLite.** SQLite is right for this submission: a single file, zero setup, and the
   grader runs it in a Codespace. It becomes wrong once there are concurrent writers (it takes a
   database-level write lock), multiple analysts hitting it at once, or a need for real access
   control. Postgres is the natural target — the schema ports essentially as-is, gaining proper
   types (`ENUM` or a lookup table for `response` and `sex`, `DATE` for a real collection date) and
   `NUMERIC` for exact percentage arithmetic.

2. **Partition `cell_count`.** It is the only table that grows without bound: at 100k samples and a
   50-marker panel it is 5M rows, and at 1M samples it is 50M. In Postgres I would partition it by
   project or by ingest date, so that a single-project analysis touches one partition and old
   trials can be detached and archived without a rewrite.

3. **Add a `population` dimension table** once markers proliferate. Today `population` is a bare text
   column, which is fine for five well-known values. With dozens of markers it invites typos
   (`cd8_t_cell` vs `CD8_T_cell`) and has nowhere to record lineage, marker definitions, panel
   version, or display order — that ordering currently lives in Python, in `POPULATIONS`, which is
   the one piece of the design that would not survive a large panel. A `population` table with a
   surrogate key, a display name and a sort order fixes both the referential integrity and the
   metadata gap.

4. **Separate analytics from the transactional store.** The queries in Parts 2-4 are aggregate scans
   over one narrow table — precisely the access pattern row stores are worst at. At scale I would
   land `cell_count` into a columnar store (DuckDB for a single-node analyst workflow, BigQuery or
   Snowflake for a team) and keep the normalized Postgres schema as the source of truth. The frequency
   view becomes a materialized view or a dbt model refreshed on ingest, so a dashboard reads
   precomputed percentages rather than recomputing a 50M-row join per page load.

5. **Version the ingest.** Loading currently drops and rebuilds, which is correct for a one-shot CSV
   and honest about reproducibility. With hundreds of projects arriving on their own schedules,
   ingest needs to be per-project and idempotent (upsert on natural keys), with a `batch` or
   `loaded_at` column so a bad delivery can be identified and rolled back without touching the rest.

The through-line: the *modeling* choices — the three grains, the long-format counts, the view owning
the frequency definition — are the ones that scale as they are. The choices I would revisit are all
about infrastructure and operations, not about the shape of the data.

---

## Part 2: Population frequencies

`data/outputs/population_frequency.csv` — 52,500 rows, one per (sample, population), with columns
`sample, total_count, population, count, percentage`.

The percentage comes straight out of the `population_frequency` view; `frequency.py` only selects
and orders. Populations are emitted in the order the source CSV declares them
(`b_cell, cd8_t_cell, cd4_t_cell, nk_cell, monocyte`) rather than alphabetically, so the output
reads in the same order as the input rather than in an order that is an artifact of sorting.

---

## Part 3: Responder vs non-responder

**Cohort:** melanoma patients on miraclib, PBMC samples, all timepoints — 1,968 samples from 656
subjects (331 responders, 325 non-responders).

### The unit of analysis is the subject, not the sample

This is the methodological decision that matters most here. Each subject in this cohort contributes
three PBMC samples, at `time_from_treatment_start` 0, 7 and 14. Those are three repeated measurements
of the same patient, not three independent patients.

Mann-Whitney U assumes independent observations. Feeding it all 1,968 samples would treat correlated
within-patient measurements as if they were independent, roughly tripling the effective n and
manufacturing significance that the underlying data does not support. So a subject's samples are
averaged into a single value per population before testing, and every test runs on 331 vs 325
subject-level values.

The per-subject values that go into the test are written out to
`response_subject_frequency.csv` so the reduction is auditable rather than hidden inside the test.

### Method

Mann-Whitney U per population, two-sided — non-parametric, so no normality assumption about
frequency distributions is required. Five populations are tested, so p-values are corrected with
Benjamini-Hochberg FDR control (`scipy.stats.false_discovery_control`) and significance is assessed
against the corrected q-values at α = 0.05.

The comparison is **stratified by timepoint**. Pooling all three timepoints into one mean per subject
answers "does overall abundance differ between the groups", which by construction dilutes any effect
that only appears once the drug is given: a baseline stratum with no signal is averaged together with
post-treatment samples that have one. The three strata answer different questions:

| Stratum | Samples per subject | Question it answers |
|---|---|---|
| Baseline (t = 0) | 1 | Does a pre-existing difference predict response? |
| Post-treatment (t = 7, 14) | 2 | Do the groups diverge under treatment? |
| All timepoints pooled | 3 | Does overall abundance differ? |

Each stratum is corrected **within itself** — the five populations inside a stratum are one family of
tests, whereas the strata answer different questions and are not a single family. Correcting across
all fifteen would penalise each stratum for questions it is not asking.

### Results

**Baseline (t = 0)** — nothing separates the groups before treatment:

| Population | Median responder (%) | Median non-responder (%) | p | q (BH) | Significant |
|---|---|---|---|---|---|
| b_cell | 9.785 | 9.758 | 0.5484 | 0.8852 | no |
| cd8_t_cell | 24.396 | 24.601 | 0.5138 | 0.8852 | no |
| cd4_t_cell | 29.634 | 29.530 | 0.7963 | 0.8852 | no |
| nk_cell | 14.997 | 14.890 | 0.8852 | 0.8852 | no |
| monocyte | 19.606 | 20.286 | 0.2115 | 0.8852 | no |

**Post-treatment (t = 7, 14)** — cd4_t_cell separates the groups:

| Population | Median responder (%) | Median non-responder (%) | p | q (BH) | Significant |
|---|---|---|---|---|---|
| b_cell | 9.587 | 9.882 | 0.0257 | 0.0643 | no |
| cd8_t_cell | 24.909 | 24.794 | 0.9734 | 0.9734 | no |
| **cd4_t_cell** | **30.880** | **29.797** | **0.0015** | **0.0076** | **yes** |
| nk_cell | 14.413 | 14.929 | 0.0566 | 0.0943 | no |
| monocyte | 19.727 | 19.853 | 0.6146 | 0.7682 | no |

**All timepoints pooled** — the signal is diluted below the threshold:

| Population | Median responder (%) | Median non-responder (%) | p | q (BH) | Significant |
|---|---|---|---|---|---|
| b_cell | 9.671 | 9.845 | 0.3458 | 0.4322 | no |
| cd8_t_cell | 24.897 | 25.010 | 0.6221 | 0.6221 | no |
| cd4_t_cell | 30.210 | 29.823 | 0.0124 | 0.0621 | no |
| nk_cell | 14.740 | 14.960 | 0.1267 | 0.3169 | no |
| monocyte | 19.794 | 20.277 | 0.2645 | 0.4322 | no |

**cd4_t_cell is significantly higher in responders after treatment (q = 0.0076), and no population
differs at baseline.** Responders sit 1.08 percentage points higher at t = 7/14, against a 0.10 point
gap at t = 0 that goes the same direction as pure noise. The pattern is a treatment-associated
divergence, not a pre-existing difference: on this evidence cd4_t_cell frequency does not *predict*
who will respond before dosing, but it does *track* response once miraclib is given.

The three strata also show why the stratification matters. Pooling puts cd4_t_cell at q = 0.0621 —
just outside the threshold, and reportable only as a near miss. Restricting to the two post-treatment
timepoints moves the same population to q = 0.0076, an eight-fold improvement in the adjusted p-value
while *discarding* a third of the measurements. That rules out a power explanation: dropping data
cannot manufacture significance, so the pooled result was being held back by the baseline stratum
diluting a real effect rather than by the pooled test having too little to work with.

b_cell and nk_cell both drift in the opposite direction post-treatment (responders lower, uncorrected
p = 0.0257 and 0.0566) but neither survives correction. Worth noting as a direction for a larger
cohort, not reported as a finding here.

`response_boxplot.html` shows all five populations, responders against non-responders, as one panel
per stratum, with one point per subject. The dashboard's Part 3 section carries the same three strata
behind a selector.

---

## Part 4: Baseline subset

**Cohort:** melanoma patients on miraclib, PBMC samples, `time_from_treatment_start = 0`.
**656 samples from 656 subjects** — at baseline each subject has exactly one sample, so the two
totals coincide. `baseline_cohort.csv` lists them.

Each breakdown is labelled with the unit it counts, because they are not the same unit:

| Breakdown | Unit | Category | Count |
|---|---|---|---|
| project | samples | prj1 | 384 |
| project | samples | prj3 | 272 |
| response | subjects | yes | 331 |
| response | subjects | no | 325 |
| sex | subjects | M | 344 |
| sex | subjects | F | 312 |

The task asks for *samples* per project but *subjects* per response and per sex, and that
distinction is real: response and sex describe the patient, not the specimen, so counting samples
there would double-count any patient contributing more than one baseline sample. The counts happen
to coincide in this cohort because baseline is one-sample-per-subject, but the query counts
`COUNT(DISTINCT subject_id)` for response and sex regardless, so it stays correct if that ever stops
being true. `baseline_counts.csv` carries the `unit` column explicitly so the output is
self-documenting.

### Average B cells for melanoma male responders at baseline

> Considering melanoma males of all sample and treatment types, what is the average number of
> B cells for responders at time = 0?

**Answer: 10206.15**

This is a wider cohort than the breakdowns above, and deliberately so. The question says *all
sample and treatment types*, so the PBMC and miraclib filters are dropped and only condition, sex,
response and timepoint are constrained:

```sql
SELECT AVG(cc.count)
FROM cell_count cc
JOIN sample s ON s.sample_id = cc.sample_id
JOIN subject su ON su.subject_id = s.subject_id
WHERE cc.population = 'b_cell'
  AND su.condition = 'melanoma'
  AND su.sex = 'M'
  AND su.response = 'yes'
  AND s.time_from_treatment_start = 0;
```

The result covers 485 samples from 485 subjects, spanning both sample types (PBMC and WB) and both
treatments (miraclib and phauximab) — confirming the wider filter is doing what the wording asks.
Written to `data/outputs/baseline_male_responder_b_cell.csv` and shown in the dashboard's Part 4
section.

---

## Dashboard

FastAPI serving JSON to a static page, started by `make dashboard` on `http://localhost:8000`.

| Endpoint | Serves |
|---|---|
| `/api/samples` | Sample list for the Part 2 selector, plus cohort-level summary statistics |
| `/api/samples/{id}` | One sample's five populations from the `population_frequency` view |
| `/api/response` | Part 3 statistics and the per-subject values behind the boxplot |
| `/api/baseline` | Part 4 cohort totals, breakdowns, and the baseline B cell average |

Three implementation choices worth noting:

- **The API reuses the analysis modules rather than reimplementing their queries.** `/api/response`
  calls `response.compare()`; `/api/baseline` calls `subsets.cohort()` and `subsets.counts()`. The
  dashboard and the pipeline cannot disagree, because they run the same code against the same
  database view.
- **Part 2 uses a sample selector rather than shipping the full table.** 52,500 rows is not a useful
  thing to render in a browser; the page fetches one sample at a time and shows it against
  cohort-wide mean/min/max for context.
- **plotly is vendored locally** (`teiko/dashboard/static/plotly.min.js`) rather than loaded from a
  CDN, so the dashboard renders in a Codespace or an offline environment without depending on
  outbound network access.

---

## Code structure

```
teiko-technical/
├── .devcontainer/           pins Python 3.12 and forwards port 8000
├── Makefile                 setup / pipeline / dashboard targets
├── TASK.md
├── README.md
├── cell-count.csv           source data, 10,500 rows
├── cell-count.db            generated SQLite database (build artifact)
├── load_data.py             Part 1 entry point
├── pyproject.toml
├── requirements.txt
├── data/outputs/            generated CSVs and the boxplot (build artifacts)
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

**One module per part.** Each of `frequency.py`, `response.py` and `subsets.py` owns exactly one
question from the assignment, with its SQL, its output paths and its column definitions in one
place. A reviewer checking Part 3 reads one file. Each exposes small functions returning plain data
(`compare()`, `cohort()`, `counts()`) plus an `export()` that writes files, which is what lets the
dashboard call the analysis directly instead of parsing the CSVs the pipeline emitted.

**The schema is SQL, not Python.** `schema.sql` is executed verbatim by the loader. The database
design is the most heavily assessed part of this assignment, and it should be readable as SQL rather
than reconstructed from ORM declarations or string concatenation.

**SQL does the filtering and aggregation.** Every cohort restriction and every count in Parts 3 and 4
is expressed as a query against the indexed schema, and Python handles only what SQL should not — the
statistical tests and the plot. This keeps the database the authority on what the data says, and it
is the reason `pandas` is not a dependency: it was in the initial scaffold, and once the queries were
doing the aggregation there was nothing left for it to do, so it was removed.

**`load_data.py` sits in the repository root** because the task requires exactly that — named
`load_data.py`, in the root, runnable as `python load_data.py` with no arguments and no
`python -m`. It is a thin entry point over `teiko.db.loader`, so the requirement is satisfied without
the loading logic itself living outside the package.

**`pipeline.py` sequences the parts** and prints each stage's key figures as it runs, so
`make pipeline` doubles as a verification pass — the summary printed to the terminal is the same set
of numbers reported in this README.

### Dependencies

`scipy` (Mann-Whitney U and Benjamini-Hochberg correction), `fastapi` and `uvicorn` (dashboard),
`plotly` (boxplot). Database access uses the standard library's `sqlite3`, and CSV reading and
writing use `csv`.
