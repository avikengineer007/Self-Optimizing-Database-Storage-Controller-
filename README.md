# Self-Optimizing-Database-Storage-Controller-
User-space self-optimizing database storage controller that predicts hot data (LightGBM + heat-score fallback) and migrates partitions/extents across NVMe, SSD, and HDD tiers. Includes a workload simulator (YCSB/TPC-C), safety-guarded placement optimizer, Dockerized PostgreSQL prototype, FastAPI dashboard, and evaluation reports.
