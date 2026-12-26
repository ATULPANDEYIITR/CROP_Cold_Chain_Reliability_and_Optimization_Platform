# Security Policy

## Supported scope

Security reports should identify the affected CROP revision, deployment mode, and a reproducible description that does not expose real shipment data or credentials.

## Deployment safeguards

- Set a unique `CROP_API_KEY` of at least 24 characters and use `CROP_ENV=production`.
- Keep the service behind HTTPS and a trusted reverse proxy or private network. Compose binds the host port to loopback by default.
- Restrict access to the API and protect SQLite files and backups.
- Keep the application port bound to loopback behind a trusted HTTPS reverse proxy.
- Store verified database snapshots outside the container volume, encrypt them at rest, and restrict restore permissions.
- Stop the application before a database restore to avoid open connections to a replaced database file.
- Never commit `.env`, API keys, sensor credentials, or operational telemetry exports.
- Rotate the shared API key when access changes.
- Review GitHub Actions and dependency alerts before deploying updates.

## Current limitations

The first release uses a single shared API key rather than individual users, roles, or per-device credentials. Operational events are recorded in an append-only SQLite table with update/delete guards, but the actor is only identified as `api-client`; this is not audit-grade identity attribution or tamper-proof external logging. A host or database administrator can still replace the database or alter its schema. The application does not implement rate limiting or external secret management. Do not expose it directly to the public internet without compensating controls and a security review.

## Reporting

Use GitHub's private vulnerability reporting feature for this repository when it is enabled. Otherwise, contact the repository owner privately with the minimum details needed to reproduce the issue. Do not post secrets, real shipment data, or an exploitable proof of concept in a public issue.
