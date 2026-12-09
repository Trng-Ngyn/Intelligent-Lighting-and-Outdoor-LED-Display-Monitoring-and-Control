# W6 — Nghiệm thu phần cứng ESP32 (BH1750 + Hall/Reed → Adaptive Lighting)

Trạng thái: **PENDING / NOT RUN**. Chưa có bo ESP32 trên máy (chỉ có `COM3`
Intel AMT SOL). Tài liệu này là quy trình cắm-chạy và biên bản để điền khi có
bo. **Không mục nào được coi là PASS trước khi chạy thật.**

Tài liệu phần mềm tương ứng:
`docs/test_reports/FIRMWARE_W6_HOST_SIDE_VALIDATION.md` (đã có cloud-side E2E
PASS trên host).

## 0. Trạng thái môi trường hiện tại

- Firmware: `src/firmware_esp32_idf`, profile `esp32_dev`, đúng **3 task** ứng
  dụng; Network Manager là nơi publish MQTT duy nhất.
- Staging local: `docker-compose.staging.yml` + `.staging/` (gitignored) +
  Mosquitto TLS `8883` mTLS, TimescaleDB, ingestion, api, adaptive.
- **IP LAN có thể đổi** (đã từng `192.168.1.161` → `172.20.10.3`). Cert Staging
  chỉ có SAN của IP lúc bootstrap. Nếu IP đổi, phải tạo lại `.staging/` trước
  khi cho bo kết nối, nếu không mTLS sẽ sai hostname.
- Provisioning frame và WiFi nằm **ngoài repo**; không commit PEM/key/frame.

## 1. Điều kiện cần

| Hạng mục | Ghi chú |
| :-- | :-- |
| Bo ESP32-WROOM-32 | Có USB-UART, driver cài đặt |
| BH1750 | I2C `0x23`, SDA GPIO21 / SCL GPIO22 |
| Hall A3144 hoặc reed | GPIO27/26 (mặc định 2 vị trí), active-low, pull-up nội |
| Nguồn/đấu dây | Khớp `docs/test_reports/FIRMWARE_W6_HOST_SIDE_VALIDATION.md` §3 |
| WiFi 2.4 GHz | SSID + mật khẩu (truyền qua file, không gõ vào lệnh) |
| IP LAN của máy chạy Docker | `Get-NetIPAddress -AddressFamily IPv4` |

## 2. Quy trình cắm-chạy

### Bước 1 — Xác nhận cổng bo

```powershell
& '.\.venv\Scripts\python.exe' -m platformio device list
```

Ghi lại cổng thật (ví dụ `COM5`). Không dùng `COM3` (Intel AMT).

### Bước 2 — Chuẩn bị Staging khớp IP hiện tại

Chỉ làm lại `.staging/` khi IP đã đổi hoặc chưa bootstrap. `.staging/` là lab
state; tạo lại sẽ xoá DB lab.

```powershell
$ip = (Get-NetIPAddress -AddressFamily IPv4 |
       Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' -and $_.InterfaceAlias -eq 'Wi-Fi' }).IPAddress
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml down -v
Remove-Item -Recurse -Force .staging, generated -ErrorAction SilentlyContinue
$env:PATH = 'C:\Program Files\Git\usr\bin;' + $env:PATH
& '.\.venv\Scripts\python.exe' tools\staging\w6_registry.py --out generated\w6-registry.json
& '.\.venv\Scripts\python.exe' tools\staging\bootstrap.py --host $ip --registry generated\w6-registry.json
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml build api mqtt
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up -d --wait timescaledb mosquitto
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up --no-deps --abort-on-container-exit migrate
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml up -d --wait ingestion api adaptive
```

Nếu IP không đổi và `.staging/` còn tốt, chỉ cần `up -d --wait ...` các service.

### Bước 3 — Preflight và tạo khung provisioning (ngoài repo)

```powershell
& '.\.venv\Scripts\python.exe' tools\staging\w6_provision.py --check
# Kỳ vọng: READY ... device_key_len=32
```

Khi đã có WiFi, tạo khung thật (đường dẫn `--out` **bắt buộc ngoài repo**):

```powershell
& '.\.venv\Scripts\python.exe' tools\staging\w6_provision.py build `
    --wifi-ssid "<SSID>" --wifi-pass-file C:\secure\wifi.pass `
    --out C:\secure\w6-frame.txt
& '.\.venv\Scripts\python.exe' tools\provision.py show --in C:\secure\w6-frame.txt
```

`show` chỉ in `lines/tags/device_key_len/fingerprint`; không in secret.

### Bước 4 — Flash firmware

```powershell
Push-Location src\firmware_esp32_idf
& '..\..\.venv\Scripts\python.exe' -m platformio run -e esp32_dev -t upload --upload-port COM5
Pop-Location
```

### Bước 5 — Provision qua UART

Firmware chờ khung provisioning khi NVS chưa có cấu hình. Gửi khung chunked
(bo phải trả `+READY` trước):

```powershell
& '.\.venv\Scripts\python.exe' tools\provision.py send `
    --site SITE_01 --device-type light --device-id LGT_NODE_001 `
    --broker-host <LAN_IP> --broker-port 8883 `
    --ca-pem .staging\pki\esp32-<uuid>\ca.crt `
    --cert-pem .staging\pki\esp32-<uuid>\client.crt `
    --key-pem .staging\pki\esp32-<uuid>\client.key `
    --signing-secret-file .staging\secrets\signing `
    --wifi-ssid "<SSID>" --wifi-pass-file C:\secure\wifi.pass `
    --port COM5
```

Kỳ vọng: `Bo trả +ACK: device key 32 byte đã lưu vào NVS.`

### Bước 6 — Monitor

```powershell
& '.\.venv\Scripts\python.exe' -m platformio device monitor -p COM5 -b 115200
```

Chuỗi khởi động kỳ vọng: WiFi connected → SNTP synced → MQTT connected →
`status online` retained → telemetry mỗi 10s → khi có cạnh cảm biến:
`đã xếp VEHICLE_ENTER/EXIT event_seq=...`.

### Bước 7 — Bắt và kiểm chứng alert thật

Mở terminal 1 (capture, dùng cert được phép đọc alerts):

```powershell
& '.\.venv\Scripts\python.exe' tools\w6_capture.py `
    --ca .staging\pki\svc-adaptive\ca.crt `
    --cert .staging\pki\svc-adaptive\client.crt `
    --key .staging\pki\svc-adaptive\client.key `
    --topic alerts/v1/SITE_01/light/LGT_NODE_001 `
    --out-dir C:\secure\w6-capture --count 2 --timeout 180
```

Terminal 2: kích hoạt cảm biến (đưa nam châm vào/ra vị trí) để phát
`VEHICLE_ENTER` rồi `VEHICLE_EXIT`.

Kiểm chứng:

```powershell
& '.\.venv\Scripts\python.exe' tools\verify_firmware_alert.py `
    --payload-file C:\secure\w6-capture\alert-1-payload.json `
    --props-file C:\secure\w6-capture\alert-1-props.json `
    --topic alerts/v1/SITE_01/light/LGT_NODE_001 `
    --site SITE_01 --device-type light --device-id LGT_NODE_001 `
    --secret-file .staging\secrets\signing --last-event-seq 0
```

Kỳ vọng `OK code=VEHICLE_ENTER event_seq=1 ...`, rồi kiểm alert 2 với
`--last-event-seq 1`.

### Bước 8 — Xác nhận Adaptive Lighting cloud-side

Theo dõi service adaptive khi có alert:

```powershell
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml logs -f adaptive
```

Kỳ vọng:

```text
INFO adaptive VEHICLE_ENTER SITE_01/LGT_NODE_001 -> DIM 100% event_seq=...
INFO adaptive VEHICLE_EXIT  SITE_01/LGT_NODE_001 -> DIM 0% event_seq=...
```

Telemetry vào DB:

```powershell
docker compose --env-file .staging/compose.env -f docker-compose.staging.yml exec -T timescaledb `
  psql -U postgres -d pccom_staging -c `
  "select a.asset_code,t.sequence,t.source_time,t.power_w,t.energy_register_wh,t.illuminance_lx,t.clock_quality from lighting.telemetry_lighting t join lighting.assets a using (tenant_id,site_id,asset_id) order by t.source_time desc limit 5;"
```

Lưu ý: firmware hiện **không subscribe** `commands/v1/.../dim`, nên DIM command
được tạo/ký ở cloud nhưng **chưa actuate** trên bo. Đây là giới hạn đã biết,
không được ghi PASS cho actuation.

## 3. Checklist nghiệm thu (điền khi chạy thật)

| # | Hạng mục | Cách đo | Trạng thái | Bằng chứng |
| :-- | :-- | :-- | :-- | :-- |
| H1 | Flash `esp32_dev` lên bo thật | `pio run -t upload` không lỗi | PENDING | |
| H2 | BH1750 đọc lux thật | So sánh `metrics.ambient_lux` với lux kế | PENDING | |
| H3 | Hall/reed enter → move → exit | Log `VEHICLE_ENTER`/`EXIT`, không alert khi chỉ đổi vị trí | PENDING | |
| H4 | Alert tới broker, HMAC/`event_seq` đúng | `w6_capture.py` + `verify_firmware_alert.py` | PENDING | |
| H5 | Telemetry 10s mang `sensors`, `quality` đúng | Rút BH1750 → `DEGRADED`, cắm lại → `GOOD` | PENDING | |
| H6 | Staging mTLS 8883 từ bo | Bo kết nối bằng cert `esp32-<uuid>`; ACL own-only | PENDING | |
| H7 | Soak 4h | heap free, stack high-water, `dropped_*`, `event_seq` không gap bất thường | PENDING | |
| H8 | Reconnect WiFi/MQTT + LWT | Tắt WiFi/broker → LWT `offline` retained; bật lại → reconnect, `online` | PENDING | |
| H9 | Đấu dây/nguồn khớp pinout | Đối chiếu sơ đồ thật | PENDING (chờ sơ đồ) | |

## 4. Soak 4 giờ — mẫu ghi nhận

Ghi mỗi 30 phút (hoặc lấy từ log/metrics):

| Thời điểm | free heap | stack high-water (net/ingest/tele) | dropped_publishes | dropped_samples | queue_overflow | MQTT reconnect | event_seq cuối | Ghi chú |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| T+0h | | | | | | | | |
| T+1h | | | | | | | | |
| T+2h | | | | | | | | |
| T+3h | | | | | | | | |
| T+4h | | | | | | | | |

Tiêu chí tối thiểu (đề xuất, chốt với Tech Lead):

- Không reset/panic trong 4h.
- free heap không giảm đơn điệu (không rò rỉ).
- `event_seq` tăng đơn điệu; gap chỉ chấp nhận khi có log drop tương ứng.
- Reconnect WiFi/MQTT phục hồi < 30s; LWT `offline` retained đúng.

## 5. Biên bản ký nhận

| Vai trò | Tên | Ngày | Kết luận |
| :-- | :-- | :-- | :-- |
| IoT & Edge Developer | | | |
| ML Developer (Adaptive Lighting) | | | |
| Tech Lead | | | |

Chỉ khi H1–H9 **PASS** với bằng chứng lưu kèm mới đổi trạng thái W6 sang
nghiệm thu. Trước đó, mọi báo cáo phải giữ **PENDING / NOT RUN** cho phần cứng.
