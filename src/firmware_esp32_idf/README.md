# Firmware ESP32-WROOM-32 (ESP-IDF)

Project thay thế dần `src/firmware_esp32/` (Arduino). Đã sang mốc
**S2+S3+S4+W6:** telemetry Annex C, HMAC-SHA256, mTLS MQTT 5, đúng 3 task
FreeRTOS, hardening (watchdog, timeout/retry, chính sách queue), tool
provisioning, build profile `secure`, và cảm biến **BH1750 + Hall A3144/reed**
với alert `VEHICLE_ENTER`/`VEHICLE_EXIT`. Bằng chứng:
`docs/test_reports/FIRMWARE_S1_VALIDATION.md`, `FIRMWARE_S2_VALIDATION.md`,
`FIRMWARE_S3_VALIDATION.md`, `FIRMWARE_S4_VALIDATION.md`,
`FIRMWARE_W6_HOST_SIDE_VALIDATION.md`, và bảng tổng hợp
`docs/test_reports/FIRMWARE_AUDIT_S0_S7.md`.

**S2/S3/S4/W6 mới chỉ dừng ở mức build/kiểm chứng tĩnh + lab/host.** Chưa nạp
firmware, chưa provisioning/chạy soak 4h trên bo thật, chưa nghiệm thu cảm biến
thật. `esp32_secure` đã **build để kiểm chứng compile**, chưa flash, không
`espefuse burn`, không burn `FLASH_CRYPT_CNT`. Master secret chỉ tồn tại trên
host: firmware nhận và lưu **device key 32 byte** đã dẫn xuất, không nhận/lưu
master secret.

## Toolchain

- PlatformIO Core 6.2+, `platform = espressif32@6.11.0`, framework
  `platformio/framework-espidf@3.50401.0` = ESP-IDF **5.4.1**.
- `src_dir = main` vì project ESP-IDF dùng `main/`, không phải `src/` mặc định.
- Chạy từ thư mục này (venv nằm ở gốc repo):

```powershell
& '..\..\.venv\Scripts\python.exe' -m platformio run -e esp32_dev
& '..\..\.venv\Scripts\python.exe' -m platformio device monitor -e esp32_dev
```

## Hai profile sdkconfig

`platformio.ini` khai báo rõ từng env:

| Env | sdkconfig | SDKCONFIG_DEFAULTS | Flash encryption |
| :-- | :-- | :-- | :-- |
| `esp32_dev` | `sdkconfig.dev` | `sdkconfig.defaults.common;sdkconfig.defaults.dev` | OFF |
| `esp32_secure` | `sdkconfig.secure` | `sdkconfig.defaults.common;sdkconfig.defaults.secure` | ON + NVS encryption |

**Khi đổi profile hoặc sửa `sdkconfig.defaults.*`, phải xóa `sdkconfig.dev` /
`sdkconfig.secure` (và thư mục build của env tương ứng) rồi build lại.**
Nếu không, file sdkconfig đã sinh sẽ đè các giá trị defaults.

profile `esp32_secure` chỉ dành cho 1 bo dự phòng. Đã build ở S4 để kiểm chứng
compile; **vẫn không được flash khi chưa có phê duyệt riêng**. Không chạy
`espefuse burn`, không burn `FLASH_CRYPT_CNT`.

## Nạp lại sau khi bật flash encryption

Khóa flash encryption được **sinh trên chip**, không lưu trên host. Vì vậy không
dùng luồng `board_build.encryption_key` + `pio run -t encrypt` (cần host key).
Khi cần nạp app đã mã hóa, dùng trực tiếp IDF native:

```bash
idf.py encrypted-app-flash monitor
```

ROM download mode tự dùng eFuse key để mã hóa dữ liệu nạp; lệnh này **không**
tiêu bit `FLASH_CRYPT_CNT`. "3 lần" là số lần **tắt** flash encryption, không
phải số lần re-flash.

## Partition

`partitions.csv`: `app0` ở `0x20000` (0x150000), `app1` ở `0x170000` (0x150000),
không cần `spiffs`; `nvs_keys` giữ flag `encrypted`.

PlatformIO tạo `partitions.bin` trực tiếp từ CSV, nhưng firmware vẫn cần
`CONFIG_PARTITION_TABLE_CUSTOM=y` và
`CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions.csv"` (đã khai báo trong
`sdkconfig.defaults.common`) để config trong firmware khớp bảng nạp.

## Kiến trúc S2 (3 task ứng dụng)

| Task | Nhịp | Việc làm |
| :-- | :-- | :-- |
| `pccom-net` | sự kiện + 1s poll queue | WiFi STA, SNTP, mTLS MQTT 5, giữ LWT, **duy nhất** nơi gọi publish |
| `pccom-ingest` | theo `q_sample_req` + drain GPIO 50ms | Đọc cảm biến, dựng payload Annex C + alert, lấy sequence từ NVS, ký HMAC, đẩy vào `q_publish` |
| `pccom-tele` | `vTaskDelayUntil` 10s | Chỉ gửi yêu cầu lấy mẫu vào `q_sample_req` |

Không có task thứ tư. MQTT client của ESP-IDF tự tạo task nội bộ của nó.

### Hardening S3

- **TWDT:** cấu hình lại từ 5s (mặc định sdkconfig, có giám sát idle task) sang
  **30s**, `idle_core_mask=0`, `trigger_panic=true`. Cả 3 task được đăng ký và
  feed ở đầu mỗi vòng lặp; task thoát lỗi sẽ tự hủy đăng ký để không để entry
  "task đã chết" trong TWDT.
- **Thời gian/chờ mạng:** Network Manager chờ WiFi+SNTP tối đa **120s**, poll
  1s. Sau 10s chưa có IP gọi lại `esp_wifi_connect()`; sau 30s chưa sync gọi
  `esp_sntp_stop()` → `esp_sntp_init()` lại. Quá timeout thì task dừng có kiểm
  soát (không treo vĩnh viễn). Log thống kê mỗi **60s**.
- **Provisioning:** đọc UART với timeout 1s/lần và **idle timeout 120s**;
  hết thời gian trả `-ERR TIMEOUT` rồi `app_main` thử lại sau 3s.
- **Chính sách queue:**
  - `q_sample_req` (len 4): đầy thì **bỏ nhịp mới nhất**, không block nhịp 10s.
  - `q_publish` (len 8): đầy thì **drop-oldest**, giữ bản tin mới nhất.
  - MQTT chưa nối: bỏ bản tin khi lấy ra, **không đệm offline**.
  - Bộ đếm `dropped_samples`, `dropped_publishes`, `published`,
    `publish_failures`, `net_retries` chỉ để log, không đổi logic nghiệp vụ.

Phạm vi bản tin:

- Publish `telemetry/v1/{site}/{type}/{id}`, QoS 1, retain false,
  Content-Type `application/json`. Giá trị `ambient_lux` lấy từ **BH1750**;
  serialize bằng buffer tĩnh, không cấp phát heap lúc đóng gói.
- Publish `status/v1/{site}/{type}/{id}` = `online` lúc CONNECT và
  `offline` qua LWT, QoS 1, retain true, Will Delay Interval = 0, keepalive 15s.
- Mọi bản tin có User Properties `correlation_id`, `ts_ms`, `signature`;
  canonical `v1\n{topic}\n{cid}\n{ts_ms}\n{payload}`; khóa là **device key**
  `HMAC-SHA256(master_secret, "{site}/{type}/{id}")` do host dẫn xuất trước khi
  provisioning. Firmware chỉ copy 32 byte từ NVS (`pccom_copy_device_key`).
- **Không subscribe** `commands/v1/...`, không publish `dim/result`, không
  fallback offline. Topic/handler lệnh chỉ đặt chỗ trong `pccom_reserved.*`.

## W6 — Cảm biến BH1750 + Hall/Reed

Pinout mặc định nằm ở đầu `main/pccom_config.h`; **sửa trước khi flash bo khác**:

| Thành phần | Chân / giá trị |
| :-- | :-- |
| I2C SDA / SCL | GPIO21 / GPIO22 |
| BH1750 | `0x23`, I2C0 100 kHz, retry 5s khi lỗi |
| Vị trí xe 1/2/3/4 | GPIO27 / 26 / 25 / 33 |
| Số vị trí bật | 2 (`PCCOM_VEHICLE_POSITION_COUNT`) |
| Mức tích cực | Active-low, pull-up nội |
| Debounce | 40 ms |
| UART provisioning | GPIO16/17 (không dùng cho cảm biến) |

- ISR chỉ ghi `{position, level, tick}` vào `gpio_queue`; debounce và luật
  enter/exit chạy trong task ingestion. Xe di chuyển giữa các vị trí khi vẫn
  còn trong bãi **không** phát alert.
- Telemetry thêm object `sensors` (`occupancy`, `positions_mask`, `position`,
  `lux`, `lux_valid`, `bh1750_ok`) và đặt `quality=DEGRADED` khi lux không hợp
  lệ/BH1750 lỗi, đồng thời giữ lux hợp lệ cuối (không ghi 0 giả).
- Alert `alerts/v1/{site}/light/{id}`, `alert_code` `VEHICLE_ENTER`/`VEHICLE_EXIT`,
  `severity=INFO`, `event_seq` top-level. `event_seq` lưu riêng ở namespace
  `pccom_rt` key `event_seq`, không ảnh hưởng `sequence` telemetry.
- Không đệm offline: alert lúc chưa sẵn sàng thời gian/MQTT bị bỏ và **không**
  tiêu `event_seq`.
- Xe đã đỗ lúc boot hiện trong telemetry nhưng không phát `VEHICLE_ENTER` vì
  không có cạnh quan sát được.

Chạy test host cho cảm biến/payload/thiết bị ảo:

```powershell
& '..\..\.venv\Scripts\python.exe' -m unittest `
    tests.test_sensor_logic_host tests.test_firmware_payload_host `
    tests.test_w6_virtual_device -v
```

Bằng chứng chi tiết và checklist phần cứng (PENDING):
`docs/test_reports/FIRMWARE_W6_HOST_SIDE_VALIDATION.md`.

## Provisioning UART1 (lần đầu boot)

Nếu NVS chưa có cấu hình, `app_main` chặn và chờ khung trên UART1
(RX=GPIO16, TX=GPIO17, 115200 8N1):

```text
PCCOM:<base64(TLV)>,<crc32hex>\n
TLV = tag(1 byte) | length(2 byte big-endian) | value
```

TLV đầu tiên **bắt buộc** là version: `tag=0, length=1, value=0x01`. Khung
thiếu/sai version bị từ chối (`-ERR BAD_TLV`) trước khi ghi NVS.

CRC32-IEEE (poly `0xEDB88320`) tính trên **bytes TLV sau khi decode**, ghi
thành 8 chữ số hex. Firmware trả `+READY`, `+ACK` hoặc `-ERR <mã>`; **không
echo nội dung khung**, không log mật khẩu/PEM/secret.

| Tag | Trường | Bắt buộc |
| :-- | :-- | :-- |
| 0 | `version` = 1 (1 byte, phải đứng đầu) | có |
| 1 | `site_id` | có |
| 2 | `device_type` (`light`/`led_display`/`gateway`) | có |
| 3 | `device_id` | có |
| 4 | `broker_host` | có |
| 5 | `broker_port` (2 byte big-endian) | có |
| 6 | CA PEM của broker | có |
| 7 | client certificate PEM | có |
| 8 | client private key PEM | có |
| 9 | device key 32 byte (đã dẫn xuất trên host) | có |
| 10 | WiFi SSID | có |
| 11 | WiFi password | có |
| 12 | MQTT client id / username (CN cert) | có |

Các giá trị được lưu vào namespace NVS `pccom_cfg`; sequence nằm ở
`pccom_rt`. Với profile `secure`, NVS được mã hóa và khóa sinh trên chip.

### Tool sinh khung (S4, cập nhật S2 device-key)

Dùng **`tools/provision.py`** từ gốc repo (tool cũ `provision_esp32.py` chỉ giữ
lại để tương thích audit; nó gửi master secret dạng TLV tag 9 và **không còn
nên dùng để nạp bo**). Tool mới:

- dẫn xuất `device_key = HMAC-SHA256(master, "site/type/device")` trên host,
  gửi đúng **32 byte** ở tag 9; master secret không bao giờ rời host;
- chia TLV thành chunk ≤1024 byte, mỗi chunk có CRC32 riêng, kèm dòng tổng CRC;

```text
PCCOM:C<seq>/<total>:<base64(chunk)>,<crc32chunk>\n
PCCOM:S<crc32(tổng TLV)>\n
```

Firmware trả `+OK` cho mỗi chunk, `+ACK` khi tổng CRC khớp và đã ghi NVS, hoặc
`-ERR <mã>`. Vẫn nhận frame đơn cũ `PCCOM:<base64(TLV)>,<crc32>`.

```powershell
# 1. Sinh khung vào file nhạy cảm (nằm ngoài repo)
& '.\.venv\Scripts\python.exe' tools\provision.py build `
    --device-id LGT_NODE_001 --broker-host mqtt.dev.pccom.test `
    --broker-port 8885 --wifi-ssid LAB_WIFI `
    --ca-pem generated\mqtt\field-ca.crt `
    --cert-pem generated\test-clients\dev_SITE_01_LGT_NODE_001.crt `
    --key-pem generated\test-clients\dev_SITE_01_LGT_NODE_001.key `
    --signing-secret-file C:\secure\master.secret `
    --wifi-pass-file C:\secure\wifi.pass `
    --out C:\secure\LGT_NODE_001.chunks

# 2. Chỉ in metadata an toàn để đối chiếu trước khi nạp
& '.\.venv\Scripts\python.exe' tools\provision.py show --in C:\secure\LGT_NODE_001.chunks
```

`show` chỉ in `lines`, `tlv_bytes`, `tags`, `device_key_len`, `fingerprint` —
không in PEM, key hay secret. Thay `--out` bằng `--port COMx` (ở lệnh `send`)
để đợi `+READY`, gửi từng chunk và in phản hồi. WiFi password và master secret
đọc từ file, biến môi trường (`PCCOM_WIFI_PASS`, `PCCOM_SIGNING_SECRET`) hoặc
prompt ẩn — không nhận qua đối số dòng lệnh. File khung có đuôi `*.chunks` phải
đặt ngoài repo.

### Kiểm chứng host-side (không cần bo)

- `python -m unittest tests.test_firmware_audit -v` (11 test: device key/chunk
  CRC/`PROV SHOW` không lộ secret, payload qua jsonschema+`verify_envelope`,
  hợp đồng S3/S5/S7 trong source).
- `python -m unittest discover -s tests -p "test_*.py"` → **123 test OK**,
  gồm vector cảm biến, payload renderer và thiết bị ảo W6.
- `tools/negative_mtls_matrix.py --all` → 8/8 ca mTLS âm bị từ chối đúng mã lỗi
  (chạy lab, không cần bo).
- `tools/soak_collector.py --self-test 5 --interval-sec 1 --out <temp>.json`
  kiểm tra collector bằng payload mẫu; **không** thay thế soak 4h trên bo.
- `tools/verify_firmware_telemetry.py` kiểm chứng payload capture được: schema,
  topic, User Properties, HMAC và sequence nối tiếp. Không in secret.
- `tools/verify_firmware_alert.py` kiểm chứng alert `VEHICLE_ENTER`/`EXIT`:
  topic, schema, HMAC, `ts_ms` khớp User Property và `event_seq` nối tiếp.
  Không in payload/secret.
- Quy trình S5–S7 khi có bo: `docs/test_reports/FIRMWARE_S5_S7_RUNBOOK.md`.
- Báo cáo W6 host-side: `docs/test_reports/FIRMWARE_W6_HOST_SIDE_VALIDATION.md`.

Khi cần thay broker/dev/profile, phải xóa `sdkconfig.dev` / `sdkconfig.secure`
và build lại env tương ứng như mô tả ở phần trên.
