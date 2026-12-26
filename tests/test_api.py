"""Tests for FastAPI backend, dashboard, and restricted control endpoints."""

from fastapi.testclient import TestClient

from storage_controller.api.app import app

client = TestClient(app)


def test_dashboard_html_loads():
    res = client.get("/")
    assert res.status_code == 200
    assert "Self-Optimizing Database Storage Controller" in res.text


def test_control_endpoint_requires_token():
    res = client.post("/api/simulate", json={"workload": "ycsb", "policy": "heat_score"})
    assert res.status_code == 403


def test_control_endpoint_runs_simulation_with_valid_token():
    res = client.post(
        "/api/simulate",
        headers={"X-Controller-Token": "dev-controller-token"},
        json={"workload": "ycsb", "policy": "heat_score", "steps": 20, "seed": 42},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["metrics"]["label"] == "SIMULATED"
    assert len(data["units"]) == 30
