"""SQLite schema, versioned migrations, and connection management."""

from pathlib import Path
import sqlite3


SCHEMA_VERSION = 2

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (
    id TEXT PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    product_name TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    carrier TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'in_transit', 'delivered', 'exception', 'cancelled')),
    priority TEXT NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('low', 'normal', 'high')),
    target_min_c REAL NOT NULL,
    target_max_c REAL NOT NULL,
    eta_utc TEXT,
    delivered_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (target_min_c < target_max_c)
);

CREATE TABLE IF NOT EXISTS telemetry (
    id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    recorded_at TEXT NOT NULL,
    temperature_c REAL NOT NULL CHECK (temperature_c >= -80 AND temperature_c <= 80),
    humidity_percent REAL CHECK (humidity_percent >= 0 AND humidity_percent <= 100),
    door_open INTEGER NOT NULL DEFAULT 0 CHECK (door_open IN (0, 1)),
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shipments_status ON shipments(status);
CREATE INDEX IF NOT EXISTS idx_shipments_updated ON shipments(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_telemetry_shipment_time
    ON telemetry(shipment_id, recorded_at DESC);
"""

AUDIT_EVENTS_MIGRATION = """
-- Append-only operational history. ON DELETE RESTRICT prevents a shipment deletion
-- from silently removing the history associated with it.
CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(id) ON DELETE RESTRICT,
    event_type TEXT NOT NULL
        CHECK (event_type IN ('shipment.created', 'shipment.updated', 'telemetry.recorded')),
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'api-client',
    details_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_events_time
    ON audit_events(occurred_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_shipment_time
    ON audit_events(shipment_id, occurred_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_type_time
    ON audit_events(event_type, occurred_at DESC);

CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only');
END;
"""

MIGRATIONS = (
    (2, AUDIT_EVENTS_MIGRATION),
)


def connect(database_path: Path) -> sqlite3.Connection:
    """Open a configured connection; callers own and must close it."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_database(database_path: Path) -> None:
    """Create the baseline schema and apply pending migrations exactly once."""
    connection = connect(database_path)
    try:
        current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if current_version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {current_version} is newer than this "
                f"application supports ({SCHEMA_VERSION})."
            )

        # The baseline is idempotent and upgrades legacy databases created before
        # schema versioning was introduced (user_version=0).
        connection.executescript(BASE_SCHEMA)
        if current_version < 1:
            connection.execute("PRAGMA user_version = 1")
            connection.commit()
            current_version = 1

        for version, migration_sql in MIGRATIONS:
            if version <= current_version:
                continue
            try:
                connection.executescript(
                    "BEGIN IMMEDIATE;\n"
                    + migration_sql
                    + f"\nPRAGMA user_version = {version};\nCOMMIT;"
                )
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise
            current_version = version
    finally:
        connection.close()
