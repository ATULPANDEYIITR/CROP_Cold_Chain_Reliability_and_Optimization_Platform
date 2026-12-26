# Changelog

All notable changes to this project are documented here.

## Unreleased

### Added
- FastAPI service for shipment registration, lifecycle updates, and telemetry ingestion.
- SQLite persistence with constraints, foreign keys, WAL mode, and lookup indexes.
- Versioned, explainable temperature-excursion and operational-risk heuristic.
- Dashboard metrics for shipments, telemetry, sample compliance, and attention triage.
- Responsive browser dashboard with shipment creation, detail views, status updates, and telemetry forms.
- Optional shared API-key guard, production configuration validation, and HTTP security headers.
- Append-only operational event history for shipment creation, shipment updates, and telemetry ingestion, with a protected audit API and recent-activity shipment detail view.
- Risk-level filtering and offset pagination for recommendations; clarified the evaluated-candidate window.
- Versioned SQLite schema migrations and process/database readiness probes.
- Offline database backup, integrity verification, and safety-copy restore CLI.
- Read-only deployment smoke test and CI container start/readiness/API smoke validation.
- Central safe request-validation responses that do not echo rejected input values.
- Docker Compose loopback-only port binding by default and bounded container log rotation.
- Unit/API tests, explicit opt-in synthetic demo seeding, GitHub Actions CI, Dockerfile, and Compose deployment.
- Product, setup, API, architecture, scoring, deployment, and troubleshooting documentation.

### Notes
- This release does not include live sensor-vendor integrations, route optimisation, notification delivery, user accounts/RBAC, or a validated food-safety model.
- The risk output is an operational heuristic and must not replace approved handling or product-disposition procedures.

- Added Render Blueprint for a Singapore Docker web service with a paid persistent disk, generated API key, readiness check and manual deploy gate.
- Added a non-destructive live-database backup/recovery drill that restores a temporary copy and compares row counts and SHA-256 data fingerprints.
- Extended container CI to execute the backup/recovery drill against its running SQLite database.
