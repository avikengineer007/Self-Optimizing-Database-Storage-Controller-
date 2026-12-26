"""Tiered storage simulator with capacity enforcement and detailed metrics."""

from __future__ import annotations

import time
import tracemalloc
from typing import Protocol

import numpy as np

from storage_controller.models import (
    AccessEvent,
    MigrationDecision,
    PlacementUnit,
    SimulationMetrics,
    StorageTier,
    TierName,
)


class PlacementPolicy(Protocol):
    name: str

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]: ...


class StorageSimulator:
    """User-space simulator for tiered database storage placement."""

    def __init__(
        self,
        tiers: dict[TierName, StorageTier],
        units: dict[str, PlacementUnit],
        seed: int = 42,
    ) -> None:
        self.tiers = tiers
        self.units = units
        self.rng = np.random.default_rng(seed)

    def tier_used_gb(self, tier: TierName) -> float:
        return sum(u.size_gb for u in self.units.values() if u.tier == tier)

    def can_fit(self, tier: TierName, size_gb: float) -> bool:
        return self.tier_used_gb(tier) + size_gb <= self.tiers[tier].capacity_gb + 1e-9

    def run(
        self,
        policy: PlacementPolicy,
        per_step_events: list[list[AccessEvent]],
        shift_step: int | None = None,
    ) -> tuple[SimulationMetrics, list[MigrationDecision]]:
        latencies_ms: list[float] = []
        step_hit_ratios: list[float] = []
        total_ops = 0
        fast_hits = 0
        data_migrated_gb = 0.0
        all_migrations: list[MigrationDecision] = []
        total_cost = 0.0
        controller_cpu_ms = 0.0

        tracemalloc.start()
        for step, events in enumerate(per_step_events):
            step_fast = 0
            for ev in events:
                u = self.units[ev.unit_id]
                tier_cfg = self.tiers[u.tier]
                is_write = ev.op_type == "write"
                lat = tier_cfg.op_latency_ms(is_write=is_write, io_size_kb=ev.io_size_kb)
                latencies_ms.append(lat)
                total_ops += 1
                if u.tier == TierName.NVME:
                    fast_hits += 1
                    step_fast += 1
                u.last_access_step = step
                if ev.op_type == "read":
                    u.total_reads += 1
                elif ev.op_type == "write":
                    u.total_writes += 1
                else:
                    u.total_scans += 1

            step_hit_ratios.append(step_fast / max(1, len(events)))

            # Storage cost for this step (normalized to monthly rate / steps)
            step_cost = sum(
                u.size_gb * self.tiers[u.tier].cost_per_gb_month for u in self.units.values()
            ) / max(1, len(per_step_events))
            total_cost += step_cost

            t0 = time.perf_counter()
            decisions = policy.on_step(step, events, self.units, self.tiers)
            controller_cpu_ms += (time.perf_counter() - t0) * 1000.0

            for dec in decisions:
                u = self.units.get(dec.unit_id)
                if u is None or u.tier != dec.from_tier or dec.from_tier == dec.to_tier:
                    continue
                if not self.can_fit(dec.to_tier, u.size_gb):
                    continue
                u.tier = dec.to_tier
                u.last_migrated_step = step
                data_migrated_gb += u.size_gb
                all_migrations.append(dec)

        _, peak_mem_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        lat_arr = np.array(latencies_ms, dtype=float) if latencies_ms else np.array([0.0])
        p50 = float(np.percentile(lat_arr, 50))
        p95 = float(np.percentile(lat_arr, 95))
        p99 = float(np.percentile(lat_arr, 99))
        total_time_s = float(lat_arr.sum()) / 1000.0
        throughput = total_ops / max(1e-6, total_time_s)

        adaptation_time = None
        if shift_step is not None and shift_step < len(step_hit_ratios):
            pre_mean = float(np.mean(step_hit_ratios[max(0, shift_step - 10) : shift_step]))
            target = pre_mean * 0.90
            for idx in range(shift_step + 1, len(step_hit_ratios)):
                if step_hit_ratios[idx] >= target:
                    adaptation_time = idx - shift_step
                    break

        metrics = SimulationMetrics(
            label="SIMULATED",
            policy_name=policy.name,
            p50_latency_ms=round(p50, 4),
            p95_latency_ms=round(p95, 4),
            p99_latency_ms=round(p99, 4),
            throughput_ops_s=round(throughput, 2),
            fast_tier_hit_ratio=round(fast_hits / max(1, total_ops), 4),
            data_migrated_gb=round(data_migrated_gb, 2),
            num_migrations=len(all_migrations),
            storage_cost_month=round(total_cost, 2),
            controller_cpu_ms=round(controller_cpu_ms, 3),
            controller_mem_mb=round(peak_mem_bytes / (1024.0 * 1024.0), 3),
            adaptation_time_steps=adaptation_time,
        )
        return metrics, all_migrations
