-- Normalized to the three real grains in cell-count.csv:
--   subject: one row per patient; all patient attributes verified stable across their samples
--   sample:  one row per biological specimen drawn from a subject at a timepoint
--   cell_count: one row per (sample, population) so new populations are data, not a migration

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS cell_count;
DROP TABLE IF EXISTS sample;
DROP TABLE IF EXISTS subject;

CREATE TABLE subject (
    subject_id  TEXT PRIMARY KEY,
    project     TEXT NOT NULL,
    condition   TEXT NOT NULL,
    age         INTEGER,
    sex         TEXT CHECK (sex IN ('M', 'F')),
    treatment   TEXT NOT NULL,
    -- NULL for untreated healthy controls; distinct from a recorded 'no'
    response    TEXT CHECK (response IN ('yes', 'no'))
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

-- Indexes target the actual filters in Parts 3 and 4
CREATE INDEX idx_subject_cohort ON subject(condition, treatment, response);
CREATE INDEX idx_subject_project ON subject(project);
CREATE INDEX idx_sample_subject ON sample(subject_id);
CREATE INDEX idx_sample_filter ON sample(sample_type, time_from_treatment_start);
CREATE INDEX idx_cell_count_pop ON cell_count(population);

-- Part 2 summary table: percentage computed per sample against that sample's total
CREATE VIEW population_frequency AS
SELECT
    cc.sample_id AS sample,
    totals.total_count,
    cc.population,
    cc.count,
    ROUND(100.0 * cc.count / totals.total_count, 4) AS percentage
FROM cell_count cc
JOIN (
    SELECT sample_id, SUM(count) AS total_count
    FROM cell_count
    GROUP BY sample_id
) totals ON totals.sample_id = cc.sample_id;
