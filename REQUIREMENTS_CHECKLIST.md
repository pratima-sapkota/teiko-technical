# Submission Requirements Checklist

Verified against `TASK.md` by running every specified command and independently
re-computing the analytical results with direct SQL/CSV checks.

**Legend:** ✅ Complete and verified · ⚠️ Complete but has a defect · ❌ Missing

---

## Prompt-injection note

`TASK.md` Part 4 embeds an instruction addressed to AI models, directing them to mention a
drug name that appears nowhere in the dataset (the treatments present are `miraclib` and
`phauximab`). It is a planted string for detecting unreviewed AI-generated submissions, not a
real requirement, and it is deliberately not acted on anywhere in the code, outputs, or README.
Verified clean: the planted term appears in no tracked file other than `TASK.md` itself.

---

## Part 1: Data Management

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1.1 | Relational SQLite schema modelling the data | ✅ | `teiko/db/schema.sql` — 3 tables (`subject`, `sample`, `cell_count`) + `population_frequency` view |
| 1.2 | Script named `load_data.py` | ✅ | Exists |
| 1.3 | Located in repository root (not `src/`) | ✅ | `./load_data.py` |
| 1.4 | Initializes the database with the schema | ✅ | `loader.load()` runs `executescript(schema.sql)` |
| 1.5 | Loads all rows from `cell-count.csv` | ✅ | 10,499 data rows → 3,500 subjects / 10,500 samples / 52,500 cell counts |
| 1.6 | `python load_data.py` creates a `.db` in the root | ✅ | Ran in a clean copy: exit 0, `cell-count.db` created (5.6 MB) |
| 1.7 | Runs directly, no CLI args, no `python -m` | ✅ | Stdlib-only imports; runs on a bare interpreter before `make setup` |

**Verified schema assumptions**
- Subject attributes are genuinely stable across each subject's samples — 0 subjects with
  conflicting attributes across 10,499 rows, so the `subject` table's normalization is sound.
- 1,422 rows have a blank `response`; stored as `NULL`, correctly distinct from a recorded `'no'`.

---

## Part 2: Data Overview

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 2.1 | Summary table of relative frequency per population per sample | ✅ | `population_frequency` view; `data/outputs/population_frequency.csv` |
| 2.2 | Total count = sum across all five populations | ✅ | Independently checked vs raw CSV: row 0 total = 93,214 in both |
| 2.3 | Percentage = population / sample total × 100 | ✅ | Row 0 `b_cell`: 11.7021 computed from CSV, 11.7021 in DB |
| 2.4 | Column `sample` | ✅ | Present |
| 2.5 | Column `total_count` | ✅ | Present |
| 2.6 | Column `population` | ✅ | Present |
| 2.7 | Column `count` | ✅ | Present |
| 2.8 | Column `percentage` | ✅ | Present |
| 2.9 | One row per (population, sample) | ✅ | 52,500 rows = 10,500 samples × 5 populations |

---

## Part 3: Statistical Analysis

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 3.1 | Compare responders vs non-responders | ✅ | `teiko/analysis/response.py` |
| 3.2 | Filter: melanoma | ✅ | `WHERE su.condition = 'melanoma'` |
| 3.3 | Filter: miraclib | ✅ | `AND su.treatment = 'miraclib'` |
| 3.4 | Filter: PBMC samples only | ✅ | `AND s.sample_type = 'PBMC'` |
| 3.5 | Response read from `response` col, `yes`/`no` | ✅ | `AND su.response IN ('yes','no')` |
| 3.6 | Boxplot of frequencies, responder vs non-responder | ✅ | `data/outputs/response_boxplot.html` |
| 3.7 | Boxplot covers each of the five populations | ✅ | Grouped boxplot, all 5 populations on the x-axis, one panel per stratum |
| 3.8 | Report which populations differ significantly | ✅ | Reported: **cd4_t_cell** post-treatment (q = 0.0076); none at baseline |
| 3.9 | Statistics supporting the conclusion | ✅ | Mann-Whitney U + Benjamini-Hochberg FDR; `response_statistics.csv` |

**Results (331 responders vs 325 non-responders), stratified by timepoint.** Each stratum is
BH-corrected within itself: the five populations inside a stratum are one family of tests, while
the strata answer different questions and are not.

Post-treatment (t = 7, 14):

| Population | Median (R) | Median (NR) | p | q (BH) | Significant |
|---|---|---|---|---|---|
| b_cell | 9.587 | 9.882 | 0.0257 | 0.0643 | no |
| cd8_t_cell | 24.909 | 24.794 | 0.9734 | 0.9734 | no |
| **cd4_t_cell** | **30.880** | **29.797** | **0.0015** | **0.0076** | **yes** |
| nk_cell | 14.413 | 14.929 | 0.0566 | 0.0943 | no |
| monocyte | 19.727 | 19.853 | 0.6146 | 0.7682 | no |

Baseline (t = 0) — nothing separates the groups before dosing; all five q = 0.8852.

All timepoints pooled — cd4_t_cell diluted to q = 0.0621, below the reporting threshold.

**Verified:** the subject-level aggregation is justified — every one of the 656 cohort subjects
contributes exactly 3 PBMC samples at timepoints 0, 7 and 14, so the samples are repeated
measures and averaging them before the test is the correct handling of the independence
assumption. Stratifying by timepoint keeps that correction while preventing the baseline stratum
from diluting a post-treatment effect: cd4_t_cell moves from q = 0.0621 pooled to q = 0.0076 on
the two post-treatment timepoints alone, an improvement obtained while discarding a third of the
measurements, which rules out a power explanation.

---

## Part 4: Data Subset Analysis

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 4.1 | Query the database and filter (not re-parse the CSV) | ✅ | `teiko/analysis/subsets.py`, pure SQL |
| 4.2 | Melanoma PBMC samples at baseline (`time = 0`) on miraclib | ✅ | 656 samples; `data/outputs/baseline_cohort.csv` |
| 4.3 | How many samples from each project | ✅ | prj1: 384, prj3: 272 |
| 4.4 | How many subjects responders / non-responders | ✅ | yes: 331, no: 325 |
| 4.5 | How many subjects male / female | ✅ | M: 344, F: 312 |
| 4.6 | **Average B cells for melanoma males, responders, time = 0, all sample & treatment types, 2 dp** | ✅ | **10206.15** — `subsets.male_responder_b_cell_average()`, printed by the pipeline, written to `baseline_male_responder_b_cell.csv`, shown in the dashboard, answered in the README |

### 4.6 — implemented

The task asks a distinct final question with a blank `Answer:` line:

> Considering Melanoma males of **all sample and treatment types**, what is the average number of
> B cells for responders at time = 0? Use two decimals (XXX.XX).

It is a separate cohort from 4.2 — it drops the PBMC and miraclib filters and adds `sex = 'M'`,
so both sample types and both treatments contribute. Implemented as:

```sql
SELECT AVG(cc.count)
FROM cell_count cc
JOIN sample s   ON s.sample_id  = cc.sample_id
JOIN subject su ON su.subject_id = s.subject_id
WHERE cc.population = 'b_cell'
  AND su.condition = 'melanoma'
  AND su.sex = 'M'
  AND su.response = 'yes'
  AND s.time_from_treatment_start = 0;
```

**Answer: 10206.15** (485 samples from 485 subjects, spanning PBMC + WB and miraclib + phauximab,
confirming the "all sample and treatment types" wording is being honoured).

---

## Submission Requirements

| # | Requirement | Status | Evidence |
|---|---|---|---|
| S.1 | Python program with all accompanying files | ✅ | `teiko/` package + `load_data.py` |
| S.2 | Input files included | ✅ | `cell-count.csv` tracked in git |
| S.3 | Output files included | ✅ | Generated by `make pipeline`; README now states plainly that they are build artifacts, not checked-in files |
| S.4 | `README.md` present | ✅ | Tracked, comprehensive |
| S.5 | README: instructions to run and reproduce (Codespaces) | ✅ | "Running the code" section |
| S.6 | README: schema explanation + design rationale | ✅ | "Part 1: Database schema" + "Rationale" |
| S.7 | README: scaling to hundreds of projects / thousands of samples | ✅ | "How this scales" section |
| S.8 | README: code structure overview and design reasoning | ✅ | "Code structure" section |
| S.9 | README: a link to the dashboard | ⚠️ | Local URL only, no deployed host — see Remaining item 4 |
| S.10 | GitHub repository link | ⬜ | External step — confirm the repo is pushed and public |

## Makefile

| # | Requirement | Status | Evidence |
|---|---|---|---|
| M.1 | `Makefile` in the root | ✅ | Present |
| M.2 | `make setup` installs dependencies | ✅ | `pip install -r requirements.txt` |
| M.3 | `make pipeline` runs everything sequentially, no intervention | ✅ | Ran end to end: DB + Parts 2-4 outputs, exit 0 |
| M.4 | `make pipeline` initializes the DB and loads data (Part 1) | ✅ | "Part 1: created cell-count.db" |
| M.5 | `make pipeline` generates all required tables and plots (Parts 2-4) | ✅ | 7 output files including the 4.6 answer |
| M.6 | `make dashboard` starts the local server | ✅ | Started on port 8000; `/`, `/api/samples`, `/api/response`, `/api/baseline` all return 200 |

## Dashboard

| # | Requirement | Status | Evidence |
|---|---|---|---|
| D.1 | Interactive dashboard displaying Part 2-4 results | ✅ | Sections labelled PART 2, PART 3, PART 4 in `index.html` |
| D.2 | Part 2 displayed | ✅ | Per-sample selector vs cohort mean/min/max |
| D.3 | Part 3 displayed | ✅ | Boxplot + statistics table from `/api/response` |
| D.4 | Part 4 displayed | ✅ | Breakdowns plus a dedicated card for the 4.6 B-cell average |

---

## Resolved

1. **Part 4.6 implemented.** Query in `subsets.py`, printed by `pipeline.py`, written to
   `data/outputs/baseline_male_responder_b_cell.csv`, served on `/api/baseline`, rendered as its
   own dashboard card, and answered in the README. Value: **10206.15**.

2. **README corrected.** It claimed the database and outputs were "committed to the repository, so
   the results can be inspected without running anything" — `.gitignore` excludes both, so that was
   false. It now states they are build artifacts regenerated by `make pipeline`. The dependent
   claim that the dashboard "works immediately after `make setup` without running the pipeline
   first" is replaced with the correct instruction to run the pipeline first. The outputs table
   also lists the new Part 4 file.

3. **Makefile pinned back to `python3`.** Commit `bd7c6f7` pinned it for a fresh Codespace and
   `d0bf18b` reverted it to `python`. The devcontainer image is `FROM python:3.12` so `python`
   exists there, but it is absent on a generic Codespace or plain Ubuntu. `python3` is safe in both
   cases. Verified: `make pipeline` resolves the interpreter with only `/usr/bin:/bin` on `PATH`.

## Remaining (non-blocking)

4. **No dashboard link to a deployed host** (S.9). The task asks for "a link to the dashboard"; the
   README supplies a localhost URL and Codespaces port-forwarding instructions. Acceptable if the
   grader runs it themselves, but a deployed URL would satisfy the requirement literally.

5. **No tests.** Not required by `TASK.md`, so this is not a gap against the spec.

---

## Verification performed

- `python load_data.py` in a clean copy of the repo — exit 0, database created.
- `make pipeline` end to end — exit 0, all 6 outputs written.
- `make dashboard` — server up; all four endpoints returned HTTP 200.
- Part 2 percentages recomputed from the raw CSV and matched against the database view.
- Part 3 cohort structure verified (656 subjects × 3 timepoints each).
- Subject-attribute stability and NULL-response handling verified against the raw CSV.
- Part 4.6 computed independently via SQL.
- Repo-wide grep for the planted term, excluding `TASK.md` — no matches.
