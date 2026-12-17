# 30-Day Observation Plan

## Release

Validated baseline: 20261216-r1.

Baseline readiness checkpoint:
2026-12-16 09:44 UTC.

The formal observation start date must be confirmed
after approval of the final integrated Demo release.

## Monitoring Schedule

| Check | Frequency |
|---|---|
| Container and HTTPS health | Every minute |
| Database backup | Every 12 hours |
| Backup age and result | Daily |
| Available RAM and disk | Daily |
| Prometheus and Loki health | Daily |
| CI/CD and open PR review | Daily and before releases |
| Encrypted offsite backup freshness | Daily review |
| Release image drift | After deployment and daily review |
| Incident and maintenance review | As required |

## Recovery Targets

- RPO <= 24 hours.
- RTO <= 4 hours.

## Proposed Warning Thresholds

- Backup age above 18 hours.
- Available disk below 10 GiB.
- Any unhealthy or unexpectedly stopped service.
- HTTPS health failure.
- Docker image drift.
- Failed CI on a release candidate.

These are proposed operational thresholds.
Automated alerts for all thresholds are not yet configured.

## Incident Record

Record:

- Incident start.
- Detection time.
- Affected services.
- Root cause.
- Corrective action.
- Recovery verification.
- Recovery duration.
- Data loss assessment.

## Acceptance

Do not claim 30-day observation completion until
the agreed observation period has actually elapsed
and the corresponding evidence has been reviewed.

Pending host reboot must be scheduled and recorded.
