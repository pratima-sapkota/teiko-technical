"""Dashboard API: the JSON contract the static page depends on."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from teiko.dashboard import app as dashboard
from teiko.db.loader import POPULATIONS


@pytest.fixture
def client(real_db, monkeypatch):
    """The API reads the module-level DB_PATH, so point every consumer at the fixture."""
    monkeypatch.setattr(dashboard, "DB_PATH", real_db)
    monkeypatch.setattr(dashboard.response, "DB_PATH", real_db)
    monkeypatch.setattr(dashboard.subsets, "DB_PATH", real_db)
    return TestClient(dashboard.app)


def test_samples_lists_every_sample_with_cohort_summary(client):
    payload = client.get("/api/samples").json()
    assert payload["populations"] == list(POPULATIONS)
    assert payload["summary"]["n_samples"] == len(payload["samples"])
    assert payload["summary"]["n_rows"] == payload["summary"]["n_samples"] * 5
    assert len(payload["summary"]["populations"]) == len(POPULATIONS)
    for entry in payload["summary"]["populations"]:
        assert entry["min"] <= entry["mean"] <= entry["max"]


def test_sample_detail_returns_five_populations(client):
    sample_id = client.get("/api/samples").json()["samples"][0]
    payload = client.get(f"/api/samples/{sample_id}").json()

    assert payload["sample"] == sample_id
    assert [row["population"] for row in payload["rows"]] == list(POPULATIONS)
    assert sum(row["count"] for row in payload["rows"]) == payload["total_count"]
    assert sum(row["percentage"] for row in payload["rows"]) == pytest.approx(
        100, abs=0.01
    )


def test_unknown_sample_returns_404(client):
    assert client.get("/api/samples/does-not-exist").status_code == 404


def test_response_endpoint_is_json_serialisable(client):
    """scipy returns numpy scalars; the endpoint must hand back plain Python types."""
    payload = client.get("/api/response").json()
    json.dumps(payload)

    assert set(payload["strata"]) == set(dashboard.response.STRATA)
    for stratum in payload["strata"].values():
        assert len(stratum["statistics"]) == len(POPULATIONS)
        for result in stratum["statistics"]:
            assert isinstance(result["significant"], bool)
            assert isinstance(result["p_value_adjusted"], float)
        for population in POPULATIONS:
            assert set(stratum["subject_values"][population]) == {"yes", "no"}


def test_response_subject_counts_match_the_statistics(client):
    payload = client.get("/api/response").json()
    for stratum in payload["strata"].values():
        for result in stratum["statistics"]:
            values = stratum["subject_values"][result["population"]]
            assert len(values["yes"]) == result["n_responder"]
            assert len(values["no"]) == result["n_non_responder"]


def test_baseline_endpoint_reports_counts_and_answer(client):
    payload = client.get("/api/baseline").json()
    assert payload["n_subjects"] <= payload["n_samples"]
    assert {row["breakdown"] for row in payload["counts"]} == {
        "project",
        "response",
        "sex",
    }
    assert f"{payload['b_cell_average']['average_b_cell_count']:.2f}" == "10206.15"


def test_static_page_is_served_at_root(client):
    assert client.get("/").status_code == 200
