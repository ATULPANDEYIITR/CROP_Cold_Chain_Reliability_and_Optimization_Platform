"""Database migration and maintenance regression tests."""

import sqlite3
from pathlib import Path

import pytest

from src.crop_platform.database import BASE_SCHEMA, SCHEMA_VERSION, connect, initialize_database
from src.crop_platform.maintenance import backup_database, restore_database, verify_database
from scripts.backup_recovery_drill import run_drill
from src.crop_platform.services import create_shipment


def create_database_with_shipment(path, reference):
    initialize_database(path)
    connection = connect(path)
    try:
        item = create_shipment(
            connection,
            {
                "reference": reference,
                "product_name": "Test produce",
                "origin": "Cold store",
                "destination": "Distribution hub",
                "target_min_c": 2.0,
                "target_max_c": 8.0,
            },
        )
        return item["id"]
    finally:
        connection.close()


def test_unversioned_database_is_migrated_without_losing_shipments(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.executescript(BASE_SCHEMA)
    connection.execute(
        """
        INSERT INTO shipments (
            id, reference, product_name, origin, destination, carrier, status,
            priority, target_min_c, target_max_c, eta_utc, delivered_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "legacy-id", "LEGACY-001", "Existing produce", "Origin", "Destination",
            "", "in_transit", "normal", 2.0, 8.0, None, None, "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ),
    )
    connection.commit()
    connection.close()

    initialize_database(path)

    connection = connect(path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        row = connection.execute(
            "SELECT reference, status FROM shipments WHERE id = 'legacy-id'"
        ).fetchone()
        assert tuple(row) == ("LEGACY-001", "in_transit")
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='audit_events'"
        ).fetchone() is not None
    finally:
        connection.close()


def test_database_with_newer_schema_version_fails_closed(tmp_path):
    path = tmp_path / "future.db"
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA user_version = 999")
    connection.close()

    with pytest.raises(RuntimeError, match="newer than this application supports"):
        initialize_database(path)


def test_backup_verification_and_restore_preserve_target_safety_copy(tmp_path):
    source = tmp_path / "source.db"
    target = tmp_path / "target.db"
    snapshot = tmp_path / "backups" / "source-snapshot.sqlite"
    source_id = create_database_with_shipment(source, "SOURCE-001")
    target_id = create_database_with_shipment(target, "TARGET-001")

    backup_result = backup_database(source, snapshot)
    assert backup_result["integrity_check"] == "ok"
    assert backup_result["foreign_key_violations"] == 0
    assert verify_database(snapshot)["schema_version"] == SCHEMA_VERSION

    restored = restore_database(snapshot, target)
    assert restored["integrity_check"] == "ok"
    assert restored["restored_from"] == str(snapshot.resolve())
    assert restored["safety_backup"] is not None

    connection = connect(target)
    try:
        references = {
            row["reference"] for row in connection.execute("SELECT reference FROM shipments")
        }
        assert references == {"SOURCE-001"}
        assert connection.execute(
            "SELECT id FROM shipments WHERE reference = 'SOURCE-001'"
        ).fetchone()["id"] == source_id
    finally:
        connection.close()

    safety_path = Path(restored["safety_backup"])
    assert safety_path.is_file()
    safety_result = verify_database(safety_path)
    assert safety_result["integrity_check"] == "ok"
    connection = connect(safety_path)
    try:
        assert connection.execute(
            "SELECT id FROM shipments WHERE reference = 'TARGET-001'"
        ).fetchone()["id"] == target_id
    finally:
        connection.close()


def test_backup_refuses_to_overwrite_existing_snapshot(tmp_path):
    source = tmp_path / "source.db"
    snapshot = tmp_path / "snapshot.sqlite"
    create_database_with_shipment(source, "SOURCE-002")
    backup_database(source, snapshot)

    with pytest.raises(FileExistsError, match="already exists"):
        backup_database(source, snapshot)


def test_restore_rejects_invalid_snapshot_without_changing_target(tmp_path):
    target = tmp_path / "target.db"
    invalid_snapshot = tmp_path / "broken.sqlite"
    create_database_with_shipment(target, "PRESERVE-001")
    invalid_snapshot.write_bytes(b"not a SQLite database")

    with pytest.raises(sqlite3.DatabaseError):
        restore_database(invalid_snapshot, target)

    connection = connect(target)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM shipments WHERE reference = 'PRESERVE-001'"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_backup_rejects_the_live_database_as_its_own_destination(tmp_path):
    database = tmp_path / "same.db"
    create_database_with_shipment(database, "SAME-001")
    with pytest.raises(ValueError, match="must differ"):
        backup_database(database, database)


def test_verification_rejects_a_valid_but_non_crop_database(tmp_path):
    path = tmp_path / "empty.sqlite"
    connection = sqlite3.connect(path)
    connection.close()

    with pytest.raises(sqlite3.DatabaseError, match="missing required CROP table"):
        verify_database(path)


def test_restore_rejects_a_newer_schema_without_changing_target(tmp_path):
    source = tmp_path / "source.db"
    snapshot = tmp_path / "future-snapshot.sqlite"
    target = tmp_path / "target.db"
    create_database_with_shipment(source, "SOURCE-FUTURE")
    create_database_with_shipment(target, "KEEP-TARGET")
    backup_database(source, snapshot)

    connection = sqlite3.connect(snapshot)
    connection.execute("PRAGMA user_version = 999")
    connection.commit()
    connection.close()

    assert verify_database(snapshot)["application_compatible"] is False
    with pytest.raises(sqlite3.DatabaseError, match="newer than this application supports"):
        restore_database(snapshot, target)

    connection = connect(target)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM shipments WHERE reference = 'KEEP-TARGET'"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_non_destructive_backup_recovery_drill_verifies_data_and_keeps_live_db(tmp_path):
    database = tmp_path / "production-like.db"
    shipment_id = create_database_with_shipment(database, "DRILL-001")
    connection = connect(database)
    try:
        connection.execute(
            """
            INSERT INTO telemetry (
                id, shipment_id, recorded_at, temperature_c, humidity_percent,
                door_open, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "DRILL-TELEMETRY-001",
                shipment_id,
                "2026-12-26T08:00:00Z",
                4.5,
                70.0,
                0,
                "test",
                "2026-12-26T08:00:00Z",
            ),
        )
        connection.commit()
    finally:
        connection.close()

    result = run_drill(database)

    assert result["status"] == "passed"
    assert result["live_database_unchanged"] is True
    assert result["data_fingerprint_match"] is True
    assert result["verified_rows"] == {
        "shipments": 1,
        "telemetry": 1,
        "audit_events": 1,
    }
    connection = connect(database)
    try:
        assert connection.execute(
            "SELECT id FROM shipments WHERE id = ?",
            (shipment_id,),
        ).fetchone()["id"] == shipment_id
    finally:
        connection.close()
