"""Tests for baseline policies and greedy oracle reference."""

from storage_controller.models import PlacementUnit, StorageTier, TierName
from storage_controller.policies import (
    GreedyOraclePolicy,
    HeatScorePolicy,
    LFUPolicy,
    LRUPolicy,
    StaticPolicy,
)
from storage_controller.simulator import StorageSimulator, WorkloadType, generate_workload


def _setup():
    tiers = {
        TierName.NVME: StorageTier(TierName.NVME, 0.12, 0.18, 3500.0, 10.0, 0.25),
        TierName.SSD: StorageTier(TierName.SSD, 0.65, 1.10, 550.0, 30.0, 0.10),
        TierName.HDD: StorageTier(TierName.HDD, 8.50, 10.00, 150.0, 100.0, 0.025),
    }
    units = {
        f"u_{i:03d}": PlacementUnit(unit_id=f"u_{i:03d}", size_gb=2.0, tier=TierName.HDD)
        for i in range(20)
    }
    return tiers, units


def test_baselines_beat_static_on_ycsb():
    tiers, units = _setup()
    events, _ = generate_workload(
        WorkloadType.YCSB, list(units.keys()), steps=40, ops_per_step=80, seed=42
    )

    static_m, _ = StorageSimulator(tiers, {k: PlacementUnit(**vars(v)) for k, v in units.items()}).run(
        StaticPolicy(), events
    )
    heat_m, _ = StorageSimulator(tiers, {k: PlacementUnit(**vars(v)) for k, v in units.items()}).run(
        HeatScorePolicy(), events
    )
    oracle_m, _ = StorageSimulator(tiers, {k: PlacementUnit(**vars(v)) for k, v in units.items()}).run(
        GreedyOraclePolicy(events), events
    )

    assert heat_m.fast_tier_hit_ratio > static_m.fast_tier_hit_ratio
    assert oracle_m.fast_tier_hit_ratio >= heat_m.fast_tier_hit_ratio
    assert heat_m.p95_latency_ms < static_m.p95_latency_ms


def test_lru_and_lfu_run_cleanly():
    tiers, units = _setup()
    events, _ = generate_workload(
        WorkloadType.TPCC, list(units.keys()), steps=25, ops_per_step=60, seed=42
    )
    for pol in (LRUPolicy(), LFUPolicy()):
        u_copy = {k: PlacementUnit(**vars(v)) for k, v in units.items()}
        m, _ = StorageSimulator(tiers, u_copy).run(pol, events)
        assert m.fast_tier_hit_ratio > 0
