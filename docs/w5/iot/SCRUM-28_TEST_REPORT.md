# SCRUM-28 — Báo cáo kiểm thử phần mềm và trạng thái phần cứng

**Phạm vi:** Host/software verification trước khi có ESP32, DALI Master, PWM-to-0–10V converter và LED Driver thật.  
**Trạng thái:** SOFTWARE HOST TESTS PASS; PLATFORMIO/HARDWARE TESTS PENDING.

## 1. Kết quả Python tests

| Bộ test | Số test | Kết quả |
|---|---:|---|
| `tests/test_scrum28_output.py` | 17 | PASS |
| `tests/test_lighting_control.py` | 17 | PASS |
| `tests/test_safety_supervisor.py` | 25 | PASS |
| **Tổng các bộ test liên quan** | **59** | **59 PASS** |

Các nội dung đã kiểm tra:

- DALI Arc Power mapping tại các điểm tham chiếu 0.1%, 1%, 3%, 10%, 20%, 50%, 100%.
- DALI OFF, giới hạn physical min/max, reject giá trị không hợp lệ và không phát 255 như mức dimming.
- PWM duty 12-bit và điện áp analog 0–10V lý tưởng.
- Chọn một backend duy nhất; lỗi bus và lệnh không được Safety Supervisor cho phép.
- PWM software Fade up/down trong 4 giây.
- Chuyển đổi NTC 10k/Beta3950 và phát hiện ADC sát rail.
- Thermal Derating, Shutdown, 300 giây hồi phục và Offline Fallback.

## 2. Kết quả C++ host tests

Đã chạy:

```bash
./tools/test_scrum28_cpp.sh
```

Kết quả:

```text
SCRUM28_CPP_HOST_TESTS: PASS
SCRUM28_CPP_HOST_AND_SAFETY_TESTS: PASS
```

Script compile/run host test cho DALI Arc Power Mapper, PWM mapper, output manager, DALI bus/output adapter, PWM Fade, NTC converter và Safety Supervisor. Đồng thời compile riêng các module C++ Thermal Engine, Offline Fallback Manager và DALI Fade Controller.

Host test dùng stub cho một số hàm Arduino/LEDC. Vì vậy, kết quả này không thay thế PlatformIO build hoặc nạp lên ESP32 thật.

## 3. Toàn bộ Python test suite

Đã thử chạy toàn bộ:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p "test_*.py" -v
```

Lần chạy kiểm tra trước khi bổ sung hai integration tests cuối cùng ghi nhận 269 test cases, 6 skipped và 5 import errors. Các import errors xuất phát từ dependency `paho-mqtt` chưa được cài trong môi trường chạy, ảnh hưởng các module test Adaptive Controller/Core API/MQTT client. Không xem toàn bộ repository test suite là green.

Các bộ test liên quan trực tiếp tới Lighting Control và Safety Supervisor đã chạy độc lập và PASS như bảng ở Mục 1.

## 4. PlatformIO build

**PENDING / NOT RUN.** Môi trường thực thi hiện tại không có PlatformIO CLI (`pio`), do đó chưa xác nhận compile firmware Arduino ESP32 hoàn chỉnh. Cần chạy trên máy phát triển có PlatformIO:

```bash
cd src/firmware_esp32
pio run -e esp32dev
```

## 5. Hardware-in-the-loop

**PENDING / NOT RUN — không có board/driver để đo.**

| Hạng mục | Trạng thái | Lý do |
|---|---|---|
| ESP32 PWM GPIO18 | PENDING | Chưa có board |
| PWM-to-0–10V output voltage | PENDING | Chưa có converter và DMM |
| DALI bus/DT6 Arc Power | PENDING | Chưa có DALI Master model-specific và driver thật |
| Fade physical smoothness | PENDING | Chưa có LED load |
| NTC calibration | PENDING | Chưa có NTC thực tế và nhiệt kế tham chiếu |
| Thermal 75°C/90°C | PENDING | Chưa có mạch cảm biến và setup mô phỏng nhiệt an toàn |
| MQTT loss >300s to local schedule | PENDING | Có thể host-test logic; chưa xác minh đèn thật |
| Relay cut-off | PENDING | Chưa có relay/load thật |

## 6. Kết luận

- Software logic được bổ sung và các host tests liên quan đều PASS.
- Firmware `main.cpp` đã được chỉnh để đưa lệnh qua Safety Supervisor, PWM output manager, software Fade, Thermal Engine và Offline Fallback.
- Chưa có PlatformIO build trên môi trường này; cần chạy lệnh build ở Mục 4.
- DALI Master adapter hiện là contract/adapter layer. Chưa có driver module-specific vì repository không chứa model/datasheet của module Lab.
- `NTC_SENSOR_CONFIGURED=0` mặc định để tránh dùng thông số NTC minh họa như dữ liệu thật. Phải cấu hình sau khi xác nhận cảm biến.
- Không có kết quả đo phần cứng nào được đánh dấu PASS.
