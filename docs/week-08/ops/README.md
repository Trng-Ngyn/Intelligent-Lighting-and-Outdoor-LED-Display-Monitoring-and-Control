# W8 Operational Scripts

Validated baseline: 20261216-r1.

## Files

- periodic-backup.sh: Periodic database and runtime backup.
- pccom-w8-backup.service: Systemd backup service.
- pccom-w8-backup.timer: Backup schedule every 12 hours.
- verify-release-baseline.py: Image and manifest verification.
- verify-monitoring.py: Monitoring health verification.

## Requirements

- Ubuntu Server 24.04 LTS.
- Docker Engine and Docker Compose.
- Python 3.
- Systemd.
- Existing PCCOM Staging runtime.
- Appropriate administrator permissions.

## Deployment Notes

These scripts were tested on the W8 Azure Staging VM.

Review and adapt all absolute paths, project names,
runtime directories and release identifiers before use.

The backup script must be installed at:

/usr/local/sbin/pccom-w8-periodic-backup

The systemd units must be installed in:

/etc/systemd/system/

Validate and manually test the backup service before
enabling its timer.

## Security

Do not commit runtime secrets, private keys, database dumps
or encrypted backup archives to GitHub.

Backup directories must remain access-restricted.

Periodic backups are currently stored on the VM.
Automated offsite replication is not configured.

## Limitations

Full replacement-VM recovery is not yet demonstrated.
Final integrated Demo release approval is pending.

## Release R2 Update

Current verified baseline: 20261217-r2.

Use verify-release-r2.py to validate R2.

The original verify-release-baseline.py refers
to historical baseline R1.

pccom-staging-freeze-r2.conf.example is a proposed
startup configuration, not an installed drop-in.

Release approval and maintenance coordination
are required before applying it.
