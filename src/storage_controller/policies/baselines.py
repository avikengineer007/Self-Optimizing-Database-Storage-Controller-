"""Baseline policies (Static, LRU, LFU, Exponential-Decay Heat) and Greedy Oracle."""

from __future__ import annotations

from collections import Counter, defaultdict

from storage_controller.models import (
    AccessEvent,
    MigrationDecision,
    PlacementUnit,
    StorageTier,
    TierName,
)


def _rank_to_tier_decisions(
    step: int,
    scores: dict[str, float],
    units: dict[str, PlacementUnit],
    tiers: dict[TierName, StorageTier],
    reason_prefix: str,
    max_migrations: int = 4,
) -> list[MigrationDecision]:
    """Assign top-scored units to NVMe, next to SSD, rest to HDD within capacities."""
    ordered = sorted(units.values(), key=lambda u: scores.get(u.unit_id, 0.0), reverse=True)
    nvme_cap = tiers[TierName.NVME].capacity_gb
    ssd_cap = tiers[TierName.SSD].capacity_gb

    nvme_used = 0.0
    ssd_used = 0.0
    desired: dict[str, TierName] = {}

    for u in ordered:
        if nvme_used + u.size_gb <= nvme_cap + 1e-9:
            desired[u.unit_id] = TierName.NVME
            nvme_used += u.size_gb
        elif ssd_used + u.size_gb <= ssd_cap + 1e-9:
            desired[u.unit_id] = TierName.SSD
            ssd_used += u.size_gb
        else:
            desired[u.unit_id] = TierName.HDD

    decisions: list[MigrationDecision] = []
    # Demote first to free space, then promote
    demotions = [
        u for u in ordered if desired[u.unit_id] != u.tier and desired[u.unit_id] == TierName.HDD
    ]
    promotions = [
        u for u in ordered if desired[u.unit_id] != u.tier and desired[u.unit_id] != TierName.HDD
    ]

    for u in demotions + promotions:
        if len(decisions) >= max_migrations:
            break
        target = desired[u.unit_id]
        decisions.append(
            MigrationDecision(
                step=step,
                unit_id=u.unit_id,
                from_tier=u.tier,
                to_tier=target,
                size_gb=u.size_gb,
                reason=f"{reason_prefix}: score={scores.get(u.unit_id, 0.0):.3f}",
            )
        )
    return decisions


class StaticPolicy:
    name = "static"

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        return []


class LRUPolicy:
    name = "lru"

    def __init__(self, max_migrations: int = 4) -> None:
        self.max_migrations = max_migrations
        self.last_seen: dict[str, int] = {}

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        for ev in events:
            self.last_seen[ev.unit_id] = step
        scores = {uid: float(self.last_seen.get(uid, -1)) for uid in units}
        return _rank_to_tier_decisions(
            step, scores, units, tiers, "LRU recency", self.max_migrations
        )


class LFUPolicy:
    name = "lfu"

    def __init__(self, max_migrations: int = 4) -> None:
        self.max_migrations = max_migrations
        self.counts: Counter[str] = Counter()

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        for ev in events:
            self.counts[ev.unit_id] += 1
        scores = {uid: float(self.counts.get(uid, 0)) for uid in units}
        return _rank_to_tier_decisions(
            step, scores, units, tiers, "LFU frequency", self.max_migrations
        )


class HeatScorePolicy:
    """Exponential-decay heat score: H_t = decay * H_{t-1} + step_accesses."""

    name = "heat_score"

    def __init__(self, decay: float = 0.85, max_migrations: int = 4) -> None:
        self.decay = decay
        self.max_migrations = max_migrations
        self.heat: dict[str, float] = defaultdict(float)

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        step_counts: Counter[str] = Counter()
        for ev in events:
            weight = 0.25 if ev.op_type == "scan" else 1.0
            step_counts[ev.unit_id] += weight
        for uid, u in units.items():
            self.heat[uid] = self.decay * self.heat[uid] + step_counts.get(uid, 0.0)
            u.heat_score = self.heat[uid]
        return _rank_to_tier_decisions(
            step, self.heat, units, tiers, "Exponential-decay heat", self.max_migrations
        )


class GreedyOraclePolicy:
    """Greedy Oracle with future knowledge (reference only, not a proven optimum)."""

    name = "greedy_oracle_reference"

    def __init__(
        self,
        future_events: list[list[AccessEvent]],
        lookahead: int = 5,
        max_migrations: int = 6,
    ) -> None:
        self.future_events = future_events
        self.lookahead = lookahead
        self.max_migrations = max_migrations

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        future_counts: Counter[str] = Counter()
        end = min(len(self.future_events), step + 1 + self.lookahead)
        for s in range(step + 1, end):
            for ev in self.future_events[s]:
                future_counts[ev.unit_id] += 1
        scores = {uid: float(future_counts.get(uid, 0)) for uid in units}
        return _rank_to_tier_decisions(
            step, scores, units, tiers, "Greedy Oracle (reference)", self.max_migrations
        )
