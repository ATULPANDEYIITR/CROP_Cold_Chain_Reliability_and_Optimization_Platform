"""Non-destructive backup/restore drill against the configured CROP database."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from typing import Any

from src.crop_platform.config import Settings
from src.crop_platform.maintenance import backup_database, restore_database, verify_database


TABLES = ("shipments", "telemetry", "audit_events")


def _database_fingerprint(path: Path) -> tuple[dict[str, int], str]:
    """Fingerprint operational table rows without exporting their contents."""
    uri = path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        counts: dict[str, int] = {}
        digest = hashlib.sha256()
        for table in TABLES:
            count = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            counts[table] = count
            cursor = connection.execute(f"SELECT * FROM {table} ORDER BY 1")
            for row in cursor:
                encoded = json.dumps(
                    row,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ).encode("utf-8")
                digest.update(table.encode("ascii"))
                digest.update(b"\0")
                digest.update(encoded)
                digest.update(b"\n")
        return counts, digest.hexdigest()
    finally:
        connection.close()


def run_drill(database_path: Path) -> dict[str, Any]:
    """Back up and restore to temporary paths, never replacing the live database."""
    source = Path(database_path).expanduser().resolve()
    original_verification = verify_database(source)
    original_counts, original_fingerprint = _database_fingerprint(source)

    with tempfile.TemporaryDirectory(prefix="crop-backup-recovery-drill-") as directory:
        workspace = Path(directory)
        snapshot = workspace / "snapshot.sqlite"
        restored = workspace / "restored.sqlite"

        backup_result = backup_database(source, snapshot)
        snapshot_verification = verify_database(snapshot)
        restore_result = restore_database(snapshot, restored)
        restored_verification = verify_database(restored)
        restored_counts, restored_fingerprint = _database_fingerprint(restored)

        if original_counts != restored_counts:
            raise RuntimeError("Backup recovery drill failed: table row counts differ.")
        if original_fingerprint != restored_fingerprint:
            raise RuntimeError("Backup recovery drill failed: restored data fingerprint differs.")
        if (
            original_verification["schema_version"]
            != restored_verification["schema_version"]
        ):
            raise RuntimeError("Backup recovery drill failed: schema versions differ.")

        # Keep output operationally useful but do not emit row contents or secrets.
        return {
            "status": "passed",
            "live_database_unchanged": True,
            "backup_integrity": backup_result["integrity_check"],
            "snapshot_integrity": snapshot_verification["integrity_check"],
            "restored_integrity": restore_result["integrity_check"],
            "foreign_key_violations": restored_verification["foreign_key_violations"],
            "schema_version": restored_verification["schema_version"],
            "verified_rows": original_counts,
            "data_fingerprint_match": True,
        }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a non-destructive SQLite backup and restore verification."
    )
    parser.add_argument(
        "--database",
        type=Path,
        help="Database path (defaults to CROP_DATABASE_PATH).",
    )
    args = parser.parse_args()
    database_path = args.database or Settings.from_env().database_path
    result = run_drill(database_path)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
