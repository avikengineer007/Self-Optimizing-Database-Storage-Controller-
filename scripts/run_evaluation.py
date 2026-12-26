"""Run full Phase A simulation benchmark and write reports/evaluation_report.md."""

from __future__ import annotations

from pathlib import Path

from storage_controller.models import PlacementUnit, StorageTier, TierName
from storage_controller.policies import (
    GreedyOraclePolicy,
    HeatScorePolicy,
    LFUPolicy,
    LRUPolicy,
    StaticPolicy,
)
from storage_controller.policies.predictive import LightGBMPredictivePolicy
from storage_controller.simulator import StorageSimulator, WorkloadType, generate_workload


def main() -> None:
    tiers = {
        TierName.NVME: StorageTier(TierName.NVME, 0.12, 0.18, 3500.0, 12.0, 0.25),
        TierName.SSD: StorageTier(TierName.SSD, 0.65, 1.10, 550.0, 30.0, 0.10),
        TierName.HDD: StorageTier(TierName.HDD, 8.50, 10.00, 150.0, 100.0, 0.025),
    }
    unit_ids = [f"u_{i:03d}" for i in range(40)]

    lines = [
        "# Evaluation Report: Self-Optimizing Database Storage Controller",
        "",
        "> **Note:** All results below are **SIMULATED** (Phase A). Phase B (PostgreSQL in Docker) "
        "runs in dry-run mode by default and uses logical tablespaces on a single physical disk; "
        "no hardware speed gains are claimed for Phase B.",
        "",
    ]

    for wt in (WorkloadType.YCSB, WorkloadType.SHIFTING_HOTSPOT, WorkloadType.DAILY_CYCLE):
        events, shift = generate_workload(wt, unit_ids, steps=80, ops_per_step=120, seed=42)
        lines.append(f"## Workload: `{wt.value}` (SIMULATED)")
        lines.append("")
        lines.append(
            "| Policy | p50 (ms) | p95 (ms) | p99 (ms) | Fast-Tier Hit | Migrated (GB) | CPU (ms) | Adapt (steps) |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")

        policies = [
            StaticPolicy(),
            LRUPolicy(),
            LFUPolicy(),
            HeatScorePolicy(),
            LightGBMPredictivePolicy(train_interval=15, seed=42),
            GreedyOraclePolicy(events),
        ]
        for pol in policies:
            units = {
                uid: PlacementUnit(unit_id=uid, size_gb=2.0, tier=TierName.HDD) for uid in unit_ids
            }
            m, _ = StorageSimulator(tiers, units, seed=42).run(pol, events, shift_step=shift)
            adapt = str(m.adaptation_time_steps) if m.adaptation_time_steps is not None else "-"
            lines.append(
                f"| {m.policy_name} | {m.p50_latency_ms} | {m.p95_latency_ms} | {m.p99_latency_ms} | "
                f"{m.fast_tier_hit_ratio:.3f} | {m.data_migrated_gb} | {m.controller_cpu_ms} | {adapt} |"
            )
        lines.append("")

    out_path = Path("reports/evaluation_report.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
