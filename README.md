# CROP — Cold-chain Reliability and Optimization Platform

CROP is a self-contained operations control tower for cold-chain shipments. It provides shipment visibility, temperature telemetry capture, temperature-band compliance metrics, transparent risk triage, and operator-facing recommendations.

The initial release is a single-instance FastAPI application with SQLite persistence and a responsive browser interface. It has no paid-service dependency and does not require a frontend build step.

## What it does

- **Shipment register:** create and search shipments, set the carrier, route, priority, ETA, and permitted temperature band.
- **Temperature telemetry:** record temperature, optional humidity, door-open state, timestamp, and source against a shipment.
- **Cold-chain compliance:** calculate the percentage of recorded samples inside the shipment's configured temperature band.
- **Risk queue:** assess recorded samples using a deterministic, explainable heuristic and prioritise shipments for operator review.
- **Operational history:** retain append-only shipment creation, shipment update, and telemetry-ingestion events; inspect recent activity from shipment details or the audit API.
- **Shipment lifecycle:** move shipments through validated states and retain delivery timestamps.
- **Operations dashboard:** show live counts, the recent shipment register, temperature compliance, and risk factors.
- **API protection:** optionally require an API key for all API routes; production mode requires it.
- **Portable deployment:** run locally with Python or as a non-root Docker container with persistent storage.

CROP does not fabricate operational records. A new database is empty until shipments and telemetry are recorded. Synthetic records are available only through the explicit demo seeding command.

## Quick start

Requirements: Python 3.11 or newer.

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The service health endpoint is [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health), and the OpenAPI schema is available at `/api/openapi.json`.

The local entry point binds to loopback. For container deployment, the container command binds to all interfaces inside the container.

## Configuration

The application reads the following environment variables. It does not automatically load a `.env` file; use your shell environment or Docker Compose.

| Variable | Default | Description |
|---|---|---|
| `CROP_ENV` | `development` | `development`, `test`, or `production`. |
| `CROP_DATABASE_PATH` | `data/crop.db` | SQLite database file path. |
| `CROP_API_KEY` | unset | Optional in development; required in production. Must contain at least 24 characters. |

Example PowerShell configuration:

```powershell
$env:CROP_ENV = "development"
$env:CROP_DATABASE_PATH = "data/crop.db"
$env:CROP_API_KEY = "replace-with-a-random-secret-of-at-least-24-characters"
python main.py
```

Example macOS / Linux configuration:

```bash
export CROP_ENV=development
export CROP_DATABASE_PATH=data/crop.db
export CROP_API_KEY='replace-with-a-random-secret-of-at-least-24-characters'
python main.py
```

When `CROP_API_KEY` is set, requests to `/api/*` require the `X-API-Key` header. The liveness and readiness endpoints are intentionally excluded so container orchestrators can probe the service without an API key. The dashboard's **API settings** dialog holds the key in the browser tab's session storage; it is not written to the repository or database.

For any shared or production environment:

1. Set `CROP_ENV=production`.
2. Set a unique, randomly generated `CROP_API_KEY` of at least 24 characters.
3. Put the service behind HTTPS and a trusted reverse proxy or private network.
4. Restrict network access to the service and protect database backups.
5. Rotate the shared key after staff or system access changes.

The initial release uses a single shared API key, not individual user accounts or role-based access control. Audit events therefore identify the actor only as `api-client`, not as a named operator. Add an identity provider and a managed database before exposing a multi-user, multi-replica deployment to the public internet.

## Use the dashboard

1. Create a shipment with a unique reference, product, origin, destination, temperature band, and optional ETA.
2. Open the shipment details and record a temperature reading.
3. Review the latest sample, risk factors, and suggested operator actions.
4. Update the shipment status as the movement progresses.
5. Use search and the status filter to narrow the shipment register.

Allowed shipment statuses are `planned`, `in_transit`, `exception`, `delivered`, and `cancelled`. Status transitions are validated; delivered and cancelled shipments are terminal.

Shipment details include the latest 10 operational events. Each successful create, update, or telemetry-ingestion transaction writes its corresponding event before commit, so the business change and its history record succeed or fail together. Events are append-only within the application database; this is not tamper-proof storage against a database administrator or host compromise. The recorded actor is `api-client` because the current shared-key model cannot identify individual operators.

### Optional synthetic demo data

To populate an empty local database for a demonstration:

```bash
python -m scripts.seed_demo
```

The script refuses to seed a database that already contains shipments. All generated records use DEMO references and telemetry source `demo`. Do not treat these records as operational evidence.

## Risk scoring and metric definitions

CROP uses `CROP-RISK-HEURISTIC-v1`. The score is a bounded operational prioritisation heuristic, not a predictive model and not a food-safety, shelf-life, or product-disposition decision.

| Component | Contribution |
|---|---:|
| Share of recorded samples outside the configured band | Up to 40 points |
| Maximum observed deviation, scaled to the configured band width | Up to 25 points |
| Latest sample outside the band | +20 points |
| Latest sample reports an open door | +5 points |
| ETA passed while shipment remains in transit | +15 points |

The final score is capped at 100. Levels are Low (0–24), Moderate (25–49), High (50–74), and Critical (75–100). A shipment without telemetry has a null score and an Unknown level; it is not silently treated as safe.

Recommendations are rule-based prompts for an operator to investigate. Follow approved site procedures, validated sensor practices, and qualified food-safety guidance. CROP never issues an automatic refrigeration command, changes a route, or determines whether a product can be released.

**Metric definitions:** temperature compliance is the proportion of stored telemetry samples within their shipment's configured band. It is sample-count weighted, not time weighted. The risk engine evaluates up to the latest 500 readings per shipment. The dashboard risk/attention queue and recommendations endpoint evaluate at most the latest 1,000 shipments by priority and update time; the recommendations response exposes `evaluated_shipments` so this candidate bound is visible. The headline shipment and telemetry counts are database-wide.

## API

All API responses are JSON. When an API key is configured, pass `X-API-Key: <key>` on all `/api/*` requests.

The recommendations endpoint returns unknown and moderate-or-higher risk shipments by default. Supply `level=low`, `level=moderate`, `level=high`, `level=critical`, or `level=unknown` to filter to a specific level. Results support offset pagination with `limit` (maximum 100) and `offset`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Backward-compatible database-backed health check; no API key required. |
| GET | `/health/live` | Process liveness probe without a database dependency. |
| GET | `/health/ready` | Database integrity and schema readiness probe. |
| GET | `/api/openapi.json` | OpenAPI schema. |
| GET | `/api/v1/dashboard` | Operational metrics and attention queue. |
| GET | `/api/v1/shipments` | List/search shipments; supports `q`, `status`, `limit`, `offset`. |
| POST | `/api/v1/shipments` | Create a shipment. |
| GET | `/api/v1/shipments/{id}` | Shipment, risk assessment, and recent telemetry. |
| PATCH | `/api/v1/shipments/{id}` | Update carrier, status, priority, temperature band, or ETA. |
| POST | `/api/v1/shipments/{id}/telemetry` | Ingest a temperature reading. |
| GET | `/api/v1/shipments/{id}/telemetry` | List telemetry readings. |
| GET | `/api/v1/recommendations` | Shipments with unknown or elevated risk assessments; supports `level`, `limit`, and `offset`. |
| GET | `/api/v1/audit-events` | Append-only operational history; supports `shipment_id`, `event_type`, `limit`, and `offset`. |

Example shipment payload:

```json
{
  "reference": "SHP-2026-001",
  "product_name": "Chilled produce",
  "origin": "Cold Store A",
  "destination": "Distribution Hub B",
  "carrier": "Example Carrier",
  "priority": "high",
  "target_min_c": 2,
  "target_max_c": 8,
  "eta_utc": "2026-12-25T10:00:00Z"
}
```

Example telemetry payload:

```json
{
  "temperature_c": 4.5,
  "humidity_percent": 70,
  "door_open": false,
  "source": "sensor-gateway-01"
}
```

Datetime inputs must include a timezone. A sensor timestamp more than five minutes in the future is rejected. Temperature and humidity values are range checked, and shipment references must be unique.

## Architecture

```text
Browser dashboard (static HTML / CSS / JavaScript)
                       |
                       v
                FastAPI HTTP API
          validation | API-key guard | headers
                       |
              domain / risk services
                       |
                       v
              SQLite (WAL + indexes)
       shipments | telemetry | audit events
```

Key modules:

- `src/crop_platform/api.py`: HTTP routes, middleware, application factory.
- `config.py`: environment-backed configuration and production checks.
- `database.py`: versioned SQLite schema migrations, foreign keys, indexes, append-only audit guards, and connections.
- `maintenance.py`: verified online SQLite backup, integrity checks, and offline restore with a safety copy.
- `schemas.py`: request validation and timezone normalization.
- `services.py`: shipment lifecycle and persistence operations.
- `risk.py`: versioned heuristic and operator recommendations.
- `static/`: accessible responsive dashboard assets.
- `scripts/seed_demo.py`: explicit synthetic demo-data generator.
- `scripts/backup_recovery_drill.py`: non-destructive live-database backup/restore verification.

SQLite is suitable for this single-instance deployment profile. The application tracks its database schema with `PRAGMA user_version` and applies ordered, idempotent migrations on startup; existing unversioned databases are upgraded without dropping shipment or telemetry records. Back up the database before deploying an application upgrade. Use a managed relational database before scaling to multiple application replicas or high-volume telemetry ingestion. The initial release does not include a vendor IoT adapter, geospatial route solver, notification provider, or automated control-plane integration.

## Tests and code quality

Install the development dependencies and run:

```bash
ruff check .
pytest -q
python -m compileall -q main.py src tests scripts
```

The test suite covers empty-state behaviour, API-key enforcement, shipment validation and conflicts, telemetry ingestion, excursion scoring, status transitions, schema upgrades, backup/restore safety, and future timestamps. CI also builds the container, starts it in production mode with a temporary API key, waits for readiness, runs read-only application smoke checks, and performs a non-destructive database backup/recovery drill inside the container.

## Database backup, verification, and restore

Run maintenance commands from the repository root with the same `CROP_DATABASE_PATH` used by the application. The backup command uses SQLite's online backup API, so committed WAL data is included. Backups are verified before being published and existing destinations are never overwritten.

Create a timestamped backup:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
python -m scripts.db_maintenance backup --destination "backups/crop-$stamp.sqlite"
```

Verify a snapshot or the live database:

```powershell
python -m scripts.db_maintenance verify --database "backups/crop-20261226-120000.sqlite"
```

Restore only during a maintenance window after stopping the application:

```powershell
docker compose stop crop
python -m scripts.db_maintenance restore --snapshot "backups/crop-20261226-120000.sqlite"
python -m scripts.db_maintenance verify
docker compose up -d crop
python -m scripts.smoke_test --base-url http://127.0.0.1:8000
```

When restoring over an existing database, the command automatically creates a timestamped `.pre-restore` safety snapshot first. Store backups outside the container volume, restrict access, encrypt them using your organization's approved storage controls, and test restores regularly. A successful SQLite integrity check does not prove that the backup is recent enough or that the application-level data is correct.

## Deployment smoke test

After starting the application, run the read-only smoke test. Set `CROP_API_KEY` in the shell for a protected deployment:

```powershell
$env:CROP_API_KEY = "your-configured-api-key"
python -m scripts.smoke_test --base-url http://127.0.0.1:8000
```

It checks the dashboard HTML and static assets, process liveness, database readiness, and the protected dashboard API. It does not create or modify operational records.

A complete single-host deployment topology, HTTPS reverse-proxy expectations, backup/restore procedure, upgrade sequence, and production acceptance checklist are documented in [DEPLOYMENT.md](DEPLOYMENT.md).

## Render deployment

The repository includes a Render Blueprint at `render.yaml`. It describes a Docker web service in Singapore with a persistent `/app/data` disk, readiness checks, a generated API key, and automatic deploys disabled. The service is deliberately configured as a single instance because the application currently uses SQLite.

Render's free web services have ephemeral filesystems and cannot attach persistent disks. A paid service is required for this deployment profile. The current Blueprint uses the Starter compute plan and a 10 GB disk; check the live [Render pricing](https://render.com/pricing) before approving deployment. See [DEPLOYMENT.md](DEPLOYMENT.md) for the deployment sequence and operational limits.

After the Render service is live, set or confirm the generated `CROP_API_KEY` in the Render Environment page, run the smoke test against the public service URL, and run a non-destructive database recovery drill:

```bash
CROP_BASE_URL=https://<your-service>.onrender.com \
CROP_API_KEY='<the configured key>' \
python -m scripts.smoke_test

# Run inside the deployed service using its Render console or connected deployment tool:
python -m scripts.backup_recovery_drill
```

The recovery drill snapshots the live SQLite database to a temporary path, restores it to a second temporary database, and compares row counts and SHA-256 fingerprints for shipments, telemetry, and audit events. It does not replace the live database or print operational row contents.

## Docker deployment

Docker Engine and the Docker Compose plugin are required. Provide a strong API key in the shell before starting:

```bash
export CROP_API_KEY='replace-with-a-random-secret-of-at-least-24-characters'
docker compose up --build -d
docker compose ps
docker compose logs -f crop
```

The Compose service runs in production mode, as a non-root user, with a read-only container filesystem, a named persistent database volume, bounded JSON-file logs, and a readiness health check. Its host port is bound to loopback by default so a reverse proxy on the same host can provide HTTPS without exposing the application port directly. Set `CROP_PORT` to change the loopback port. Put a trusted HTTPS reverse proxy in front of the service and use the database maintenance commands above for verified backups and restores.

## CI

GitHub Actions runs Ruff, the test suite, Python bytecode compilation, and a Docker image build on pushes and pull requests to `main`. Dependabot is configured to check Python and GitHub Actions dependencies weekly. CI configuration is not evidence that a workflow has passed; inspect the repository's Actions tab for actual run results.

## Troubleshooting

- **401 on dashboard/API:** open API settings and provide the configured key. Confirm the server and browser use the same key.
- **Missing audit history:** events are recorded only for operations performed after the audit table was introduced; older shipment and telemetry records are not backfilled.
- **Audit event update/delete is rejected:** event rows are append-only by SQLite triggers. Follow your organization's retention policy; any archive or purge must be handled as a reviewed offline database-maintenance operation, not through the API.
- **Production startup fails:** set `CROP_API_KEY` to at least 24 characters and set `CROP_ENV=production`.
- **Database cannot be opened:** check that the service user can write to the configured database directory or mounted volume.
- **Readiness returns 503:** inspect the database file and schema version; run `python -m scripts.db_maintenance verify` and review the application startup logs.
- **Restore reports a safety snapshot:** the previous database was copied to the returned `.pre-restore` path before replacement. Keep or archive it according to your recovery policy.
- **No compliance value:** no telemetry is stored yet. Record readings; CROP intentionally does not assume compliance from missing data.
- **No risk score:** the shipment has no samples. Record a reading before relying on its risk assessment.
- **Status update returns 409:** the requested status transition is not allowed from the current state.
- **Demo script refuses to run:** it only seeds an empty database. Back up and use a separate demo database rather than clearing operational records.

## Operational limitations

This release is a starting platform, not a certified cold-chain management system. Sensor calibration, sampling frequency, alert delivery, access governance, backup/restore drills, monitoring, formal security review, product-specific SOPs, and regulatory validation remain deployment responsibilities. Do not use heuristic output as the sole basis for food-safety or product-disposition decisions.
