"""Safe offline SQLite backup, verification, and restore operations."""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from .database import SCHEMA_VERSION


def verify_database(database_path: Path) -> dict[str, Any]:
    """Run SQLite integrity and foreign-key checks without modifying the database."""
    path = Path(database_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database file does not exist: {path}")

    uri = path.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        integrity_rows = [row[0] for row in connection.execute("PRAGMA quick_check")]
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        schema_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        connection.close()

    if integrity_rows != ["ok"]:
        raise sqlite3.DatabaseError(
            "SQLite integrity check failed: " + "; ".join(integrity_rows)
        )
    if foreign_key_errors:
        raise sqlite3.DatabaseError(
            f"SQLite foreign-key check found {len(foreign_key_errors)} violation(s)."
        )
    missing_tables = {"shipments", "telemetry"} - table_names
    if missing_tables:
        raise sqlite3.DatabaseError(
            "Database is missing required CROP table(s): " + ", ".join(sorted(missing_tables))
        )

    return {
        "database": str(path),
        "integrity_check": "ok",
        "foreign_key_violations": 0,
        "schema_version": schema_version,
        "application_compatible": schema_version <= SCHEMA_VERSION,
        "size_bytes": path.stat().st_size,
    }


def _copy_database(source: Path, destination: Path) -> None:
    """Use SQLite's online backup API, including committed WAL content."""
    source_connection = sqlite3.connect(source, timeout=30)
    destination_connection = sqlite3.connect(destination, timeout=30)
    try:
        source_connection.backup(destination_connection)
        destination_connection.commit()
    finally:
        destination_connection.close()
        source_connection.close()


def backup_database(source_path: Path, destination_path: Path) -> dict[str, Any]:
    """Create a verified, non-overwriting SQLite snapshot."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if source == destination:
        raise ValueError("Backup destination must differ from the live database.")
    if not source.is_file():
        raise FileNotFoundError(f"Source database does not exist: {source}")
    if destination.exists():
        raise FileExistsError(f"Backup destination already exists: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        _copy_database(source, temporary)
        result = verify_database(temporary)
        # Hard-link publication is atomic and cannot overwrite a file created
        # after the initial existence check.
        os.link(temporary, destination)
        result["database"] = str(destination)
        result["size_bytes"] = destination.stat().st_size
        return result
    finally:
        temporary.unlink(missing_ok=True)
        Path(str(temporary) + "-wal").unlink(missing_ok=True)
        Path(str(temporary) + "-shm").unlink(missing_ok=True)


def restore_database(snapshot_path: Path, destination_path: Path) -> dict[str, Any]:
    """Restore a verified snapshot after creating a safety backup of any target.

    Stop the application before restoring. Replacing a database file while an
    application process has it open can produce split-brain connections.
    """
    snapshot = Path(snapshot_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if snapshot == destination:
        raise ValueError("Restore snapshot and destination must be different files.")

    snapshot_result = verify_database(snapshot)
    if not snapshot_result["application_compatible"]:
        raise sqlite3.DatabaseError(
            "Snapshot schema version is newer than this application supports."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)

    safety_backup: Path | None = None
    if destination.exists():
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        suffix = destination.suffix or ".sqlite"
        safety_backup = destination.with_name(
            f"{destination.stem}.pre-restore-{timestamp}{suffix}"
        )
        if safety_backup.exists():
            safety_backup = destination.with_name(
                f"{destination.stem}.pre-restore-{timestamp}-{uuid4().hex[:8]}{suffix}"
            )
        backup_database(destination, safety_backup)

    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.restore")
    try:
        _copy_database(snapshot, temporary)
        restored = verify_database(temporary)

        # WAL/SHM files belong to the previous database and must not be reused
        # with the newly restored main database file.
        Path(str(destination) + "-wal").unlink(missing_ok=True)
        Path(str(destination) + "-shm").unlink(missing_ok=True)
        os.replace(temporary, destination)

        return {
            **restored,
            "database": str(destination),
            "restored_from": str(snapshot),
            "snapshot_schema_version": snapshot_result["schema_version"],
            "safety_backup": str(safety_backup) if safety_backup else None,
        }
    finally:
        temporary.unlink(missing_ok=True)
        Path(str(temporary) + "-wal").unlink(missing_ok=True)
        Path(str(temporary) + "-shm").unlink(missing_ok=True)
