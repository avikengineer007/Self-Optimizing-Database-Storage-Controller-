"""PostgreSQL prototype controller using pg_stat views, dry-run default, lock_timeout, and rollback."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any


@dataclass(frozen=True)
class PartitionMoveRecord:
    partition_name: str
    from_tablespace: str
    to_tablespace: str
    dry_run: bool
    duration_ms: float
    status: str


class PostgresStorageController:
    """Manages PostgreSQL partitioned tablespaces with dry-run default and lock_timeout."""

    def __init__(
        self,
        dsn: str,
        dry_run: bool = True,
        lock_timeout_ms: int = 500,
        single_physical_disk: bool = True,
    ) -> None:
        self.dsn = dsn
        self.dry_run = dry_run
        self.lock_timeout_ms = lock_timeout_ms
        self.single_physical_disk = single_physical_disk
        self.history: list[PartitionMoveRecord] = []

    def disk_caveat(self) -> str:
        if self.single_physical_disk:
            return (
                "WARNING: Single physical disk detected/assumed. Tablespaces are logical "
                "directories on the same disk; do NOT claim hardware speed gains."
            )
        return "Multiple physical disks configured."

    def collect_stats(self) -> list[dict[str, Any]]:
        """Collect partition access statistics from pg_stat_user_tables and pg_tables."""
        query = """
            SELECT
                s.relname AS partition_name,
                COALESCE(t.tablespace, 'pg_default') AS tablespace,
                s.seq_scan,
                s.idx_scan,
                s.n_tup_ins + s.n_tup_upd + s.n_tup_del AS writes,
                pg_relation_size(s.relid) AS size_bytes
            FROM pg_stat_user_tables s
            JOIN pg_tables t ON t.tablename = s.relname AND t.schemaname = s.schemaname
            WHERE s.relname LIKE 'events_p%'
            ORDER BY s.relname;
        """
        import psycopg2

        with psycopg2.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                cols = [d[0] for d in cur.description]
                return [dict(zip(cols, row)) for row in cur.fetchall()]

    def move_partition(
        self,
        partition_name: str,
        from_tablespace: str,
        to_tablespace: str,
        dry_run: bool | None = None,
    ) -> PartitionMoveRecord:
        """Move a partition to target tablespace with lock_timeout, or simulate in dry-run."""
        is_dry = self.dry_run if dry_run is None else dry_run
        if is_dry:
            rec = PartitionMoveRecord(
                partition_name=partition_name,
                from_tablespace=from_tablespace,
                to_tablespace=to_tablespace,
                dry_run=True,
                duration_ms=0.0,
                status="DRY_RUN_PLANNED",
            )
            self.history.append(rec)
            return rec

        import psycopg2
        from psycopg2 import sql

        t0 = time.perf_counter()
        import psycopg2

        with psycopg2.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("SET LOCAL lock_timeout = {}").format(
                        sql.Literal(f"{self.lock_timeout_ms}ms")
                    )
                )
                cur.execute(
                    sql.SQL("ALTER TABLE {} SET TABLESPACE {}").format(
                        sql.Identifier(partition_name),
                        sql.Identifier(to_tablespace),
                    )
                )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        rec = PartitionMoveRecord(
            partition_name=partition_name,
            from_tablespace=from_tablespace,
            to_tablespace=to_tablespace,
            dry_run=False,
            duration_ms=elapsed_ms,
            status="EXECUTED",
        )
        self.history.append(rec)
        return rec

    def rollback_last(self) -> PartitionMoveRecord | None:
        """Rollback the most recent executed partition move."""
        for rec in reversed(self.history):
            if not rec.dry_run and rec.status == "EXECUTED":
                return self.move_partition(
                    partition_name=rec.partition_name,
                    from_tablespace=rec.to_tablespace,
                    to_tablespace=rec.from_tablespace,
                    dry_run=False,
                )
        return None
