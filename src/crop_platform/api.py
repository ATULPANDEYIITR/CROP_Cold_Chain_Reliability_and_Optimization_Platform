"""FastAPI application and HTTP boundary for CROP."""

import logging
import secrets
import sqlite3
from collections.abc import Generator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .database import SCHEMA_VERSION, connect, initialize_database
from .schemas import (
    AuditEventType,
    RiskLevel,
    ShipmentCreate,
    ShipmentUpdate,
    TelemetryCreate,
)
from .services import (
    ConflictError,
    NotFoundError,
    add_telemetry,
    create_shipment,
    get_risk,
    get_risks,
    get_shipment,
    list_audit_events,
    list_shipments,
    list_telemetry,
    update_shipment,
)


LOGGER = logging.getLogger("crop_platform")
STATUSES = {"planned", "in_transit", "delivered", "exception", "cancelled"}
STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings.from_env()
    configured.validate()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_database(configured.database_path)
        LOGGER.info("CROP database initialized")
        yield

    app = FastAPI(
        title="CROP Cold Chain Operations API",
        description=(
            "Shipment visibility, temperature telemetry, and transparent operational "
            "risk triage. Risk outputs are advisory heuristics, not food-safety certification."
        ),
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = configured

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return safe validation details without echoing invalid request values."""
        details = [
            {
                key: error[key]
                for key in ("type", "loc", "msg")
                if key in error
            }
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": details})

    def database() -> Generator[sqlite3.Connection, None, None]:
        connection = connect(configured.database_path)
        try:
            yield connection
        finally:
            connection.close()

    def write_access(
        request: Request, x_api_key: str | None = Header(default=None)
    ) -> None:
        active_settings: Settings = request.app.state.settings
        expected = active_settings.api_key
        if expected and (
            x_api_key is None or not secrets.compare_digest(x_api_key, expected)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A valid X-API-Key header is required for write operations.",
            )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        supplied_key = request.headers.get("x-api-key")
        if (
            request.url.path.startswith("/api/")
            and configured.api_key
            and (supplied_key is None or not secrets.compare_digest(supplied_key, configured.api_key))
        ):
            response = JSONResponse(
                status_code=401,
                content={"detail": "A valid X-API-Key header is required for API access."},
            )
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health/live", tags=["system"])
    def liveness():
        """Process liveness probe; intentionally does not depend on the database."""
        return {"status": "ok", "service": "crop-cold-chain-platform"}

    @app.get("/health/ready", tags=["system"])
    def readiness(connection: Annotated[sqlite3.Connection, Depends(database)]):
        """Readiness probe: require an intact database at the expected schema version."""
        try:
            integrity = connection.execute("PRAGMA quick_check(1)").fetchone()[0]
            schema_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        except sqlite3.DatabaseError as exc:
            raise HTTPException(status_code=503, detail="Database readiness check failed.") from exc
        if integrity != "ok" or schema_version != SCHEMA_VERSION:
            raise HTTPException(
                status_code=503,
                detail="Database is not ready or requires a supported schema migration.",
            )
        return {
            "status": "ok",
            "service": "crop-cold-chain-platform",
            "schema_version": schema_version,
        }

    @app.get("/health", tags=["system"])
    def health(connection: Annotated[sqlite3.Connection, Depends(database)]):
        """Backward-compatible database-backed health endpoint."""
        connection.execute("SELECT 1").fetchone()
        return {
            "status": "ok",
            "service": "crop-cold-chain-platform",
            "version": "1.0.0",
            "schema_version": SCHEMA_VERSION,
        }

    @app.get("/api/v1/dashboard", tags=["operations"])
    def dashboard(connection: Annotated[sqlite3.Connection, Depends(database)]):
        shipment_counts = connection.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status IN ('in_transit', 'exception') THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN status = 'in_transit' THEN 1 ELSE 0 END) AS in_transit,
                SUM(CASE WHEN status = 'exception' THEN 1 ELSE 0 END) AS exceptions,
                SUM(CASE WHEN status = 'planned' THEN 1 ELSE 0 END) AS planned
            FROM shipments
            """
        ).fetchone()
        telemetry_counts = connection.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN t.temperature_c < s.target_min_c
                              OR t.temperature_c > s.target_max_c THEN 1 ELSE 0 END) AS excursions
            FROM telemetry t
            JOIN shipments s ON s.id = t.shipment_id
            """
        ).fetchone()
        total_readings = telemetry_counts["total"] or 0
        excursion_readings = telemetry_counts["excursions"] or 0
        compliance = (
            round(100 * (total_readings - excursion_readings) / total_readings, 1)
            if total_readings
            else None
        )
        recent_rows, _ = list_shipments(connection, limit=1000)
        recent_risks = get_risks(connection, recent_rows)
        recent = [
            {**shipment, "risk": recent_risks[shipment["id"]]}
            for shipment in recent_rows
        ]
        attention = [
            item for item in recent
            if item["risk"]["level"] in {"moderate", "high", "critical"}
        ]
        attention.sort(key=lambda item: item["risk"]["score"] or 0, reverse=True)
        return {
            "metrics": {
                "total_shipments": shipment_counts["total"] or 0,
                "active_shipments": shipment_counts["active"] or 0,
                "in_transit_shipments": shipment_counts["in_transit"] or 0,
                "exception_shipments": shipment_counts["exceptions"] or 0,
                "planned_shipments": shipment_counts["planned"] or 0,
                "telemetry_readings": total_readings,
                "excursion_readings": excursion_readings,
                "temperature_compliance_pct": compliance,
                "shipments_needing_attention": len(attention),
            },
            "recent_shipments": recent[:8],
            "attention_queue": attention[:8],
            "attention_count": len(attention),
            "risk_method": "CROP-RISK-HEURISTIC-v1",
        }

    @app.get("/api/v1/shipments", tags=["shipments"])
    def shipments(
        connection: Annotated[sqlite3.Connection, Depends(database)],
        q: str | None = Query(default=None, max_length=100),
        status_filter: str | None = Query(default=None, alias="status"),
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        if status_filter and status_filter not in STATUSES:
            raise HTTPException(status_code=422, detail="Unsupported shipment status.")
        items, total = list_shipments(
            connection, query=q, status=status_filter, limit=limit, offset=offset
        )
        risk_by_id = get_risks(connection, items)
        return {
            "items": [
                {**item, "risk": risk_by_id[item["id"]]}
                for item in items
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.post(
        "/api/v1/shipments",
        status_code=status.HTTP_201_CREATED,
        tags=["shipments"],
        dependencies=[Depends(write_access)],
    )
    def create_shipment_route(
        payload: ShipmentCreate,
        connection: Annotated[sqlite3.Connection, Depends(database)],
    ):
        try:
            item = create_shipment(connection, payload.model_dump())
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**item, "risk": get_risk(connection, item)}

    @app.get("/api/v1/shipments/{shipment_id}", tags=["shipments"])
    def shipment_detail(
        shipment_id: str, connection: Annotated[sqlite3.Connection, Depends(database)]
    ):
        try:
            item = get_shipment(connection, shipment_id)
            readings = list_telemetry(connection, shipment_id, limit=100)
            activity, _ = list_audit_events(
                connection, shipment_id=shipment_id, limit=10, offset=0
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            **item,
            "risk": get_risk(connection, item),
            "telemetry": readings,
            "audit_events": activity,
        }

    @app.patch(
        "/api/v1/shipments/{shipment_id}",
        tags=["shipments"],
        dependencies=[Depends(write_access)],
    )
    def patch_shipment(
        shipment_id: str,
        payload: ShipmentUpdate,
        connection: Annotated[sqlite3.Connection, Depends(database)],
    ):
        try:
            item = update_shipment(
                connection, shipment_id, payload.model_dump(exclude_unset=True)
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {**item, "risk": get_risk(connection, item)}

    @app.post(
        "/api/v1/shipments/{shipment_id}/telemetry",
        status_code=status.HTTP_201_CREATED,
        tags=["telemetry"],
        dependencies=[Depends(write_access)],
    )
    def ingest_telemetry(
        shipment_id: str,
        payload: TelemetryCreate,
        connection: Annotated[sqlite3.Connection, Depends(database)],
    ):
        try:
            return add_telemetry(
                connection, shipment_id, payload.model_dump()
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get(
        "/api/v1/shipments/{shipment_id}/telemetry", tags=["telemetry"]
    )
    def shipment_telemetry(
        shipment_id: str,
        connection: Annotated[sqlite3.Connection, Depends(database)],
        limit: int = Query(default=100, ge=1, le=500),
    ):
        try:
            items = list_telemetry(connection, shipment_id, limit)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/audit-events", tags=["operations"])
    def audit_events(
        connection: Annotated[sqlite3.Connection, Depends(database)],
        shipment_id: str | None = Query(default=None, min_length=1, max_length=36),
        event_type: Annotated[AuditEventType | None, Query()] = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        items, total = list_audit_events(
            connection,
            shipment_id=shipment_id,
            event_type=event_type,
            limit=limit,
            offset=offset,
        )
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    @app.get("/api/v1/recommendations", tags=["operations"])
    def recommendations(
        connection: Annotated[sqlite3.Connection, Depends(database)],
        level: Annotated[RiskLevel | None, Query()] = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        # Risk scoring is CPU- and I/O-bounded to a documented candidate window.
        candidates, _ = list_shipments(connection, limit=1000)
        eligible = [
            item for item in candidates
            if item["status"] not in {"delivered", "cancelled"}
        ]
        risk_by_id = get_risks(connection, eligible)
        matches = []
        for item in eligible:
            risk = risk_by_id[item["id"]]
            include = (
                risk["level"] == level
                if level is not None
                else risk["level"] in {"moderate", "high", "critical", "unknown"}
            )
            if include:
                matches.append({
                    "shipment_id": item["id"],
                    "reference": item["reference"],
                    "risk": risk,
                })
        return {
            "items": matches[offset : offset + limit],
            "total": len(matches),
            "limit": limit,
            "offset": offset,
            "evaluated_shipments": len(candidates),
        }

    app.mount("/assets", StaticFiles(directory=STATIC_DIR), name="assets")
    return app


app = create_app()
