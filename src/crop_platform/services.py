"""Database-backed shipment and telemetry operations."""

import json
import sqlite3
from datetime import datetime, timedelta, UTC
from typing import Any
from uuid import uuid4

from .risk import evaluate_shipment


ALLOWED_TRANSITIONS = {
    "planned": {"in_transit", "exception", "cancelled"},
    "in_transit": {"delivered", "exception", "cancelled"},
    "exception": {"in_transit", "delivered", "cancelled"},
    "delivered": set(),
    "cancelled": set(),
}


class ConflictError(Exception):
    """A request conflicts with persisted business state."""


class NotFoundError(Exception):
    """A requested record does not exist."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _record_audit_event(
    connection: sqlite3.Connection,
    shipment_id: str,
    event_type: str,
    details: dict[str, Any],
) -> None:
    """Append one operational event in the caller's current transaction."""
    connection.execute(
        """
        INSERT INTO audit_events (id, shipment_id, event_type, occurred_at, actor, details_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid4()),
            shipment_id,
            event_type,
            to_iso(utc_now()),
            "api-client",
            json.dumps(details, sort_keys=True, separators=(",", ":"), allow_nan=False),
        ),
    )


def shipment_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def telemetry_from_row(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["door_open"] = bool(result["door_open"])
    return result


def create_shipment(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    now = to_iso(utc_now())
    shipment_id = str(uuid4())
    try:
        connection.execute(
            """
            INSERT INTO shipments (
                id, reference, product_name, origin, destination, carrier, status,
                priority, target_min_c, target_max_c, eta_utc, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shipment_id, data["reference"], data["product_name"], data["origin"],
                data["destination"], data.get("carrier", ""), data.get("status", "planned"),
                data.get("priority", "normal"), data["target_min_c"], data["target_max_c"],
                to_iso(data.get("eta_utc")), now, now,
            ),
        )
        _record_audit_event(
            connection,
            shipment_id,
            "shipment.created",
            {
                "reference": data["reference"],
                "status": data.get("status", "planned"),
                "priority": data.get("priority", "normal"),
                "target_min_c": data["target_min_c"],
                "target_max_c": data["target_max_c"],
            },
        )
        connection.commit()
    except sqlite3.IntegrityError as exc:
        connection.rollback()
        raise ConflictError("A shipment with that reference already exists.") from exc
    row = connection.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
    return shipment_from_row(row)


def get_shipment(connection: sqlite3.Connection, shipment_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
    if row is None:
        raise NotFoundError("Shipment not found.")
    return shipment_from_row(row)


def update_shipment(
    connection: sqlite3.Connection, shipment_id: str, changes: dict[str, Any]
) -> dict[str, Any]:
    """Update a shipment and append its audit event atomically."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        shipment = get_shipment(connection, shipment_id)
        current_status = shipment["status"]
        next_status = changes.get("status", current_status)
        if next_status is None:
            changes.pop("status", None)
            next_status = current_status
        if next_status != current_status and next_status not in ALLOWED_TRANSITIONS[current_status]:
            raise ConflictError(
                f"Shipment status cannot change from {current_status} to {next_status}."
            )

        updated_low = changes.get("target_min_c", shipment["target_min_c"])
        updated_high = changes.get("target_max_c", shipment["target_max_c"])
        if updated_low is None:
            updated_low = shipment["target_min_c"]
        if updated_high is None:
            updated_high = shipment["target_max_c"]
        if updated_low >= updated_high:
            raise ConflictError("The minimum temperature must remain lower than the maximum.")

        allowed = {"carrier", "status", "priority", "target_min_c", "target_max_c", "eta_utc"}
        filtered = {
            key: value
            for key, value in changes.items()
            if key in allowed and (value is not None or key == "eta_utc")
        }
        if not filtered:
            raise ConflictError("No editable fields were provided.")
        if "eta_utc" in filtered:
            filtered["eta_utc"] = to_iso(filtered["eta_utc"])

        before = {key: shipment.get(key) for key in filtered}
        assignments = [f"{key} = ?" for key in filtered]
        values = list(filtered.values())
        if next_status == "delivered" and current_status != "delivered":
            assignments.append("delivered_at = ?")
            values.append(to_iso(utc_now()))
        assignments.append("updated_at = ?")
        values.extend([to_iso(utc_now()), shipment_id])
        connection.execute(
            f"UPDATE shipments SET {', '.join(assignments)} WHERE id = ?",
            values,
        )
        updated = get_shipment(connection, shipment_id)
        _record_audit_event(
            connection,
            shipment_id,
            "shipment.updated",
            {
                "reference": shipment["reference"],
                "changed_fields": sorted(filtered),
                "before": before,
                "after": {key: updated.get(key) for key in filtered},
            },
        )
        connection.commit()
        return updated
    except Exception:
        connection.rollback()
        raise


def add_telemetry(
    connection: sqlite3.Connection, shipment_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    shipment = get_shipment(connection, shipment_id)
    recorded_at = data["recorded_at"].astimezone(UTC)
    if recorded_at > utc_now().replace(microsecond=0) + timedelta(minutes=5):
        raise ConflictError("Telemetry timestamp cannot be more than five minutes in the future.")
    telemetry_id = str(uuid4())
    created_at = to_iso(utc_now())
    connection.execute(
        """
        INSERT INTO telemetry (
            id, shipment_id, recorded_at, temperature_c, humidity_percent,
            door_open, source, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            telemetry_id, shipment_id, to_iso(recorded_at), data["temperature_c"],
            data.get("humidity_percent"), int(bool(data.get("door_open", False))),
            data.get("source", "manual"), created_at,
        ),
    )
    _record_audit_event(
        connection,
        shipment_id,
        "telemetry.recorded",
        {
            "reference": shipment["reference"],
            "telemetry_id": telemetry_id,
            "recorded_at": to_iso(recorded_at),
            "temperature_c": data["temperature_c"],
            "humidity_percent": data.get("humidity_percent"),
            "door_open": bool(data.get("door_open", False)),
            "source": data.get("source", "manual"),
        },
    )
    connection.commit()
    row = connection.execute("SELECT * FROM telemetry WHERE id = ?", (telemetry_id,)).fetchone()
    return telemetry_from_row(row)


def list_telemetry(
    connection: sqlite3.Connection, shipment_id: str, limit: int = 100
) -> list[dict[str, Any]]:
    get_shipment(connection, shipment_id)
    rows = connection.execute(
        """
        SELECT * FROM telemetry
        WHERE shipment_id = ?
        ORDER BY recorded_at DESC
        LIMIT ?
        """,
        (shipment_id, limit),
    ).fetchall()
    return [telemetry_from_row(row) for row in rows]


def get_risks(
    connection: sqlite3.Connection, shipments: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Evaluate many shipments with bounded, batched telemetry reads."""
    if not shipments:
        return {}

    readings_by_shipment: dict[str, list[dict[str, Any]]] = {}
    shipment_ids = [shipment["id"] for shipment in shipments]

    # Stay below SQLite builds configured with the traditional 999 bind-variable limit.
    for offset in range(0, len(shipment_ids), 900):
        batch = shipment_ids[offset : offset + 900]
        placeholders = ",".join("?" for _ in batch)
        rows = connection.execute(
            f"""
            SELECT shipment_id, recorded_at, temperature_c, humidity_percent, door_open
            FROM (
                SELECT
                    shipment_id,
                    recorded_at,
                    temperature_c,
                    humidity_percent,
                    door_open,
                    ROW_NUMBER() OVER (
                        PARTITION BY shipment_id
                        ORDER BY recorded_at DESC, id DESC
                    ) AS reading_rank
                FROM telemetry
                WHERE shipment_id IN ({placeholders})
            )
            WHERE reading_rank <= 500
            ORDER BY shipment_id, recorded_at ASC
            """,
            batch,
        ).fetchall()
        for row in rows:
            readings_by_shipment.setdefault(row["shipment_id"], []).append(
                telemetry_from_row(row)
            )

    return {
        shipment["id"]: evaluate_shipment(
            shipment, readings_by_shipment.get(shipment["id"], [])
        )
        for shipment in shipments
    }


def get_risk(connection: sqlite3.Connection, shipment: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one shipment using the same bounded batch implementation."""
    return get_risks(connection, [shipment])[shipment["id"]]


def list_shipments(
    connection: sqlite3.Connection,
    query: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if query:
        clauses.append("(reference LIKE ? OR product_name LIKE ? OR origin LIKE ? OR destination LIKE ?)")
        pattern = f"%{query}%"
        params.extend([pattern, pattern, pattern, pattern])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = connection.execute(
        f"SELECT COUNT(*) AS count FROM shipments {where}", params
    ).fetchone()["count"]
    rows = connection.execute(
        f"""
        SELECT * FROM shipments {where}
        ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END,
                 updated_at DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    return [shipment_from_row(row) for row in rows], total


def list_audit_events(
    connection: sqlite3.Connection,
    shipment_id: str | None = None,
    event_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Return newest audit events with optional filters and offset pagination."""
    clauses: list[str] = []
    params: list[Any] = []
    if shipment_id:
        clauses.append("shipment_id = ?")
        params.append(shipment_id)
    if event_type:
        clauses.append("event_type = ?")
        params.append(event_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = connection.execute(
        f"SELECT COUNT(*) AS count FROM audit_events {where}", params
    ).fetchone()["count"]
    rows = connection.execute(
        f"""
        SELECT id, shipment_id, event_type, occurred_at, actor, details_json
        FROM audit_events {where}
        ORDER BY occurred_at DESC, id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json"))
        items.append(item)
    return items, total
