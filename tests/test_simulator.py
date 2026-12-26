"""Tests for Phase A: Simulator and Workloads."""

from storage_controller.models import PlacementUnit, StorageTier, TierName
from storage_controller.simulator import (
    StorageSimulator,
    WorkloadType,
    check_snia_msr_trace,
    generate_workload,
)


class NoOpPolicy:
    name = "static_noop"

    def on_step(self, step, events, units, tiers):
        return []


def _make_tiers():
    return {
        TierName.NVME: StorageTier(TierName.NVME, 0.12, 0.18, 3500.0, 10.0, 0.25),
        TierName.SSD: StorageTier(TierName.SSD, 0.65, 1.10, 550.0, 30.0, 0.10),
        TierName.HDD: StorageTier(TierName.HDD, 8.50, 10.00, 150.0, 100.0, 0.025),
    }


def _make_units(n=20):
    return {
        f"u_{i:03d}": PlacementUnit(unit_id=f"u_{i:03d}", size_gb=2.0, tier=TierName.HDD)
        for i in range(n)
    }


def test_workloads_deterministic():
    unit_ids = [f"u_{i:03d}" for i in range(20)]
    for wt in WorkloadType:
        ev1, shift1 = generate_workload(wt, unit_ids, steps=20, ops_per_step=50, seed=42)
        ev2, shift2 = generate_workload(wt, unit_ids, steps=20, ops_per_step=50, seed=42)
        assert ev1 == ev2
        assert shift1 == shift2
        assert len(ev1) == 20


def test_snia_trace_check():
    info = check_snia_msr_trace(None)
    assert info["available"] is False
    assert "SNIA" in str(info["licence_note"])


def test_simulator_runs_and_labels_simulated():
    tiers = _make_tiers()
    units = _make_units(20)
    unit_ids = list(units.keys())
    events, shift = generate_workload(
        WorkloadType.SHIFTING_HOTSPOT, unit_ids, steps=30, ops_per_step=50, seed=42
    )
    sim = StorageSimulator(tiers, units, seed=42)
    metrics, migrations = sim.run(NoOpPolicy(), events, shift_step=shift)
    assert metrics.label == "SIMULATED"
    assert metrics.p50_latency_ms > 0
    assert metrics.num_migrations == 0
    assert migrations == []
