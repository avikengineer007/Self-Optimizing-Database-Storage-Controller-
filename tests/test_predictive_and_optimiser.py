"""Tests for Predictive Policy (LightGBM) and Placement Optimiser safety guardrails."""

from storage_controller.models import PlacementUnit, StorageTier, TierName
from storage_controller.optimiser import PlacementOptimiser, SafetyConfig
from storage_controller.policies.predictive import LightGBMPredictivePolicy
from storage_controller.simulator import StorageSimulator, WorkloadType, generate_workload


def _tiers():
    return {
        TierName.NVME: StorageTier(TierName.NVME, 0.12, 0.18, 3500.0, 10.0, 0.25),
        TierName.SSD: StorageTier(TierName.SSD, 0.65, 1.10, 550.0, 30.0, 0.10),
        TierName.HDD: StorageTier(TierName.HDD, 8.50, 10.00, 150.0, 100.0, 0.025),
    }


def test_optimiser_fallback_and_rate_limit():
    tiers = _tiers()
    units = {
        f"u_{i:02d}": PlacementUnit(unit_id=f"u_{i:02d}", size_gb=2.0, tier=TierName.HDD)
        for i in range(10)
    }
    opt = PlacementOptimiser(
        SafetyConfig(max_migrations_per_step=2, cooldown_steps=5, fallback_mae_threshold=0.30)
    )
    pred = {uid: 0.1 for uid in units}
    fallback = {uid: (5.0 if i < 3 else 0.1) for i, uid in enumerate(units)}

    decisions, used_fallback = opt.optimise(
        step=10,
        predicted_heat=pred,
        fallback_heat=fallback,
        units=units,
        tiers=tiers,
        prediction_mae=0.50,
    )
    assert used_fallback is True
    assert len(decisions) <= 2
    assert all("Fallback(HeatScore)" in d.reason for d in decisions)


def test_lightgbm_policy_runs_on_daily_cycle():
    tiers = _tiers()
    units = {
        f"u_{i:02d}": PlacementUnit(unit_id=f"u_{i:02d}", size_gb=2.0, tier=TierName.HDD)
        for i in range(20)
    }
    events, _ = generate_workload(
        WorkloadType.DAILY_CYCLE, list(units.keys()), steps=40, ops_per_step=60, seed=42
    )
    pol = LightGBMPredictivePolicy(train_interval=10, seed=42)
    m, migs = StorageSimulator(tiers, units, seed=42).run(pol, events)
    assert m.label == "SIMULATED"
    assert m.fast_tier_hit_ratio > 0.2
    assert len(migs) > 0
