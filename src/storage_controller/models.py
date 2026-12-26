"""Core data models for storage tiers, placement units, events, and metrics."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class TierName(str, Enum):
    NVME = "nvme"
    SSD = "ssd"
    HDD = "hdd"


@dataclass(frozen=True)
class StorageTier:
    name: TierName
    read_latency_ms: float
    write_latency_ms: float
    throughput_mb_s: float
    capacity_gb: float
    cost_per_gb_month: float

    def op_latency_ms(self, is_write: bool, io_size_kb: float = 16.0) -> float:
        base = self.write_latency_ms if is_write else self.read_latency_ms
        transfer_ms = (io_size_kb / 1024.0) / self.throughput_mb_s * 1000.0
        return base + transfer_ms


@dataclass
class PlacementUnit:
    unit_id: str
    size_gb: float
    tier: TierName
    unit_type: Literal["extent", "partition"] = "extent"
    heat_score: float = 0.0
    predicted_heat: float = 0.0
    last_access_step: int = -1
    last_migrated_step: int = -1000
    total_reads: int = 0
    total_writes: int = 0
    total_scans: int = 0


@dataclass(frozen=True)
class AccessEvent:
    step: int
    unit_id: str
    op_type: Literal["read", "write", "scan"]
    io_size_kb: float = 16.0
    time_of_day_hour: float = 0.0


@dataclass(frozen=True)
class MigrationDecision:
    step: int
    unit_id: str
    from_tier: TierName
    to_tier: TierName
    size_gb: float
    reason: str
    predicted_benefit: float = 0.0
    migration_cost: float = 0.0


@dataclass
class SimulationMetrics:
    label: Literal["SIMULATED", "MEASURED"]
    policy_name: str
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    throughput_ops_s: float
    fast_tier_hit_ratio: float
    data_migrated_gb: float
    num_migrations: int
    storage_cost_month: float
    controller_cpu_ms: float
    controller_mem_mb: float
    adaptation_time_steps: int | None = None
    extra: dict[str, float | str] = field(default_factory=dict)
