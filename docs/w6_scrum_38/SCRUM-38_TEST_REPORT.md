# SCRUM-38 — Báo cáo kiểm thử phần mềm và trạng thái HIL

**Phạm vi:** Host-side integration tests cho output, Fade, Thermal Derating, Shutdown, recovery và Offline Fallback.  
**Trạng thái:** HOST TESTS PASS; HARDWARE-IN-THE-LOOP PENDING / NOT RUN.

## 1. Scrum 38 integration tests

File: `tests/test_scrum38_integration.py`

| Test case | Kết quả |
|---|---|
| Safety decision → PWM output simulator → Fade 4 giây | PASS |
| Thermal 80°C: 80% × 0.8 = 64% | PASS |
| Thermal 91°C: shutdown target 0% | PASS |
| Recovery chỉ sau 300 giây liên tục dưới 75°C | PASS |
| MQTT offline 301 giây: local schedule | PASS |
| Offline với clock invalid: HOLD, không đoán lịch | PASS |
| DALI simulator map 50% → Arc Power 229, output unverified | PASS |
| **Tổng** | **7/7 PASS** |

## 2. Regression tests

| Bộ test | Số test | Kết quả |
|---|---:|---|
| `tests/test_scrum28_output.py` | 17 | PASS |
| `tests/test_lighting_control.py` | 17 | PASS |
| `tests/test_safety_supervisor.py` | 25 | PASS |
| **Tổng** | **59** | **59 PASS** |

## 3. C++ host tests

Chạy `bash tools/test_scrum28_cpp.sh`.

Kết quả:

```text
SCRUM28_CPP_HOST_TESTS: PASS
SCRUM28_CPP_HOST_AND_SAFETY_TESTS: PASS
```

## 4. Phạm vi không được tuyên bố PASS

| Hạng mục | Trạng thái | Lý do |
|---|---|---|
| PlatformIO ESP32 target build | PENDING / NOT RUN | Chưa có PlatformIO CLI/target build evidence trong môi trường thực thi hiện tại |
| Web Console → MQTT → ESP32 thật | PENDING / NOT RUN | Host tests bắt đầu sau command-validation boundary |
| PWM-to-0–10V điện áp thật | PENDING / NOT RUN | Chưa có converter và đồng hồ đo |
| DALI bus và DT6 driver thật | PENDING / NOT RUN | Chưa có module-specific DALI Master driver/model |
| Fade quang học và flicker | PENDING / NOT RUN | Chưa có cụm đèn và thiết bị đo |
| NTC calibration / 75°C / 90°C trên mạch | PENDING / NOT RUN | Chưa có NTC thực tế và nhiệt kế tham chiếu |
| Relay cut-off thực tế | PENDING / NOT RUN | Chưa có relay/load thật |
| MQTT loss >300s trên đèn thật | PENDING / NOT RUN | Chưa có ESP32/driver thật |

## 5. Cách chạy lại

```bash
bash tools/run_scrum38_host_validation.sh
```

Script chạy 7 Scrum 38 integration tests, 59 regression tests và C++ host tests.

## 6. Kết luận

Phần software integration verification và HIL preparation của Scrum 38 đã được bổ sung. Kết quả host test xác nhận logic phần mềm theo các kịch bản đã liệt kê. Chưa thể nghiệm thu hoàn tất cụm đèn LED thực tế hoặc phát hành biên bản đo phần cứng PASS khi chưa có thiết bị và số liệu đo.
