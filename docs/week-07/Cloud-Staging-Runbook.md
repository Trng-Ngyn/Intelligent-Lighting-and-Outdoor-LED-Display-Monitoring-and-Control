# W7-TL - Cloud Staging Operations Runbook

## 1. Purpose

Deploy and maintain PCCOM Cloud Staging independently
of the developer's laptop, supporting the Week 07
LED Display Workflow and demonstration.

## 2. Infrastructure

- Cloud provider: Microsoft Azure.
- OS: Ubuntu Server 24.04 LTS.
- VM: Standard B2ls v2.
- Resources: 2 vCPU, 4 GiB RAM, 64 GiB OS disk.
- Container runtime: Docker Engine and Docker Compose.
- Compose project: pccom-staging.

## 3. Architecture

The staging stack includes:

- Mosquitto MQTT with TLS/mTLS.
- TimescaleDB.
- FastAPI backend.
- Telemetry ingestion.
- AI inference and telemetry adapter.
- Adaptive lighting controller.
- Web Operations Console.
- Grafana, Prometheus, Loki and Alloy.
- Docker Socket Proxy, cAdvisor and Portainer.

The migration container is a one-shot service.
Expected steady state: 15 running containers.

## 4. W7 DevOps Changes

- Allow Docker network discovery through Socket Proxy.
- Preserve POST=0 for Socket Proxy.
- Configure persistent LED media storage.
- Exclude the standalone frontend from root TypeScript build.
- Provide an isolated W7 integration test configuration.
- Automate uptime monitoring using systemd.

## 5. Deployment

Install the approved source under /opt/pccom.

Prepare persistent media storage:

    sudo install -d -m 0750 -o 10001 -g 10001 \
      /var/lib/pccom/led-media

Generate runtime credentials using the project's
bootstrap tool only for a new environment.

Never regenerate the PKI of an existing live environment.

Validate configuration:

    sudo docker compose \
      --env-file .staging/compose.env \
      -f docker-compose.staging.yml config --quiet

Build approved images before starting the stack.

Start the approved staging stack:

    sudo docker compose \
      --env-file .staging/compose.env \
      -f docker-compose.staging.yml \
      up -d --no-build --wait --wait-timeout 300

## 6. Automatic Startup

The repository systemd units assume /opt/pccom.

Install units:

    sudo install -m 0644 deploy/staging/pccom-staging.service \
      /etc/systemd/system/

    sudo install -m 0644 deploy/staging/pccom-uptime.service \
      /etc/systemd/system/

    sudo install -m 0644 deploy/staging/pccom-uptime.timer \
      /etc/systemd/system/

    sudo systemctl daemon-reload
    sudo systemctl enable --now pccom-staging.service
    sudo systemctl enable --now pccom-uptime.timer

The existing Azure deployment uses a different local
working directory. Do not replace its working configuration
without adapting the paths.

## 7. Health Monitoring

    sudo docker ps -a
    sudo systemctl is-active pccom-staging
    sudo systemctl is-active pccom-uptime.timer
    sudo tail -n 20 /var/log/pccom/uptime.log

The uptime script samples container count, unhealthy
containers and the HTTPS endpoint approximately once per
minute. It is not a complete end-to-end availability test.

Preserve all PASS and FAIL records, including maintenance.

## 8. Secure Access

- Restrict SSH using Azure NSG source IP rules.
- Keep Grafana and Prometheus on loopback interfaces.
- Access monitoring services through SSH tunnels.
- Preserve TLS certificate verification.
- Never expose database ports publicly.
- Never commit secrets, private keys or database backups.

Example SSH tunnel:

    ssh -N -o ExitOnForwardFailure=yes \
      -L 127.0.0.1:13000:127.0.0.1:3000 \
      -L 127.0.0.1:19090:127.0.0.1:9090 \
      -L 127.0.0.1:18443:127.0.0.1:443 \
      <user>@<staging-host>

Local endpoints:

- Grafana: http://localhost:13000
- Prometheus: http://localhost:19090
- Frontend: https://localhost:18443

## 9. SCRUM-50 Integration

Dependency: PR #28, branch SCRUM50.
Verified commit: 8747902.

The integration provides:

- Multi-tier LED approval workflow.
- Emergency broadcast with TOTP.
- MQTT command delivery.
- Database migration 005.
- Audit hash chain verification.

Before upgrading an existing deployment:

1. Back up source, runtime, database and media storage.
2. Test database restoration in an isolated environment.
3. Rehearse database migration.
4. Build and test a separately tagged backend image.
5. Preserve existing certificates and signing secrets.
6. Use bootstrap.py --upgrade-w7 for runtime upgrade.
7. Recreate the MQTT broker to load the updated ACL.
8. Run database migration and update affected services.
9. Verify HTTPS, API, MQTT and monitoring.

The --upgrade-w7 option and W7 verification script
require SCRUM-50 source code.

## 10. Isolated Testing

Use a separate source directory, demo registry,
runtime credentials, database volumes and Compose project.

The provided compose.w7-check.yml limits resources,
removes MQTT host port publishing and uses a separate
LED media volume.

Run only the required test services:
timescaledb, mosquitto, migrate, api and ingestion.

Do not launch the full test stack with host port
bindings that conflict with the live staging stack.

W7 acceptance requires tools/staging/verify_w7.py
from SCRUM-50. Tests use simulated devices.

## 11. Recovery

Retain the previous backend image and verified backups.
Do not remove persistent database volumes.

If deployment fails, inspect the failure before rollback.
Application rollback alone may not reverse database
schema changes.

Database restore must follow the TimescaleDB restore
procedure and be rehearsed before live recovery.

## 12. Known Limitations

- Physical ESP32 acceptance remains pending.
- Actual LED media upload and playback remain pending.
- Frontend LED workflow integration remains pending.
- External device connectivity requires coordination.
- Full 168-hour observation remains in progress.
- Alloy unexpected EOF warnings require monitoring.
