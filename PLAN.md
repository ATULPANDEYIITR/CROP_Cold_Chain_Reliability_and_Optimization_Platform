# Engineering Plan

## Product scope

Build a dependable cold-chain operations platform for tracking shipments, recording temperature telemetry, identifying temperature excursions, and prioritising operational follow-up. The first release is a single-service application with a local SQLite store and a responsive browser interface. It must remain useful without external services or paid APIs.

## Definition of done

- [ ] A documented local setup works from a clean Python environment.
- [ ] Shipments can be created, listed, inspected, updated, and closed through validated API operations.
- [ ] Temperature readings can be ingested and queried with timestamps and optional humidity / door state.
- [ ] Temperature-band excursions are detected consistently and explained in the response.
- [ ] A deterministic, documented heuristic produces shipment risk levels and actionable recommendations.
- [ ] Dashboard metrics are derived from persisted records; empty data is represented honestly.
- [ ] SQLite operations use parameterized SQL, bounded inputs, and safe transaction handling.
- [ ] Optional API-key protection is available for write operations and production mode fails closed without a key.
- [ ] The browser interface is responsive, keyboard accessible, and usable without a third-party frontend CDN.
- [ ] Unit and API tests cover validation, persistence, risk scoring, and key edge cases.
- [ ] CI installs dependencies, runs linting and tests, and builds the container image.
- [ ] Docker deployment has a non-root runtime, persistent database volume, and health check.
- [ ] README, CHANGELOG, .env.example, .gitignore, PLAN, and PROGRESS describe the delivered system accurately.
- [ ] No secrets, fabricated operational data, unrelated features, or paid-service dependencies are introduced.

## Milestones

### P0 — Preserve and inspect
- Verify repository access, default branch, source tree, issues, pull requests, and commit history.
- Preserve the pre-work revision before editing.

### P1 — Define the operating model
- Establish shipment and telemetry schemas, API boundaries, data retention expectations, and explicit risk-scoring assumptions.
- Keep demo data opt-in and label all heuristic outputs.

### P2 — Deliver the application
- Implement configuration, SQLite persistence, validation, domain services, API endpoints, and a responsive operations dashboard.
- Add secure write-route authentication when configured and require it in production.

### P3 — Verify and harden
- Add unit and API tests for normal, boundary, invalid, and empty-data paths.
- Add linting, CI, container build, non-root execution, and health checks.
- Review documentation and repository hygiene.

### P4 — Release readiness
- Recheck the final Git tree, workflow definition, and commit history.
- Run tests and a clean-clone verification where an execution environment is available.
- Publish a release only after executable verification is available; do not represent unrun checks as passing.

## Key decisions

- **Python + FastAPI:** a small, typed API with automatic OpenAPI documentation.
- **SQLite:** zero-service local persistence for the initial single-instance deployment; use a managed database before multi-replica scaling.
- **Vanilla HTML/CSS/JavaScript:** no frontend build chain or external CDN is required.
- **Transparent heuristic risk:** operational triage only, not a validated food-safety model.
- **No automatic control actions:** recommendations are advisory and require an operator to follow approved SOPs.
- **No fabricated records:** an empty database produces explicit empty states; sample data is inserted only by an explicit seed command.
