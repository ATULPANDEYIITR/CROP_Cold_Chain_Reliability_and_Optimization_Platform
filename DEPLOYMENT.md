# CROP Deployment and Operations Runbook

This runbook describes the supported single-instance deployment profile for CROP using Docker Compose, SQLite, and a same-host HTTPS reverse proxy.

CROP is an operational visibility and triage tool. Its risk score is a heuristic, not a validated food-safety, shelf-life, or product-disposition model. Production use requires site-specific procedures, sensor validation, security review, and operational ownership.

## 1. Deployment topology

~~~text
Operators / sensor gateway
          |
          | HTTPS
          v
Trusted reverse proxy (TLS termination, access controls)
          |
          | HTTP on host loopback only
          v
Docker Compose: CROP container
          |
          v
Persistent Docker volume (SQLite + WAL)
~~~

The Compose port publishes to 127.0.0.1 by default. Do not change it to a public interface unless a reviewed network design requires that exposure. The application does not configure TLS certificates.

## 2. Host prerequisites

- Docker Engine and the Docker Compose plugin.
- A supported Linux host for production operations.
- A persistent Docker volume with sufficient space and a tested backup destination.
- A DNS name and HTTPS reverse proxy managed outside this application.
- A strong, unique API key stored outside source control.
- Monitoring and alerting for container health, host disk capacity, backup completion, and reverse-proxy TLS expiry.

Keep this first release as one application replica with one SQLite database volume. Do not mount the same SQLite volume into multiple active CROP containers.

## 3. Configure secrets and start

Create a local .env file. The repository ignores this file.

### Windows PowerShell

~~~powershell
$apiKey = python -c "import secrets; print(secrets.token_urlsafe(32))"
@"
CROP_ENV=production
CROP_API_KEY=$apiKey
CROP_PORT=8000
"@ | Set-Content -Encoding ascii .env
$env:CROP_API_KEY = $apiKey

docker compose config
docker compose up --build -d
docker compose ps
docker compose logs --tail 100 crop
~~~

### Linux

~~~bash
umask 077
printf 'CROP_ENV=production\nCROP_API_KEY=%s\nCROP_PORT=8000\n' \
  "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" > .env

docker compose config
docker compose up --build -d
docker compose ps
docker compose logs --tail 100 crop
set -a
. ./.env
set +a
~~~

Do not commit .env. Keep the generated API key in an approved secret manager and rotate it when access changes.

## 4. Verify the running service

From the host:

~~~bash
curl --fail http://127.0.0.1:8000/health/live
curl --fail http://127.0.0.1:8000/health/ready
CROP_API_KEY='<the configured key>' python -m scripts.smoke_test \
  --base-url http://127.0.0.1:8000
~~~

The smoke test checks the dashboard HTML, JavaScript and stylesheet assets, process liveness, database readiness, and authenticated dashboard API access. It is read-only and does not insert demo or operational records.

Readiness returns HTTP 503 when SQLite integrity cannot be checked or the database schema version is unsupported. Inspect container logs and run the database verification command before attempting a repair.

## 5. HTTPS reverse proxy

Configure a trusted reverse proxy on the same host to forward the public HTTPS virtual host to http://127.0.0.1:8000. At minimum:

- Redirect plain HTTP to HTTPS.
- Use current TLS protocols and managed certificate renewal.
- Preserve the original Host header.
- Set the forwarded scheme and client address according to the proxy's trusted configuration.
- Apply request-size and connection limits suitable for the environment.
- Do not publish the container port directly on the public interface.
- Restrict access to the CROP host and the reverse proxy's management plane.

The reverse proxy is a deployment dependency and is not created or managed by the CROP Compose file.

## 5A. Render hosting profile

The root-level `render.yaml` defines the supported Render configuration for this version:

- Docker web service, deployed in Singapore.
- Starter paid compute plan.
- A 10 GB persistent disk mounted at `/app/data`, matching `CROP_DATABASE_PATH`.
- A generated `CROP_API_KEY` managed by Render, never committed to Git.
- `/health/ready` as the platform health check.
- Automatic deploys disabled so a reviewed release is deployed deliberately.

Render's free web services use ephemeral filesystems and cannot attach persistent disks, so the free plan is not suitable for this SQLite deployment. Render persistent disks are single-instance resources and prevent scaling the service to multiple instances; deploys can include brief downtime. Those constraints match the current single-instance SQLite design, but they are not appropriate for horizontal scaling. Review [Render's persistent disk limitations](https://render.com/docs/disks), [web service requirements](https://render.com/docs/web-services), and [current pricing](https://render.com/pricing) before approving a paid service.

At the current published rates, the Starter compute plan is approximately $7/month and a 10 GB disk at $0.25/GB-month is approximately $2.50/month, or about $9.50/month before taxes or additional usage. Pricing can change; verify the provider's current quote during service creation.

Create the Render service from the repository's Blueprint only after connecting the Render account and reviewing the plan. The Blueprint does not deploy automatically. Select the reviewed `main` revision after the pull request has been merged, confirm the Singapore region and persistent disk mount, then deploy. Do not use a free service or remove the disk.

After deployment, run the external `scripts/smoke_test.py` checks with the configured service URL and API key. Then open the service's console and run:

```bash
python -m scripts.backup_recovery_drill
```

The drill creates a temporary online backup of the live database, restores it to a separate temporary database, validates SQLite and foreign keys, and compares SHA-256 fingerprints and row counts for shipments, telemetry and audit events. The live database is not replaced. Its output contains counts and pass/fail status, not operational record contents. It should be run after the first deploy and after any storage or backup configuration changes.

## 6. Database backup

CROP uses SQLite WAL mode. Do not copy only the crop.db file while the application is running; use the SQLite online backup API exposed by the maintenance command.

Example backup inside the running container:

~~~bash
mkdir -p ./backups
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
docker compose exec crop python -m scripts.db_maintenance backup \
  --destination "/app/data/crop-$stamp.sqlite"
docker cp "$(docker compose ps -q crop):/app/data/crop-$stamp.sqlite" \
  "./backups/crop-$stamp.sqlite"
~~~

Verify the off-host copy:

~~~bash
docker compose exec crop python -m scripts.db_maintenance verify \
  --database "/app/data/crop-$stamp.sqlite"
~~~

The backup command refuses to overwrite an existing destination. Keep backups outside the container volume and preferably outside the deployment host. Restrict access and encrypt them at rest using approved storage controls. Define an organization-specific retention period and monitor backup job completion and free disk capacity.

## 7. Database restore

Restoration is an offline maintenance operation. Stop CROP before replacing the active database. The restore command validates the snapshot, creates a timestamped safety backup of the existing target database, stages and verifies the restored database, and replaces the target file.

Example workflow:

~~~bash
docker compose stop crop

# Copy the selected backup into the persistent volume while the app is stopped.
container_id="$(docker compose ps --all -q crop | head -n 1)"
docker cp ./backups/crop-selected.sqlite \
  "$container_id:/app/data/restore-source.sqlite"

# Run the maintenance command against the same named volume.
docker compose run --rm --no-deps --entrypoint python crop \
  -m scripts.db_maintenance restore \
  --snapshot /app/data/restore-source.sqlite \
  --destination /app/data/crop.db

docker compose up -d crop
docker compose ps
python -m scripts.smoke_test --base-url http://127.0.0.1:8000
~~~

Preserve the returned .pre-restore safety snapshot until the recovery is accepted. If the restored database is not usable, stop the application and restore the safety snapshot. Do not run two CROP containers against the same SQLite volume during restore.

## 8. Upgrade and rollback

1. Create and verify a database backup.
2. Review the release notes and database migration changes.
3. Pull or check out the reviewed application revision.
4. Rebuild and start the container using docker compose up --build -d.
5. Wait for /health/ready and run the read-only smoke test.
6. Review logs and verify a representative operational workflow in a controlled environment.
7. Retain the previous image/revision and verified backup until the upgrade is accepted.

The application uses ordered SQLite migrations tracked in PRAGMA user_version. Startup applies pending migrations and refuses to run against a database schema newer than the application supports. A previous application revision may not understand a database after a forward migration; rollback must therefore consider both the container revision and database snapshot.

## 9. Operational monitoring

Monitor at least:

- Container running state and Docker health status.
- /health/live for process liveness.
- /health/ready for database readiness and schema support.
- Host disk use and free space in the persistent volume.
- Container logs and reverse-proxy errors.
- Backup freshness, backup verification results, and restore-drill outcomes.
- API-key changes and access to the host, volume, and backup store.

The health endpoints do not provide a complete monitoring, alerting, or SLA service.

## 10. Production acceptance checklist

- [ ] A named service owner and incident contact are assigned.
- [ ] HTTPS and reverse-proxy access controls are verified.
- [ ] API key is unique, securely stored, and rotatable.
- [ ] Host firewall exposes only intended ingress.
- [ ] Persistent database volume and capacity alerts are configured.
- [ ] Off-host backups are scheduled, verified, access-controlled, and encrypted.
- [ ] Restore drill is completed and documented.
- [ ] GitHub Actions CI is green for the exact deployed commit.
- [ ] A clean deployment smoke test passes.
- [ ] Sensor calibration, data provenance, sampling cadence, and site SOPs are validated.
- [ ] Users understand risk output is advisory and not a product-release decision.
- [ ] Identity/RBAC, rate limiting, and external audit retention gaps are accepted or mitigated.

A deployment is not production-accepted until the operational owner has completed and signed off this checklist.
