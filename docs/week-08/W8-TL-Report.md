# W8-TL Technical Lead & DevOps Report

## 1. Task Information

- Jira: SCRUM-56
- Sprint: Sprint 4
- Date: 2026-12-16
- Release baseline: 20261216-r1
- Environment: Azure Cloud Staging
- OS: Ubuntu Server 24.04 LTS

## 2. Objectives

- Freeze and verify Docker Compose Staging images.
- Rehearse deployment, backup, restore and rollback.
- Evaluate AT 12 / OPS 03 recovery targets.
- Maintain independent 24/7 Cloud Staging.
- Review final Sprint 4 pull requests and CI/CD.
- Prepare the 30-day observation period.

## 3. Release Baseline

- Docker Compose services: 16.
- Running services: 15.
- Completed migration: 1, exit code 0.
- Unique Docker images: 12.
- Image manifest verification: PASS.
- Compose SHA-256 verification: PASS.
- Image drift: NONE.
- Frozen tag drift: NONE.

Classification: Validated pre-integration baseline.
Final integrated Demo release approval is pending.

## 4. Deployment and Disaster Recovery

| Test | Result |
|---|---|
| Baseline backup | PASS, 110 seconds |
| Backup integrity | PASS, 14 files |
| Database restore | PASS, 13 seconds |
| Baseline backup age | 460 seconds |
| Core deployment retry | PASS, 33 seconds |
| Deployment and business verification | PASS, 54 seconds |
| Fault detection | 3 seconds |
| Rollback operation | PASS, 24 seconds |
| Simulated incident recovery | PASS, 27 seconds |
| Business database restore | PASS, 14 seconds |
| Business backup age | 168 seconds |

The failed deployment used a synthetic FastAPI image
with exit code 42 in an isolated Compose project.

Rollback restored the original image ID.
Two LED publications and one recovery marker were preserved.

A separate database restore recovered both LED publications
and the recovery marker from the synthetic business backup.

## 5. Functional Verification

- LED content lifecycle: PASS.
- Anti-self-approval: PASS.
- Emergency 2FA and TTL restoration: PASS.
- MQTT dimming E2E: PASS with simulated devices.
- Audit hash chain: PASS, 22 events.
- AI anomaly detection F01-F04: PASS.
- Adaptive MQTT subscription: PASS.
- Grafana health: PASS.
- Prometheus targets: 3/3 UP.
- Loki and Alloy log pipeline: PASS.
- Monitoring containers: 7/7 running.

Adaptive control algorithm, physical ESP32/HIL acceptance,
and full monitoring recovery remain outside the proven scope.

## 6. Incident and Corrective Action

The first deployment drill failed because the registry.json
file had mode 600 and was owned by UID 1000.

The migration image runs as UID 10001.

Corrective action:
- Updated ownership and mode to 640 in the drill runtime only.
- Verified registry readability from inside the container.
- Retried deployment successfully.

The AI isolation preflight also encountered a relative-path
error. Absolute override paths resolved the issue.

## 7. Backup Strategy

- Encrypted baseline backup: GPG AES-256.
- Manual offsite copy: approximately 1.7 GiB.
- Destination SHA-256: PASS.
- Archive decryption and listing: PASS.
- Periodic backup: every 12 hours.
- Schedule: 00:00 and 12:00 UTC.
- Systemd backup timer: enabled and active.
- Initial manual service test: PASS.
- Initial periodic backup size: approximately 4.5 MiB.

Automated offsite replication and backup retention
management are not yet configured.

MQTT persistence and historical monitoring volumes
are not covered by the current backup set.

## 8. Operational Status

Snapshot: 2026-12-16 09:44 UTC.

- Running containers: 15/15.
- Unhealthy containers: 0.
- Successful monitoring samples: 8230/8231.
- Sample pass rate: 99.9879%.
- Available RAM: 2.2 GiB.
- Available disk: 45 GiB.
- Staging service: enabled and active.
- Uptime timer: enabled and active.
- Backup timer: enabled and active.

A host reboot is required.
Maintenance must be coordinated with the team.

## 9. CI/CD Review

- Main commit: 54a36d7.
- Main CI: SUCCESS.
- PR 31: CI SUCCESS; frontend integration pending.
- PR 27: CI SUCCESS; integration review pending.
- PR 25: CI SUCCESS; integration review pending.
- Developer-1: e2c2cbd; CI run not found.

Current CI does not demonstrate full frontend,
Docker Stack or physical firmware integration coverage.

## 10. Conclusion and Remaining Work

Measured database recovery and core rollback durations
meet the RTO <= 4 hours target in the tested scenarios.

Measured backup ages are below 24 hours.
This does not establish a guaranteed system-wide RPO.

Remaining work:
- Confirm first scheduled backup execution.
- Verify startup uses immutable release configuration.
- Complete frontend and firmware integration.
- Complete replacement-VM recovery testing.
- Establish automated offsite backup and failure alerting.
- Approve final Demo release.
- Execute the 30-day observation period.
- Recheck CI/CD before the final release.

No Jira updates or GitHub merges were performed.

## 11. W8 Firmware Integration

Reviewed Developer-1 commit e2c2cbd.

- LGT_NODE_004 registry integration: PASS.
- Isolated deployment: PASS, 34 seconds.
- MQTT mutual TLS and device ACL: PASS.
- Adaptive signed DIM commands: PASS.
- Invalid HMAC and replay rejection: PASS.
- Simulated ENTER latency: 42.81 ms.
- Simulated EXIT latency: 2.88 ms.
- Telemetry publications: 2.
- Matching database records: 1.
- Database ingestion and deduplication: PASS.

See Firmware-W8-Integration.md and evidence files
36 through 45 for detailed results.

Physical ESP32 acceptance and final Demo release
approval remain pending.

Live Staging was not modified by the IoT drills.

## 12. Monitoring Recovery and Release R2

Update: 2026-12-17.

- Identified cAdvisor incompatibility with
  Docker Engine 29 containerd image storage.
- Upgraded cAdvisor from v0.52.1 to 0.55.1.
- Recreated only cAdvisor in 32 seconds.
- Verified CPU and RAM metrics for all
  15 running containers.
- Confirmed Grafana charts display real metrics.
- Created release baseline 20261217-r2.
- Preserved release 20261216-r1 for recovery.
- Verified all 16 services against R2 manifest.
- Confirmed no image or frozen tag drift.
- Confirmed two successful scheduled backups.
- Created and verified encrypted R2 offsite backup.

See Monitoring-Recovery-Report.md for details.

R2 supersedes R1 as the current recovery baseline.
The deployment and disaster recovery drill results
in the earlier sections refer to R1.

Final integrated Demo approval, startup release
enforcement and 30-day observation remain pending.
