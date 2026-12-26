"""Predictive policies using LightGBM on workload features."""

from __future__ import annotations

from collections import Counter, defaultdict
import math

import lightgbm as lgb
import numpy as np

from storage_controller.models import (
    AccessEvent,
    MigrationDecision,
    PlacementUnit,
    StorageTier,
    TierName,
)
from storage_controller.optimiser.placement import PlacementOptimiser, SafetyConfig


class LightGBMPredictivePolicy:
    """Predicts next-step unit heat using LightGBM on recency, frequency, R/W mix, scan ratio, and time of day."""

    name = "lightgbm_predictive"

    def __init__(
        self,
        optimiser: PlacementOptimiser | None = None,
        train_interval: int = 10,
        seed: int = 42,
    ) -> None:
        self.optimiser = optimiser or PlacementOptimiser(SafetyConfig())
        self.train_interval = train_interval
        self.seed = seed
        self.decay_heat: dict[str, float] = defaultdict(float)
        self.prev_features: dict[str, list[float]] = {}
        self.X_hist: list[list[float]] = []
        self.y_hist: list[float] = []
        self.model: lgb.LGBMRegressor | None = None
        self.mae_history: list[float] = []
        self.last_used_fallback: bool = False

    def _extract_features(
        self,
        step: int,
        uid: str,
        reads: int,
        writes: int,
        scans: int,
        hour: float,
    ) -> list[float]:
        total = max(1, reads + writes + scans)
        recency = float(step - self.decay_heat.get(f"_last_{uid}", step))
        freq = self.decay_heat[uid]
        rw_mix = writes / total
        scan_ratio = scans / total
        tod_sin = math.sin(2.0 * math.pi * hour / 24.0)
        tod_cos = math.cos(2.0 * math.pi * hour / 24.0)
        return [recency, freq, rw_mix, scan_ratio, tod_sin, tod_cos]

    def on_step(
        self,
        step: int,
        events: list[AccessEvent],
        units: dict[str, PlacementUnit],
        tiers: dict[TierName, StorageTier],
    ) -> list[MigrationDecision]:
        reads_c: Counter[str] = Counter()
        writes_c: Counter[str] = Counter()
        scans_c: Counter[str] = Counter()
        hour = events[0].time_of_day_hour if events else (step % 24) * 1.0

        for ev in events:
            if ev.op_type == "read":
                reads_c[ev.unit_id] += 1
            elif ev.op_type == "write":
                writes_c[ev.unit_id] += 1
            else:
                scans_c[ev.unit_id] += 1

        # Record training pairs (prev_features -> current step activity)
        current_activity: dict[str, float] = {}
        for uid in units:
            act = float(reads_c[uid] + writes_c[uid] + 0.25 * scans_c[uid])
            current_activity[uid] = act
            if uid in self.prev_features:
                self.X_hist.append(self.prev_features[uid])
                self.y_hist.append(act)
            self.decay_heat[uid] = 0.85 * self.decay_heat[uid] + act
            if act > 0:
                self.decay_heat[f"_last_{uid}"] = float(step)
            units[uid].heat_score = self.decay_heat[uid]

        # Retrain LightGBM periodically once we have enough samples
        if len(self.X_hist) >= 100 and step % self.train_interval == 0:
            X = np.array(self.X_hist[-2000:], dtype=float)
            y = np.array(self.y_hist[-2000:], dtype=float)
            self.model = lgb.LGBMRegressor(
                n_estimators=30,
                learning_rate=0.1,
                num_leaves=15,
                random_state=self.seed,
                verbose=-1,
            )
            self.model.fit(X, y)

        # Predict for current step
        predicted_heat: dict[str, float] = {}
        cur_feats: dict[str, list[float]] = {}
        for uid in units:
            feat = self._extract_features(
                step, uid, reads_c[uid], writes_c[uid], scans_c[uid], hour
            )
            cur_feats[uid] = feat
            if self.model is not None:
                pred = float(self.model.predict(np.array([feat]))[0])
                predicted_heat[uid] = max(0.0, pred)
            else:
                predicted_heat[uid] = self.decay_heat[uid]
            units[uid].predicted_heat = predicted_heat[uid]

        self.prev_features = cur_feats

        # Track normalized MAE
        if self.model is not None and current_activity:
            errs = [
                abs(predicted_heat[uid] - current_activity[uid])
                / max(1.0, current_activity[uid])
                for uid in units
            ]
            self.mae_history.append(float(np.mean(errs)))
        rolling_mae = float(np.mean(self.mae_history[-5:])) if self.mae_history else 0.0

        decisions, used_fallback = self.optimiser.optimise(
            step=step,
            predicted_heat=predicted_heat,
            fallback_heat={uid: self.decay_heat[uid] for uid in units},
            units=units,
            tiers=tiers,
            prediction_mae=rolling_mae,
        )
        self.last_used_fallback = used_fallback
        return decisions
