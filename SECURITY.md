# Security Policy

## Supported scope

Security reports should identify the affected CROP revision, deployment mode, and a reproducible description that does not expose real shipment data or credentials.

## Deployment safeguards

- Set a unique `CROP_API_KEY` of at least 24 characters and use `CROP_ENV=production`.
- Keep the service behind HTTPS and a trusted reverse proxy or private network.
- Restrict access to the API and protect SQLite files and backups.
- Never commit `.env`, API keys, sensor credentials, or operational telemetry exports.
- Rotate the shared API key when access changes.
- Review GitHub Actions and dependency alerts before deploying updates.

## Current limitations

The first release uses a single shared API key rather than individual users, roles, or per-device credentials. It does not implement rate limiting, audit-grade identity attribution, or external secret management. Do not expose it directly to the public internet without compensating controls and a security review.

## Reporting

Use GitHub's private vulnerability reporting feature for this repository when it is enabled. Otherwise, contact the repository owner privately with the minimum details needed to reproduce the issue. Do not post secrets, real shipment data, or an exploitable proof of concept in a public issue.
