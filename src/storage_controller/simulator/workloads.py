"""Deterministic workload generators and SNIA IOTTA trace checker."""

from __future__ import annotations

import csv
from enum import Enum
from pathlib import Path

import numpy as np

from storage_controller.models import AccessEvent


class WorkloadType(str, Enum):
    YCSB = "ycsb"
    TPCC = "tpcc"
    SHIFTING_HOTSPOT = "shifting_hotspot"
    DAILY_CYCLE = "daily_cycle"
    FULL_SCAN = "full_scan"


def check_snia_msr_trace(trace_path: str | Path | None = None) -> dict[str, str | bool]:
    """Check availability and licence status of SNIA IOTTA MSR Cambridge block traces.

    MSR Cambridge traces are distributed via the SNIA IOTTA repository under SNIA's
    trace licence/terms of use. They are not bundled in this repo; users may supply
    a local CSV path if they have obtained the trace under SNIA's terms.
    """
    if trace_path is None:
        return {
            "available": False,
            "source": "SNIA IOTTA (MSR Cambridge)",
            "licence_note": (
                "Not bundled. Requires accepting SNIA IOTTA trace terms of use "
                "and downloading from iotta.snia.org."
            ),
        }
    p = Path(trace_path)
    return {
        "available": p.exists() and p.is_file(),
        "path": str(p),
        "source": "SNIA IOTTA (MSR Cambridge)",
        "licence_note": "User-supplied local trace under SNIA IOTTA terms.",
    }


def load_msr_csv_trace(
    trace_path: str | Path, unit_ids: list[str], max_events: int = 50000
) -> list[AccessEvent]:
    """Load a local MSR Cambridge-style CSV trace (Timestamp,Hostname,DiskNumber,Type,Offset,Size,ResponseTime)."""
    events: list[AccessEvent] = []
    n_units = len(unit_ids)
    with open(trace_path, newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        for idx, row in enumerate(reader):
            if idx >= max_events or len(row) < 6:
                break
            op_raw = row[3].strip().lower()
            op_type = "write" if "write" in op_raw else "read"
            offset = int(row[4])
            size_kb = max(4.0, int(row[5]) / 1024.0)
            unit_idx = (offset // (1024 * 1024)) % n_units
            step = idx // 250
            events.append(
                AccessEvent(
                    step=step,
                    unit_id=unit_ids[unit_idx],
                    op_type=op_type,
                    io_size_kb=size_kb,
                    time_of_day_hour=(step % 24) * 1.0,
                )
            )
    return events


def generate_workload(
    workload_type: WorkloadType,
    unit_ids: list[str],
    steps: int = 200,
    ops_per_step: int = 250,
    seed: int = 42,
    io_size_kb: float = 16.0,
) -> tuple[list[list[AccessEvent]], int | None]:
    """Generate per-step access events and optional shift_step."""
    rng = np.random.default_rng(seed)
    n = len(unit_ids)
    per_step: list[list[AccessEvent]] = []
    shift_step: int | None = steps // 2 if workload_type == WorkloadType.SHIFTING_HOTSPOT else None

    for step in range(steps):
        hour = (step % 24) * 1.0
        events: list[AccessEvent] = []

        if workload_type == WorkloadType.YCSB:
            # Zipf-like probabilities
            ranks = np.arange(1, n + 1, dtype=float)
            probs = (1.0 / (ranks ** 1.15))
            probs /= probs.sum()
            chosen = rng.choice(n, size=ops_per_step, p=probs)
            for idx in chosen:
                op = "write" if rng.random() < 0.2 else "read"
                events.append(AccessEvent(step, unit_ids[idx], op, io_size_kb, hour))

        elif workload_type == WorkloadType.TPCC:
            # Hot order/stock units (first 20%) with 45% writes
            hot_count = max(1, n // 5)
            probs = np.full(n, 0.15 / max(1, n - hot_count))
            probs[:hot_count] = 0.85 / hot_count
            probs /= probs.sum()
            chosen = rng.choice(n, size=ops_per_step, p=probs)
            for idx in chosen:
                op = "write" if rng.random() < 0.45 else "read"
                events.append(AccessEvent(step, unit_ids[idx], op, io_size_kb, hour))

        elif workload_type == WorkloadType.SHIFTING_HOTSPOT:
            # First half: units 0..k-1 hot; second half: units n//2 .. n//2+k-1 hot
            hot_count = max(1, n // 6)
            probs = np.full(n, 0.10 / max(1, n - hot_count))
            if step < (shift_step or steps // 2):
                probs[:hot_count] = 0.90 / hot_count
            else:
                start = n // 2
                probs[start : start + hot_count] = 0.90 / hot_count
            probs /= probs.sum()
            chosen = rng.choice(n, size=ops_per_step, p=probs)
            for idx in chosen:
                op = "write" if rng.random() < 0.25 else "read"
                events.append(AccessEvent(step, unit_ids[idx], op, io_size_kb, hour))

        elif workload_type == WorkloadType.DAILY_CYCLE:
            # Daytime (8-18h) favors first 25% units; night favors next 25%
            hot_count = max(1, n // 4)
            probs = np.full(n, 0.15 / max(1, n - hot_count))
            if 8 <= hour <= 18:
                probs[:hot_count] = 0.85 / hot_count
            else:
                probs[hot_count : 2 * hot_count] = 0.85 / hot_count
            probs /= probs.sum()
            intensity = int(ops_per_step * (0.6 + 0.4 * np.sin(2 * np.pi * hour / 24.0) ** 2))
            chosen = rng.choice(n, size=max(10, intensity), p=probs)
            for idx in chosen:
                op = "write" if rng.random() < 0.3 else "read"
                events.append(AccessEvent(step, unit_ids[idx], op, io_size_kb, hour))

        elif workload_type == WorkloadType.FULL_SCAN:
            # Every 10th step is a full sequential scan; otherwise skewed reads
            if step % 10 == 0:
                for idx in range(n):
                    for _ in range(max(1, ops_per_step // n)):
                        events.append(AccessEvent(step, unit_ids[idx], "scan", io_size_kb * 4, hour))
            else:
                hot_count = max(1, n // 6)
                probs = np.full(n, 0.10 / max(1, n - hot_count))
                probs[:hot_count] = 0.90 / hot_count
                probs /= probs.sum()
                chosen = rng.choice(n, size=ops_per_step, p=probs)
                for idx in chosen:
                    events.append(AccessEvent(step, unit_ids[idx], "read", io_size_kb, hour))

        per_step.append(events)

    return per_step, shift_step
