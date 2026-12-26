"""FastAPI backend and dashboard for data heat, placement, migrations, and rationale."""

from __future__ import annotations

from dataclasses import asdict
import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from storage_controller.models import PlacementUnit, StorageTier, TierName
from storage_controller.policies import (
    HeatScorePolicy,
    LFUPolicy,
    LRUPolicy,
    StaticPolicy,
)
from storage_controller.policies.predictive import LightGBMPredictivePolicy
from storage_controller.simulator import StorageSimulator, WorkloadType, generate_workload

CONTROL_TOKEN = os.environ.get("STORAGE_CTRL_TOKEN", "dev-controller-token")

app = FastAPI(title="Self-Optimizing Database Storage Controller")

_STATE: dict[str, Any] = {
    "metrics": None,
    "units": [],
    "migrations": [],
}


class SimulateRequest(BaseModel):
    workload: WorkloadType = WorkloadType.SHIFTING_HOTSPOT
    policy: str = "lightgbm_predictive"
    steps: int = 60
    seed: int = 42


def _verify_token(x_controller_token: str | None) -> None:
    if x_controller_token != CONTROL_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden: invalid control token")


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Storage Controller Dashboard</title>
  <style>
    body { font-family: system-ui, sans-serif; margin: 2rem; background: #0f172a; color: #e2e8f0; }
    h1, h2 { color: #38bdf8; }
    .badge { padding: 2px 8px; border-radius: 4px; font-size: 0.8rem; background: #1e293b; border: 1px solid #38bdf8; }
    table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
    th, td { border: 1px solid #334155; padding: 8px; text-align: left; font-size: 0.9rem; }
    th { background: #1e293b; }
    .nvme { color: #4ade80; font-weight: 600; }
    .ssd { color: #facc15; font-weight: 600; }
    .hdd { color: #94a3b8; }
  </style>
</head>
<body>
  <h1>Self-Optimizing Database Storage Controller</h1>
  <p>Displays <strong>SIMULATED</strong> vs <strong>MEASURED</strong> metrics, data heat, tier placement, and migration rationale.</p>
  <div id="metrics">Loading...</div>
  <h2>Placement Units (Heat &amp; Tier)</h2>
  <table id="units-table"><thead><tr><th>Unit</th><th>Tier</th><th>Heat</th><th>Predicted</th><th>Reads</th><th>Writes</th><th>Scans</th></tr></thead><tbody></tbody></table>
  <h2>Migrations &amp; Rationale</h2>
  <table id="mig-table"><thead><tr><th>Step</th><th>Unit</th><th>From</th><th>To</th><th>Why</th></tr></thead><tbody></tbody></table>
  <script>
    async function refresh() {
      const res = await fetch('/api/state');
      const data = await res.json();
      const m = data.metrics;
      document.getElementById('metrics').innerHTML = m
        ? `<span class="badge">${m.label}</span> Policy: <b>${m.policy_name}</b> | p50: ${m.p50_latency_ms}ms | p95: ${m.p95_latency_ms}ms | p99: ${m.p99_latency_ms}ms | Fast-tier hit: ${(m.fast_tier_hit_ratio*100).toFixed(1)}% | Migrated: ${m.data_migrated_gb} GB`
        : 'No simulation run yet.';
      const uBody = document.querySelector('#units-table tbody');
      uBody.innerHTML = (data.units || []).slice(0, 30).map(u =>
        `<tr><td>${u.unit_id}</td><td class="${u.tier}">${u.tier.toUpperCase()}</td><td>${u.heat_score.toFixed(2)}</td><td>${u.predicted_heat.toFixed(2)}</td><td>${u.total_reads}</td><td>${u.total_writes}</td><td>${u.total_scans}</td></tr>`
      ).join('');
      const mBody = document.querySelector('#mig-table tbody');
      mBody.innerHTML = (data.migrations || []).slice(-30).reverse().map(g =>
        `<tr><td>${g.step}</td><td>${g.unit_id}</td><td>${g.from_tier}</td><td>${g.to_tier}</td><td>${g.reason}</td></tr>`
      ).join('');
    }
    refresh();
  </script>
</body>
</html>"""


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return _STATE


@app.post("/api/simulate")
def run_simulation(
    req: SimulateRequest,
    x_controller_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_token(x_controller_token)
    tiers = {
        TierName.NVME: StorageTier(TierName.NVME, 0.12, 0.18, 3500.0, 12.0, 0.25),
        TierName.SSD: StorageTier(TierName.SSD, 0.65, 1.10, 550.0, 30.0, 0.10),
        TierName.HDD: StorageTier(TierName.HDD, 8.50, 10.00, 150.0, 100.0, 0.025),
    }
    units = {
        f"u_{i:03d}": PlacementUnit(unit_id=f"u_{i:03d}", size_gb=2.0, tier=TierName.HDD)
        for i in range(30)
    }
    events, shift = generate_workload(
        req.workload, list(units.keys()), steps=req.steps, ops_per_step=100, seed=req.seed
    )
    policies = {
        "static": StaticPolicy(),
        "lru": LRUPolicy(),
        "lfu": LFUPolicy(),
        "heat_score": HeatScorePolicy(),
        "lightgbm_predictive": LightGBMPredictivePolicy(seed=req.seed),
    }
    if req.policy not in policies:
        raise HTTPException(status_code=400, detail=f"Unknown policy: {req.policy}")

    metrics, migrations = StorageSimulator(tiers, units, seed=req.seed).run(
        policies[req.policy], events, shift_step=shift
    )
    _STATE["metrics"] = asdict(metrics)
    _STATE["units"] = [asdict(u) for u in units.values()]
    _STATE["migrations"] = [asdict(m) for m in migrations]
    return _STATE
