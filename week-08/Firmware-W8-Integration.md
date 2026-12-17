# W8 Firmware and Cloud Staging Integration

## 1. Source Revision

- Task: SCRUM-56
- Date: 2026-12-16
- Firmware branch: Developer-1
- Reviewed commit: e2c2cbd6fbe4bdfc8e7abaa012ac13c18bb0525b
- Cloud baseline: 20261216-r1
- Isolated project: pccom-w8-iot-drill

## 2. Device Registry

- Site: SITE_01
- Device type: light
- Device code: LGT_NODE_004
- Command mode: southbound
- Heartbeat: 30 seconds

The new registry was generated using the W8 registry
generator from the reviewed firmware commit.

The live Staging registry was not modified.

## 3. Isolation and Deployment

- Compose services: 6.
- Dedicated database volume.
- Dedicated MQTT persistence volume.
- Internal Docker network.
- Separate CA, device certificates and signing secrets.
- Published host ports: NONE.
- External volumes: NONE.
- Deployment and verification: PASS, 34 seconds.
- Database registration: PASS.
- FastAPI health: PASS.
- Adaptive MQTT subscription: PASS.

## 4. MQTT Security Verification

- Device certificate validation: PASS.
- MQTT 5 mutual TLS connection: PASS.
- Authorized DIM subscription: PASS.
- Unauthorized device publish: DENIED, PUBACK 135.
- Adaptive invalid HMAC rejection: PASS.
- Adaptive replay protection: PASS.
- Signed DIM command verification: PASS.

## 5. Adaptive Lighting

| Scenario | Result | Simulated latency |
|---|---|---|
| VEHICLE_ENTER | DIM 100%, PASS | 42.81 ms |
| VEHICLE_EXIT | DIM 0%, PASS | 2.88 ms |

These measurements cover the simulated MQTT alert
to verified DIM command path.

They do not represent physical ESP32 HIL latency.

## 6. Telemetry Ingestion

- Signed telemetry publications: 2.
- Successful MQTT acknowledgements: 2.
- Matching database records: 1.
- Database ingestion: PASS.
- Duplicate message reconciliation: PASS.

Stored synthetic measurements:

- Voltage: 220 V.
- Current: 0.22 A.
- Temperature: 35 degrees Celsius.

The ingestion test confirms successful storage of
signed publications, not rejection of invalid HMAC
by the ingestion worker.

## 7. Incident and Corrective Action

The first two MQTT adaptive test attempts failed
with PermissionError while loading the TLS certificate.

The certificate directory was owned by UID 1000
with mode 700. The test container used UID 10001.

Corrective actions in the isolated runtime:

- Certificate directory owner: UID 10001.
- Directory permissions: 750.
- Device private key owner: UID 10001.
- Device private key permissions: 600.
- Public certificate permissions: 644.
- Non-root TLS certificate load test: PASS.
- MQTT adaptive retry: PASS.

TLS authentication was not disabled.

## 8. Live Staging Protection

- Live registry checksum unchanged.
- Live containers: 15/15 running.
- Unhealthy containers: 0.
- HTTPS health checks: PASS.
- Isolated containers stopped after testing.
- No additional public ports opened.

## 9. Remaining Integration Work

- Physical ESP32 firmware build and flash.
- Approved provisioning for the real device.
- External Azure MQTT connectivity verification.
- Physical Wi-Fi reconnect and MQTT LWT testing.
- Actual PWM and sensor verification.
- Hardware-in-the-loop latency acceptance.
- Final integrated Demo release approval.

The tested baseline is retained as a verified
pre-integration recovery release.

No Jira updates or GitHub merges were performed.
