# W6 — Kiểm chứng host-side cho BH1750 + Hall/Reed (software-first)

Ngày: 2026-12-06. Phạm vi: **driver cảm biến, payload thật, test host và thiết bị
ảo — không cần bo**. Tài liệu này là bằng chứng phần mềm; **chưa phải nghiệm thu
phần cứng**. Mọi hạng mục cần bo thật (Staging mTLS, cảm biến thật, soak heap,
reconnect, LWT thật) giữ trạng thái **PENDING / NOT RUN** ở cuối.

Lý do chọn hướng software-first: máy hiện tại chỉ có `COM3`
(`Intel(R) Active Management Technology - SOL`), không phải ESP32; chưa có bo,
chưa có phê duyệt flash và Staging vẫn thiếu hostname/CA/cert/ACL/HMAC model.

## 1. Mục tiêu và phạm vi

Trong phạm vi:

| Hạng mục | Trạng thái |
| :-- | :-- |
| Driver BH1750 (I2C) + Hall A3144/reed (GPIO ISR + debounce) | Xong (compile + host test) |
| Logic thuần: đổi raw→lux, debounce, cạnh enter/exit | Xong, test host |
| Telemetry Annex C mang trạng thái cảm biến | Xong |
| Alert `VEHICLE_ENTER` / `VEHICLE_EXIT` đã ký HMAC | Xong (payload + verifier) |
| Renderer không cấp phát heap, buffer tĩnh | Xong |
| Thiết bị ảo replay enter → move → exit | Xong, test host |
| Build `esp32_dev` | **SUCCESS** |
| Nghiệm thu trên bo thật | **PENDING** |

Ngoài phạm vi (cần phê duyệt sau):

- Điều khiển PWM/relay, subscribe `commands/v1/.../dim`, publish `dim/result`.
- Port toàn bộ `SafetySupervisor` sang ESP-IDF.
- Contract `events/v1` (đang chờ Tech Lead Hào chốt; tạm dùng `alerts/v1`).

## 2. Kiến trúc đã giữ nguyên

- Đúng **3 task ứng dụng**: `pccom-net` (Network Manager), `pccom-ingest`
  (Ingestion), `pccom-tele` (Telemetry). Không thêm task thứ tư; ISR chỉ đẩy
  edge vào `gpio_queue`, không xử lý nghiệp vụ.
- **Network Manager là nơi duy nhất** gọi `esp_mqtt_client_publish()`.
- Serialize bằng `snprintf` vào buffer tĩnh (`pccom_payload.c`); reject nếu
  buffer không đủ chỗ thay vì cắt cụt rồi ký.
- Không log/commit PEM, private key, WiFi password hay HMAC secret.
- Không đệm offline: khi SNTP/MQTT chưa sẵn sàng, sự kiện bị bỏ và **không**
  tiêu `event_seq`.

Luồng W6:

```text
Hall/Reed GPIO --ISR--> gpio_queue --> pccom-ingest (drain 50ms)
                                        |-- debounce 40ms
                                        |-- occupancy edge (enter/exit)
                                        |-- render + HMAC --> q_publish --> pccom-net

BH1750 (I2C) <-- pccom-ingest đọc mỗi 10s (telemetry) / retry 5s khi lỗi
```

## 3. Cấu hình phần cứng mặc định

Chỉnh trong `src/firmware_esp32_idf/main/pccom_config.h` trước khi flash bo
khác. Đây là **giá trị mặc định**, chưa đối chiếu sơ đồ đấu dây thực tế.

| Thành phần | Chân / giá trị |
| :-- | :-- |
| I2C SDA / SCL | GPIO21 / GPIO22 |
| BH1750 address / bus | `0x23` / I2C0, 100 kHz |
| BH1750 retry khi lỗi | 5000 ms |
| Vị trí xe 1/2/3/4 | GPIO27 / 26 / 25 / 33 |
| Số vị trí bật mặc định | 2 (`PCCOM_VEHICLE_POSITION_COUNT`) |
| Mức tích cực | Active-low, pull-up nội |
| Debounce | 40 ms |
| `gpio_queue` | 16 phần tử |
| UART provisioning | GPIO16/17 (giữ nguyên, không dùng cho cảm biến) |

GPIO34–39 được tránh vì không có pull-up nội. Nếu sơ đồ thật khác (số vị trí,
mức tích cực, chân), sửa các hằng số trên và chạy lại test host.

## 4. File đã thêm/sửa

| File | Vai trò |
| :-- | :-- |
| `main/pccom_sensor_logic.h/.c` | Logic thuần: raw→lux, debounce, occupancy edge; không phụ thuộc ESP-IDF |
| `main/pccom_sensors.h/.c` | I2C master + BH1750, GPIO ISR + queue, retry idempotent, health/invalid |
| `main/pccom_payload.h/.c` | Renderer telemetry + vehicle alert, không heap, chống cắt cụt |
| `main/pccom_nvs.h/.c` | `pccom_nvs_next_event_sequence()` dùng key `event_seq` riêng |
| `main/pccom_telemetry.c` | Bỏ ADC lux proxy; drain GPIO 50ms; đọc BH1750 10s; telemetry `sensors`; alert đã ký; drop-oldest |
| `main/main.c` | Tạo `gpio_queue`, gọi `pccom_sensors_init()`, stack ingestion 8192, vẫn đúng 3 task |
| `main/pccom_config.h` | Hằng số W6, `pccom_gpio_event_t`, `ctx.gpio_queue` |
| `main/CMakeLists.txt` | Khai báo 3 source mới (PlatformIO không tự compile file không liệt kê) |
| `tests/cpp/test_sensor_logic.cpp` | Vector lux/debounce/enter–move–exit |
| `tests/cpp/payload_harness.c` | Harness render telemetry/alert cho test Python |
| `tests/cpp/w6_virtual_device.c` | Thiết bị ảo phát edge tổng hợp và render alert |
| `tests/test_sensor_logic_host.py` | Compile + chạy vector logic trên host |
| `tests/test_firmware_payload_host.py` | Parse payload, kiểm HMAC/schema/event_seq, reject buffer nhỏ, CLI không lộ secret |
| `tests/test_w6_virtual_device.py` | Replay enter → move → exit, chỉ enter/exit thành alert |
| `tools/verify_firmware_alert.py` | Kiểm chứng alert capture thật: HMAC/topic/schema/`event_seq` |

## 5. Hợp đồng bản tin

### 5.1 Telemetry

Giữ Annex C, thêm object top-level `sensors` (schema cho phép thuộc tính thừa,
`tools/verify_firmware_telemetry.py` bỏ qua field lạ):

```json
{"schema_version":"1.0.0","message_id":"11111111-1111-4111-8111-111111111111","asset_id":"LGT_NODE_001","sequence":7,"source_time":1794660440,"metrics":{"power_w":48.10,"energy_wh":125.47,"voltage_v":220.10,"current_a":0.218,"power_factor":0.95,"temperature_c":47.00,"ambient_lux":123.4},"sensors":{"occupancy":true,"positions_mask":1,"position":1,"lux":123.4,"lux_valid":true,"bh1750_ok":true},"brightness_pct":50,"relay_state":true,"quality":"GOOD"}
```

- `quality=DEGRADED` khi lux không hợp lệ hoặc BH1750 lỗi; **giữ lux hợp lệ
  cuối** trong `metrics.ambient_lux` và `sensors.lux`, không ghi 0 giả.
- `position` là vị trí active thấp nhất (1-based), `0` khi trống.

### 5.2 Vehicle alert

Topic `alerts/v1/{site}/light/{id}`, QoS 1, retain false, `severity=INFO`,
`event_seq` top-level. Dùng `alerts/v1` cho tới khi Hào chốt `events/v1`.

```json
{"schema_version":"1.0.0","alert_code":"VEHICLE_ENTER","severity":"INFO","message":"Vehicle entered parking position","device_id":"LGT_NODE_001","ts_ms":1794660440618,"source_time":1794660440,"event_seq":3,"sensors":{"occupancy":true,"positions_mask":2,"position":2,"lux":88.8,"lux_valid":true,"bh1750_ok":true}}
```

```json
{"schema_version":"1.0.0","alert_code":"VEHICLE_EXIT","severity":"INFO","message":"Vehicle exited parking position","device_id":"LGT_NODE_001","ts_ms":1794660440618,"source_time":1794660440,"event_seq":4,"sensors":{"occupancy":false,"positions_mask":0,"position":0,"lux":88.8,"lux_valid":true,"bh1750_ok":true}}
```

Quy tắc:

- Chỉ cạnh **thay đổi hiện diện tổng thể** mới phát alert. Xe di chuyển giữa 2
  vị trí khi vẫn còn trong bãi → không alert.
- Xe đã đỗ lúc boot: telemetry phản ánh `occupancy=true` nhưng **không** phát
  `VEHICLE_ENTER` vì không quan sát được cạnh.
- `event_seq` lưu ở namespace `pccom_rt`, key `event_seq`, tách khỏi `sequence`
  telemetry (key `seq`) để alert không làm đứt mạch telemetry.
- Alert bị bỏ khi chưa sẵn sàng thời gian/MQTT và **không** tăng `event_seq`.
- Queue `q_publish` (len 8) drop-oldest: nếu overflow có thể mất một alert;
  `event_seq` vẫn tăng nên verifier sẽ thấy gap — cần theo dõi khi soak.

## 6. Bằng chứng kiểm chứng host-side

Chạy từ gốc repo với venv sẵn có:

```powershell
& '.\.venv\Scripts\python.exe' -m unittest discover -s tests -v
& '.\.venv\Scripts\python.exe' -m unittest tests.test_sensor_logic_host tests.test_firmware_payload_host tests.test_w6_virtual_device -v
```

Kết quả lần chạy cuối:

```text
Ran 123 tests in 7.050s
OK
```

Trong đó W6 mới:

| Test | Nội dung |
| :-- | :-- |
| `test_sensor_logic_host` (1) | raw 0xFFFF → invalid; vector lux; debounce 40ms; enter khi mask 0→khác 0; không exit khi đổi vị trí; exit khi về 0 |
| `test_firmware_payload_host` (7) | telemetry GOOD kèm `sensors` + HMAC; DEGRADED giữ lux cuối; alert enter/exit + HMAC; `event_seq` nối tiếp; reject buffer 16 byte; tamper bị từ chối; CLI không in secret |
| `test_w6_virtual_device` (1) | Replay enter → move vị trí → exit; chỉ 2 alert enter/exit, `event_seq` 1→2, HMAC hợp lệ |

Test compile chính source firmware bằng `g++ -std=c++17 -Wall -Wextra -Werror`,
nên lỗi kiểu/biên dịch trong `pccom_sensor_logic.c` và `pccom_payload.c` sẽ làm
test fail, không chỉ kiểm tra logic Python.

Kiểm chứng một capture alert thật (khi có bo):

```powershell
& '.\.venv\Scripts\python.exe' tools\verify_firmware_alert.py `
    --payload-file C:\secure\captured-alert.json `
    --props-file C:\secure\props.json `
    --topic alerts/v1/SITE_01/light/LGT_NODE_001 `
    --site SITE_01 --device-type light --device-id LGT_NODE_001 `
    --secret-file C:\secure\master.secret --last-event-seq 2
```

Tool chỉ in `OK code=... event_seq=... message_id=... ts_ms=...`; từ chối sai
topic, sai `device_id`, `ts_ms` lệch User Property, HMAC sai, `event_seq` không
nối tiếp; không in payload/secret.

## 7. Bằng chứng build firmware

```powershell
& '..\..\.venv\Scripts\python.exe' -m platformio run -e esp32_dev
```

```text
RAM:   [=         ]  11.5% (used 37592 bytes from 327680 bytes)
Flash: [=======   ]  73.1% (used 1006088 bytes from 1376256 bytes)
======================== [SUCCESS] Took 125.96 seconds ========================
esp32_dev      SUCCESS   00:02:05.964
```

So với mốc trước W6 (RAM 11.5%, Flash 71.5%): Flash tăng do driver cảm biến +
renderer; vẫn còn dư đáng kể cho app partition `0x150000`. `esp32_secure`
**chưa build lại** trong lượt này; khi cần, build compile-only như S4 và không
flash.

## 8. Checklist nghiệm thu phần cứng — PENDING / NOT RUN

Không mục nào dưới đây được coi là PASS cho tới khi chạy trên bo thật với
Staging/cert/ACL đã được duyệt.

| # | Hạng mục | Trạng thái |
| :-- | :-- | :-- |
| H1 | Nạp `esp32_dev` lên ESP32-WROOM-32 thật | NOT RUN |
| H2 | BH1750 đọc lux thật, đối chiếu lux kế | NOT RUN |
| H3 | Hall A3144/reed: enter, di chuyển vị trí, exit trên bo thật | NOT RUN |
| H4 | `VEHICLE_ENTER`/`VEHICLE_EXIT` tới broker, verify HMAC/`event_seq` | NOT RUN |
| H5 | Telemetry 10s mang `sensors`, `quality` đúng khi rút BH1750 | NOT RUN |
| H6 | Staging mTLS 8883, CA/cert/ACL/HMAC model đã duyệt | NOT RUN |
| H7 | Soak 4h: heap, stack high-water, `dropped_*`, `event_seq` không gap | NOT RUN |
| H8 | Reconnect WiFi/MQTT, LWT `offline` retained thật | NOT RUN |
| H9 | Đấu dây/nguồn thật khớp pinout mặc định | NOT RUN (chờ xác nhận sơ đồ) |

Điều kiện mở khoá H6–H8: Tech Lead Hào xác nhận hostname/CA/client cert/ACL,
HMAC model, MQTT5 và NTP; lab cert hết hạn `2026-12-04` cần cấp lại.

## 9. Rủi ro và câu hỏi mở

1. **Pinout/số vị trí** chưa đối chiếu sơ đồ thật; mặc định 2 vị trí,
   active-low, GPIO27/26. Cần xác nhận trước H1/H3/H9.
2. **Contract alert**: `alerts/v1` + `VEHICLE_ENTER/EXIT` + `sensors` +
   `event_seq` cần Hào/ML sign-off; nếu chuyển sang `events/v1` phải sửa
   `build_topic`, verifier và test.
3. **`adaptive_target_pct` / trường `sensors`**: hiện chỉ có `sensors`; nếu ML
   cần thêm trường điều khiển thì mở rộng renderer + schema.
4. **Alert khi queue overflow**: drop-oldest có thể mất một alert; cần quyết
   định có chấp nhận gap `event_seq` trong soak hay phải block/ưu tiên alert.
5. Không có offline buffer: alert phát sinh lúc mất mạng bị mất. Cần xác nhận
   đây là hành vi mong muốn cho W6.

## 10. Việc tiếp theo

1. Chốt pinout/số vị trí và contract alert với Hào/ML.
2. Khi có bo + cert + Staging: chạy H1–H9, ghi
   `docs/test_reports/FIRMWARE_W6_HARDWARE_VALIDATION.md`.
3. Chỉ sau khi H1–H9 PASS mới đổi trạng thái W6 sang nghiệm thu.
