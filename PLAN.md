# Engineering Plan

## Product scope

Build a dependable cold-chain operations platform for tracking shipments, recording temperature telemetry, identifying temperature excursions, and prioritising operational follow-up. The first release is a single-service application with a local SQLite store and a responsive browser interface. It must remain useful without external services or paid APIs.

## Definition of done

- [x] Implement shipment creation, listing, inspection, status updates, and controlled lifecycle transitions.
- [x] Ingest validated temperature readings with timestamps and optional humidity / door state.
- [x] Detect samples outside each shipment's configured temperature band.
- [x] Produce a deterministic, documented heuristic risk level and operator recommendations.
- [x] Derive dashboard counts and compliance from persisted data; represent empty data honestly.
- [x] Use parameterized SQLite queries, foreign keys, constraints, and bounded inputs.
- [x] Support API-key protection; production mode fails closed without a sufficiently long key.
- [x] Provide a responsive browser interface with keyboard focus states and reduced-motion handling.
- [x] Add unit and API tests for risk scoring, persistence, validation, authentication, and edge cases.
- [x] Configure CI to install dependencies, lint, test, compile, and build the container image.
- [x] Add non-root Docker deployment with persistent storage and health checks.
- [x] Document setup, usage, API, configuration, architecture, scoring assumptions, deployment, and troubleshooting.
- [x] Keep synthetic demo records opt-in and label them clearly.
- [ ] Run the test suite, lint, compilation, and image build in an execution environment.
- [ ] Complete a fresh clone verification and observe successful GitHub Actions runs.
- [ ] Complete a deployment smoke test and backup/restore drill before production use.

## Milestones

### P0 — Preserve and inspect — complete
- Verified access and default branch.
- Preserved the pre-work revision on `backup-before-agent`.
- Inspected source tree, README, dependencies, commit history, issues, pull requests, and workflow presence.

### P1 — Define the operating model — complete
- Defined shipment and telemetry schemas, state transitions, API boundaries, and explicit risk-scoring assumptions.
- Kept demo data opt-in and labelled heuristic outputs.

### P2 — Deliver the application — implemented
- Implemented configuration, SQLite persistence, validation, domain services, API routes, and a responsive operations dashboard.
- Added a shared API-key gate for API routes when configured and production startup validation.

### P3 — Verify and harden — configured; execution pending
- Added unit/API tests, Ruff configuration, CI, Dependabot, HTTP security headers, a non-root container, and a persistent Compose volume.
- Local verification is pending because a clean clone from GitHub could not be fetched in this execution environment.

### P4 — Release readiness — pending
- Observe CI success, perform clean-clone verification, and run deployed-service smoke tests.
- Create annotated backup/release tags only when a tag-writing interface is available and executable checks pass.

## Key decisions

- **Python + FastAPI:** a typed API with an OpenAPI schema.
- **SQLite:** zero-service local persistence for the initial single-instance deployment; migrate to a managed database before multi-replica scaling.
- **Vanilla HTML/CSS/JavaScript:** no frontend build chain or third-party CDN is required.
- **Transparent heuristic risk:** operational triage only, not a validated food-safety model.
- **No automatic control actions:** recommendations are advisory and require an operator to follow approved SOPs.
- **No fabricated records:** an empty database produces explicit empty states; sample data is inserted only by an explicit seed command.
- **No release yet:** a configured pipeline is not evidence of a passing pipeline or production deployment.
