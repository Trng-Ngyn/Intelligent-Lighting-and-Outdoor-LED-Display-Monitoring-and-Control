# W8 Monitoring Recovery and Release R2

## 1. Incident Information

- Task: SCRUM-56
- Date: 2026-12-17
- Previous baseline: 20261216-r1
- Current baseline: 20261217-r2

Grafana displayed No data for container CPU and
memory metrics even though the Staging containers
and Prometheus scrape targets were available.

## 2. Root Cause

- Docker Engine: 29.10.1
- Storage driver: overlayfs
- Storage backend: containerd snapshotter
- Cgroup version: 2
- Previous cAdvisor: v0.52.1

The previous cAdvisor version failed to identify
the container read-write storage layers.

Azure system time and NTP synchronization were
verified successfully.

## 3. Corrective Action

- Tested cAdvisor 0.55.1 in a temporary container.
- Verified CPU and memory metrics for all 15
  running Staging containers.
- Backed up the original Docker Compose configuration.
- Replaced only the cAdvisor image.
- Pinned the new image by digest.
- Verified that other container IDs were unchanged.
- Preserved the R1 recovery baseline.

## 4. Verification Results

| Test | Result |
|---|---|
| Candidate CPU metrics | 15/15 PASS |
| Candidate memory metrics | 15/15 PASS |
| cAdvisor replacement | 32 seconds |
| Other containers unchanged | PASS |
| Prometheus CPU metrics | 15/15 PASS |
| Prometheus memory metrics | 15/15 PASS |
| Grafana CPU and RAM charts | PASS |
| HTTPS health | PASS |
| R2 compose integrity | PASS |
| R2 image verification | 16/16 PASS |
| Image drift | NONE |
| Frozen tag drift | NONE |

## 5. Release Management

Release 20261217-r2 contains one changed service:
cAdvisor 0.55.1.

The other services retain their R1 image IDs.

The R2 manifest and frozen Compose override are
available under releases/20261217-r2/.

The original root-level release manifest and
Compose freeze override document R1.

R2 remains a pre-integration recovery baseline,
not the final integrated Demo release.

## 6. Automatic Backup Verification

Backup schedule: every 12 hours.

Successful scheduled executions (UTC+7):

- 2026-12-16 19:00:23
- 2026-12-17 07:00:07

Both executions completed successfully in
approximately two seconds.

Latest backup size: 4.5 MiB.
Latest backup checksum verification: 9/9 PASS.

## 7. Offsite Backup

R2 monitoring delta backup: approximately 30 MiB.

The R2 delta and latest scheduled database/runtime
backup were encrypted with GPG AES-256 and copied
to the operator laptop.

Encrypted archive size: approximately 34 MiB.

Operator terminal verification:

- SCP transfer: PASS.
- SHA-256 verification: PASS.
- GPG decryption and archive listing: PASS.

The latest scheduled runtime backup predates the
cAdvisor upgrade. During R2 recovery, restore the
runtime and then apply the R2 Compose configuration
from the monitoring delta.

Retain both the R1 full baseline backup and the
R2 delta backup. Reconstruct unchanged R2 image
tags from the R1 image IDs in the R2 manifest.

The delta backup is not a standalone system backup.

## 8. Remaining Limitations

- Full replacement-VM recovery is not yet tested.
- Latest scheduled backup has not been restored.
- Offsite backup transfer is currently manual.
- Systemd startup release enforcement is pending.
- Frontend mock data and clock integration
  require coordination with the FE member.
- Physical ESP32 and HIL acceptance are pending.
- Final Demo release approval is pending.
- Observation 30-day acceptance is pending.

No Jira updates or GitHub merges were performed.
