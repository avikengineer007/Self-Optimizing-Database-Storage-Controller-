# Evaluation Report: Self-Optimizing Database Storage Controller

> **Note:** All results below are **SIMULATED** (Phase A). Phase B (PostgreSQL in Docker) runs in dry-run mode by default and uses logical tablespaces on a single physical disk; no hardware speed gains are claimed for Phase B.

## Workload: `ycsb` (SIMULATED)

| Policy | p50 (ms) | p95 (ms) | p99 (ms) | Fast-Tier Hit | Migrated (GB) | CPU (ms) | Adapt (steps) |
|---|---:|---:|---:|---:|---:|---:|---:|
| static | 8.6042 | 10.1042 | 10.1042 | 0.000 | 0.0 | 0.063 | - |
| lru | 0.1245 | 8.6042 | 10.1042 | 0.642 | 618.0 | 8.947 | - |
| lfu | 0.1245 | 8.6042 | 10.1042 | 0.641 | 140.0 | 10.028 | - |
| heat_score | 0.1245 | 8.6042 | 10.1042 | 0.633 | 404.0 | 11.384 | - |
| lightgbm_predictive | 0.1245 | 8.6042 | 10.1042 | 0.638 | 256.0 | 6829.411 | - |
| greedy_oracle_reference | 0.1245 | 8.6042 | 10.1042 | 0.639 | 558.0 | 36.75 | - |

## Workload: `shifting_hotspot` (SIMULATED)

| Policy | p50 (ms) | p95 (ms) | p99 (ms) | Fast-Tier Hit | Migrated (GB) | CPU (ms) | Adapt (steps) |
|---|---:|---:|---:|---:|---:|---:|---:|
| static | 8.6042 | 10.1042 | 10.1042 | 0.000 | 0.0 | 0.097 | 1 |
| lru | 0.6784 | 10.1042 | 10.1042 | 0.445 | 572.0 | 10.683 | - |
| lfu | 0.6784 | 8.6042 | 10.1042 | 0.446 | 314.0 | 11.185 | - |
| heat_score | 0.1845 | 8.6042 | 10.1042 | 0.605 | 434.0 | 12.621 | 33 |
| lightgbm_predictive | 0.1245 | 8.6042 | 10.1042 | 0.820 | 444.0 | 5590.965 | 8 |
| greedy_oracle_reference | 0.1245 | 1.1284 | 10.1042 | 0.867 | 824.0 | 41.304 | 6 |

## Workload: `daily_cycle` (SIMULATED)

| Policy | p50 (ms) | p95 (ms) | p99 (ms) | Fast-Tier Hit | Migrated (GB) | CPU (ms) | Adapt (steps) |
|---|---:|---:|---:|---:|---:|---:|---:|
| static | 8.6042 | 10.1042 | 10.1042 | 0.000 | 0.0 | 0.103 | - |
| lru | 8.6042 | 10.1042 | 10.1042 | 0.251 | 566.0 | 14.297 | - |
| lfu | 0.6784 | 8.6042 | 10.1042 | 0.284 | 144.0 | 10.939 | - |
| heat_score | 0.6784 | 10.1042 | 10.1042 | 0.286 | 184.0 | 22.149 | - |
| lightgbm_predictive | 0.6784 | 8.6042 | 10.1042 | 0.307 | 148.0 | 5650.431 | - |
| greedy_oracle_reference | 0.6784 | 8.6042 | 10.1042 | 0.442 | 718.0 | 33.743 | - |
