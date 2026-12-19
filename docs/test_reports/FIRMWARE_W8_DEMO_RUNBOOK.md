# W8 ? Runbook demo sa b?n ESP32 + BH1750 + Hall/Reed (LGT_04 / AI_01)

Tr?ng th?i: **PENDING HARDWARE DEMO**. T?i li?u n?y d?ng ?? ch?y/ki?m tra demo th?t tr?n sa b?n. Kh?ng ??nh d?u PASS n?u ch?a c? log/b?ng ch?ng th?c t?.

## 1) M?c ti?u demo

- ESP32-WROOM-32 ch?y ?n ??nh tr?n sa b?n (kh?ng treo, kh?ng r?t k?t n?i k?o d?i).
- BH1750 ??c lux th?c v? ??a v?o telemetry.
- Chu?i Hall/Reed Switch ph?t hi?n xe qua t?ng c?m ??n (k?ch b?n LGT_04 / AI_01 tr?n sa b?n).
- Alert `VEHICLE_ENTER` / `VEHICLE_EXIT` g?i ??ng, k? HMAC h?p l?, kh?ng l?p do d?i ti?p ?i?m.
- MQTT 5 qua TLS `8883` (mTLS) t? ph?c h?i khi m?t WiFi/broker t?m th?i.

## 2) Mapping c?u h?nh (kh?p firmware hi?n t?i)

Firmware hi?n t?i d?ng ??nh danh theo topic MQTT:

- `site_id`: `SITE_01`
- `device_type`: `light`
- `device_id` (device_code): m?c ??nh `LGT_NODE_001` (c? th? provision th?nh `LGT_NODE_004` cho c?m LGT_04)

Khuy?n ngh? cho demo LGT_04:
- D?ng `--device-id LGT_NODE_004` khi provision.
- Gi? `--site SITE_01 --device-type light` ?? kh?p schema/topic hi?n c?.
- Ghi r? tr?n b?ng t?n sa b?n: `LGT_04 = LGT_NODE_004` (AI_01 l? chu?i c?m bi?n Hall/Reed ph?t hi?n xe g?n v?i c?m ??n n?y).

> L?u ?: registry/tool W6 m?c ??nh sinh `LGT_NODE_001`. N?u demo b?ng `LGT_NODE_004`, ph?i t?o registry/identity/provision frame t??ng ?ng (xem m?c 4).

## 3) Ph?n c?ng v? wiring (m?c ??nh firmware)

| H?ng m?c | GPIO/Th?ng s? | Ghi ch? |
|---|---|---|
| BH1750 SDA/SCL | GPIO21 / GPIO22 | I2C addr `0x23` |
| Hall/Reed v? tr? 1 | GPIO27 | Active-low, pull-up n?i |
| Hall/Reed v? tr? 2 | GPIO26 | Active-low, pull-up n?i |
| Hall/Reed v? tr? 3/4 (d? ph?ng) | GPIO25 / GPIO33 | Ch?a d?ng n?u ch? 2 v? tr? |
| PWM DIM | GPIO32 | ?i?u khi?n driver/LED |
| Relay | GPIO23 | Mirror on/off |
| UART provisioning | GPIO16/17 | Kh?ng d?ng cho c?m bi?n |

Quy t?c c?m bi?n:
- Hall A3144 / Reed switch: **active-low** (`PCCOM_VEHICLE_ACTIVE_LEVEL=0`), d?ng pull-up n?i.
- Kh?ng d?ng GPIO34-39 cho Hall/Reed (kh?ng c? pull-up n?i).
- Kh?ng d?ng GPIO16/17 (UART provisioning).

## 4) Chu?n b? Staging local (TLS 8883 + mTLS)

Ch?y t? repo root. Kh?ng commit `.staging/`, `generated/`, secrets.

```powershell
$ip = (Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' -and $_.InterfaceAlias -match 'Wi-Fi|Ethernet' } |
  Select-Object -First 1 -ExpandProperty IPAddress)

# T?o l?i .staging khi IP LAN ??i (cert broker c?n SAN ??ng IP)
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml down -v
Remove-Item -Recurse -Force .staging, generated -ErrorAction SilentlyContinue
$env:PATH = 'C:\Program Files\Git\usr\bin;' + $env:PATH

# Registry m?c ??nh hi?n c?: LGT_NODE_001
& '.\.venv\Scripts\python.exe' tools\staging\w6_registry.py --out generated\w6-registry.json
& '.\.venv\Scripts\python.exe' tools\staging\bootstrap.py --host $ip --registry generated\w6-registry.json

docker compose --env-file .staging/compose.env -f docker-compose.staging.yml build api mqtt
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up -d --wait timescaledb mosquitto
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up --no-deps --abort-on-container-exit migrate
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up -d --wait ingestion api adaptive
```

### N?u demo d?ng `LGT_NODE_004` (khuy?n ngh? cho LGT_04)
```powershell
& '.\.venv\Scripts\python.exe' tools\staging\w6_registry.py --device-code LGT_NODE_004 --out generated\w8-registry.json
& '.\.venv\Scripts\python.exe' tools\staging\bootstrap.py --host $ip --registry generated\w8-registry.json
```
- T?o provisioning frame v?i `--device-id LGT_NODE_004`.
- ??m b?o cert/device identity v? topic d?ng c?ng `LGT_NODE_004`.

## 5) Build/flash/provision ESP32

```powershell
# Build
& '.\.venv\Scripts\python.exe' -m platformio run -d src\firmware_esp32_idf -e esp32_dev

# Flash (thay COMx)
& '.\.venv\Scripts\python.exe' -m platformio run -d src\firmware_esp32_idf -e esp32_dev -t upload --upload-port COMx

# Preflight provisioning (kh?ng in secret)
& '.\.venv\Scripts\python.exe' tools\staging\w6_provision.py --check --device-id LGT_NODE_004

# Provision (g?i qua UART; WiFi pass ??c t? file ngo?i repo)
& '.\.venv\Scripts\python.exe' tools\provision.py send `
  --site SITE_01 --device-type light --device-id LGT_NODE_004 `
  --broker-host <LAN_IP> --broker-port 8883 `
  --ca-pem .staging\pki\esp32-<uuid>\ca.crt `
  --cert-pem .staging\pki\esp32-<uuid>\client.crt `
  --key-pem .staging\pki\esp32-<uuid>\client.key `
  --signing-secret-file .staging\secrets\signing `
  --wifi-ssid "<SSID>" --wifi-pass-file C:\secure\wifi.pass `
  --port COMx
```

K? v?ng:
- `+ACK` provisioning th?nh c?ng.
- Log boot c? `HMAC self-test OK`, WiFi connected, SNTP synced, MQTT connected.
- C? `status ... online` retained v? telemetry m?i 10s.

## 6) Tinh ch?nh debounce / th?i gian ph?n h?i (Hall/Reed)

C?c tham s? trong `src/firmware_esp32_idf/main/pccom_config.h`:

- `PCCOM_VEHICLE_DEBOUNCE_MS` (m?c ??nh `40`)
  - T?ng l?n `60-100ms` n?u th?y rung c?/nhi?u ti?p ?i?m g?y nh?y `ENTER/EXIT`.
  - Gi?m xu?ng `20-30ms` ch? khi ph?n c?ng r?t s?ch v? c?n ph?n ?ng nhanh h?n.
- `PCCOM_SENSOR_POLL_MS` (m?c ??nh `20`, W8 tuning)
  - L? nh?p qu?t debounce/poll GPIO trong task ingestion.
  - `20ms` cho ph?n h?i t?t tr?n sa b?n; kh?ng n?n ??t qu? th?p ?? tr?nh t?i CPU/log.

Quy tr?nh tuning t?i ch?:
1. ??y xe qua v? tr? 1 ch?m / nhanh / d?ng gi?a c?m bi?n.
2. Quan s?t log `?? x?p VEHICLE_ENTER/EXIT ... event_seq=...`.
3. N?u c? alert gi? (bounce): t?ng debounce +10~20ms.
4. N?u ph?n h?i tr?: gi?m poll xu?ng 10-20ms (n?u ?ang cao h?n), gi? debounce t?i thi?u ?? ch?ng d?i.
5. Ghi l?i gi? tr? cu?i c?ng d?ng cho demo.

Ti?u ch? ph?n h?i demo (?? xu?t):
- ENTER/EXIT xu?t hi?n ?n ??nh, kh?ng nh?y ??i.
- ?? tr? c?m nh?n < ~0.5s trong ?i?u ki?n sa b?n (bao g?m debounce + poll + publish).

## 7) Ki?m tra MQTT 5 TLS 8883 t? ph?c h?i (b?t bu?c tr??c demo)

### A. M?t WiFi / AP t?m th?i
1. T?t WiFi/AP ho?c che s?ng v?i ch?c gi?y.
2. Quan s?t log: disconnect/retry/backoff.
3. B?t l?i WiFi/AP.
4. K? v?ng: thi?t b? t? reconnect MQTT v? ti?p t?c publish telemetry/alerts (kh?ng c?n flash l?i).

### B. M?t broker t?m th?i
1. `docker compose --env-file .staging/compose.env -f docker-compose.staging.yml stop mosquitto`
2. Ch? 20-60s.
3. `docker compose --env-file .staging/compose.env -f docker-compose.staging.yml start mosquitto`
4. K? v?ng: ESP32 reconnect; status/telemetry ph?c h?i.

### C. Ki?m tra LWT/status
- Khi ng?t k?t n?i ??t ng?t, broker ph?t `status` retained `offline` (LWT).
- Khi k?t n?i l?i, thi?t b? publish `status` retained `online`.

## 8) X?c nh?n alert xe (AI_01 / Hall-Reed chain) ch?nh x?c

Capture v? verify HMAC:

```powershell
& '.\.venv\Scripts\python.exe' tools\w6_capture.py `
  --ca .staging\pki\svc-adaptive\ca.crt `
  --cert .staging\pki\svc-adaptive\client.crt `
  --key .staging\pki\svc-adaptive\client.key `
  --topic alerts/v1/SITE_01/light/LGT_NODE_004 `
  --out-dir C:\secure\w8-capture --count 2 --timeout 180

& '.\.venv\Scripts\python.exe' tools\verify_firmware_alert.py `
  --payload-file C:\secure\w8-capture\alert-1-payload.json `
  --props-file C:\secure\w8-capture\alert-1-props.json `
  --topic alerts/v1/SITE_01/light/LGT_NODE_004 `
  --site SITE_01 --device-type light --device-id LGT_NODE_004 `
  --secret-file .staging\secrets\signing --last-event-seq 0
```

K? v?ng:
- Alert 1: `VEHICLE_ENTER`, `event_seq=1`
- Alert 2: `VEHICLE_EXIT`, `event_seq=2`
- Ch? k? h?p l?, kh?ng replay (`event_seq` t?ng ??n ?i?u).

## 9) Checklist demo W8 (?i?n khi ch?y th?t)

| # | H?ng m?c | K? v?ng | PASS/FAIL | B?ng ch?ng |
|---|---|---|---|---|
| W8-1 | BH1750 ??c lux th?t | `ambient_lux` ??i theo che/m? s?ng, `lux_valid=true` khi b?nh th??ng |  | log/telemetry |
| W8-2 | Hall/Reed ph?t hi?n xe | ENTER khi v?o, EXIT khi ra; kh?ng nh?y ??i |  | log + capture |
| W8-3 | Alert k? HMAC h?p l? | `verify_firmware_alert.py` tr? `OK` |  | output verify |
| W8-4 | MQTT5 TLS 8883 reconnect | M?t WiFi/broker t?m th?i t? ph?c h?i |  | log th?i gian reconnect |
| W8-5 | LWT/status ??ng | `offline` khi r?t ??t ng?t, `online` khi n?i l?i |  | MQTT capture |
| W8-6 | Demo li?n t?c ?n ??nh | Kh?ng treo/reset b?t th??ng trong bu?i demo |  | log monitor |

## 10) Ghi ch? v?n h?nh nhanh (khi demo)

- N?u ??i IP m?y ch?y Docker: ph?i bootstrap l?i `.staging/` v? provision l?i cert/CA cho thi?t b?.
- Kh?ng in/share: `wifi.pass`, `.staging/secrets/signing`, private key, frame provisioning.
- N?u alert b? nh?y ??i: t?ng `PCCOM_VEHICLE_DEBOUNCE_MS`.
- N?u ph?n h?i ch?m: gi?m `PCCOM_SENSOR_POLL_MS` (c?n th?n nhi?u).
- N?u kh?ng reconnect sau l?i auth/cert: ki?m tra l?i CA/cert/key/CN/SAN v? provision l?i NVS.

## 11) Thay ??i code ph?c v? W8 (trong repo)

- `src/firmware_esp32_idf/main/pccom_config.h`: th?m `PCCOM_SENSOR_POLL_MS` (m?c ??nh 20ms) v? ghi ch? tuning debounce/poll.
- `src/firmware_esp32_idf/main/pccom_telemetry.c`: d?ng `PCCOM_SENSOR_POLL_MS` cho v?ng qu?t GPIO/telemetry queue.
- `src/firmware_esp32_idf/main/pccom_network.c`: khi ch? WiFi+SNTP qu? timeout, kh?ng d?ng h?n; reset chu k? ch? v? ti?p t?c retry ?? t? ph?c h?i trong demo.
