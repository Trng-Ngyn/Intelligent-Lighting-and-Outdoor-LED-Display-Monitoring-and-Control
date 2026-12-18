# Deployment, Backup and Rollback Runbook

## 1. Recovery Objectives

- RPO target: <= 24 hours.
- RTO target: <= 4 hours.
- Validated baseline: 20261216-r1.

## 2. Deployment Preflight

1. Review approved source revisions and CI results.
2. Verify the release manifest and Docker image IDs.
3. Check RAM, disk and Docker availability.
4. Verify the latest database backup and its age.
5. Confirm an encrypted copy exists outside the VM.
6. Validate TLS, secrets and runtime permissions.
7. Test the release in an isolated environment.
8. Obtain maintenance and release approval.

## 3. Frozen Image Deployment

Use docker-compose.staging.yml together with
compose.freeze.yml.

Validate configuration before deployment.
Verify that all frozen tags match the manifest.

Use --no-build and --pull never to avoid rebuilding
or downloading an unverified image during deployment.

Do not apply changes to the live project without approval.

## 4. Rollback Procedure

1. Record incident start and deployment revision.
2. Identify the failed service and collect logs.
3. Check whether the database schema is compatible.
4. Select the previously verified image manifest.
5. Restore the affected service using the frozen image.
6. Recreate dependent services if required.
7. Verify image IDs, API health and HTTPS.
8. Validate business records and recovery markers.
9. Record incident recovery duration and outcome.

If database migrations are incompatible, use the
approved database recovery procedure instead of
blindly rolling back application images.

## 5. Database Recovery

1. Verify backup SHA-256 checksums.
2. Create an isolated database environment.
3. Restore the required database roles.
4. Create the target database and TimescaleDB extension.
5. Execute timescaledb_pre_restore().
6. Restore the custom-format dump with pg_restore.
7. Execute timescaledb_post_restore().
8. Validate tables, hypertables and aggregates.
9. Validate business data and application compatibility.

Do not restore over the live database without
maintenance approval and a verified recovery plan.

## 6. Tested Results

- Database restore: 13 seconds.
- Business database restore: 14 seconds.
- Fault detection: 3 seconds.
- Rollback operation: 24 seconds.
- Core incident recovery: 27 seconds.

## 7. Recovery Scope

All recovery drills were isolated from live Staging.

Full replacement-VM recovery, complete monitoring
volume recovery and production hardware acceptance
have not yet been demonstrated.
