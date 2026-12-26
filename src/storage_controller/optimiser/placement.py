"""Placement optimiser: maximise predicted benefit minus migration cost under tier capacities."""

from __future__ import annotations

from dataclasses import dataclass

from storage_controller.models import (
    MigrationDecision,
    PlacementUnit,
    StorageTier,
    TierName,
)


@dataclass
class SafetyConfig:
    hysteresis_margin: float = 0.10
    max_migrations_per_step: int = 4
    cooldown_steps: int = 5
    fallback_mae_threshold: float = 0.35


class PlacementOptimiser:
    """Greedy capacity-constrained optimiser with hysteresis, rate limit, cooldown, and fallback."""

    def __init__(self, safety: SafetyConfig | None = None) -> None:
        self.safety = safety or SafetyConfig()

    @staticmethod
    def _tier_speed_score(tier: TierName) -> float:
        return {TierName.NVME: 1.0, TierName.SSD: 0.45, TierName.HDD: 0.05}[tier]

    def optimise(
        self,
        step: int,
        predicted_heat: dict[str, float],
        fallback_heat: dict[str, float],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
        prediction_mae: float = 0.0,
    ) -> tuple[list[MigrationDecision], bool]:
        """Return (decisions, used_fallback)."""
        use_fallback = prediction_mae > self.safety.fallback_mae_threshold
        scores = fallback_heat if use_fallback else predicted_heat
        mode_tag = "Fallback(HeatScore)" if use_fallback else "PredictiveOptimiser"

        # Rank units by score descending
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

        candidates: list[tuple[float, MigrationDecision]] = []
        for u in ordered:
            target = desired[u.unit_id]
            if target == u.tier:
                continue
            # Cooldown check
            if step - u.last_migrated_step < self.safety.cooldown_steps:
                continue

            score = scores.get(u.unit_id, 0.0)
            benefit = score * (self._tier_speed_score(target) - self._tier_speed_score(u.tier))
            mig_cost = u.size_gb * 0.05  # proportional to data movement
            net_gain = benefit - mig_cost

            # Hysteresis: require net_gain > hysteresis_margin for promotions
            if self._tier_speed_score(target) > self._tier_speed_score(u.tier):
                if net_gain <= self.safety.hysteresis_margin:
                    continue

            candidates.append(
                (
                    net_gain,
                    MigrationDecision(
                        step=step,
                        unit_id=u.unit_id,
                        from_tier=u.tier,
                        to_tier=target,
                        size_gb=u.size_gb,
                        reason=f"{mode_tag}: net_gain={net_gain:.3f}, score={score:.3f}",
                        predicted_benefit=round(benefit, 4),
                        migration_cost=round(mig_cost, 4),
                    ),
                )
            )

        # Demote first to free capacity, then promote highest net_gain
        demotions = [
            d for _, d in candidates if self._tier_speed_score(d.to_tier) < self._tier_speed_score(d.from_tier)
        ]
        promotions = sorted(
            [
                (g, d)
                for g, d in candidates
                if self._tier_speed_score(d.to_tier) > self._tier_speed_score(d.from_tier)
            ],
            key=lambda x: x[0],
            reverse=True,
        )

        selected = (demotions + [d for _, d in promotions])[: self.safety.max_migrations_per_step]
        return selected, use_fallback
