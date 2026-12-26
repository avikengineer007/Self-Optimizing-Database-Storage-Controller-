"""Tests for Phase B PostgreSQL controller (unit tests, dry-run default, caveat)."""

from storage_controller.postgres.controller import PostgresStorageController


def test_postgres_dry_run_default_and_caveat():
    ctrl = PostgresStorageController(dsn="dbname=storage_ctrl user=ctrl_agent")
    assert ctrl.dry_run is True
    assert "Single physical disk" in ctrl.disk_caveat()

    rec = ctrl.move_partition("events_p0", "ts_hdd", "ts_nvme")
    assert rec.dry_run is True
    assert rec.status == "DRY_RUN_PLANNED"
    assert len(ctrl.history) == 1
    assert ctrl.rollback_last() is None
