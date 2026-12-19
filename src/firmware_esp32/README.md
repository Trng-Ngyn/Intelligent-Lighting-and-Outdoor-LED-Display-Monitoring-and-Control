# ESP32 Lighting Controller Firmware

**Phân hệ:** IoT & Edge — Lighting Control
**Nền tảng build:** ESP32-WROOM-32 / PlatformIO / Arduino
**PlatformIO env:** `esp32dev`, `espressif32@6.10.0` (Arduino-ESP32 2.x LEDC API)

## 1. Luồng điều khiển

```text
MQTT command -> validation/expiry -> Thermal Engine + Offline Fallback
             -> Safety Supervisor -> LightingOutputManager
             -> PWM-to-0-10V (selected by default) OR DALI adapter
```

`SafetySupervisor` là nơi quyết định `final_brightness_pct`. `LightingOutputManager` chỉ gọi backend đã chọn. Không gửi đồng thời PWM và DALI đến cùng một driver.

## 2. Backend đầu ra

### PWM-to-0–10V (backend mặc định)

- ESP32 GPIO18 xuất PWM 5kHz, 12-bit bằng LEDC.
- Tín hiệu GPIO là PWM logic 3.3V, phải đưa qua module PWM-to-0–10V bên ngoài.
- Không nối GPIO18 trực tiếp vào chân DIM+/DIM− 0–10V của LED Driver.
- Cần xác nhận converter chấp nhận logic 3.3V; nếu converter yêu cầu 5V phải dùng level shifter phù hợp.
- `PwmFadeController` tạo ramp không blocking, mặc định 4 giây.

### DALI DT6

- `DaliLogarithmicArcPowerMapper` chuyển brightness % sang Arc Power Level 0–254.
- `DaliBusAdapter` và `DaliControllerOutput` cung cấp adapter contract cho module DALI Master cách ly.
- Module-specific `IDaliMasterModule` vẫn phải được triển khai theo datasheet của module Lab. Firmware mặc định không chọn DALI vì model giao tiếp chưa được xác định trong repository.
- Không nối GPIO ESP32 trực tiếp vào DA/DA; phải dùng DALI Master/transceiver và bus power supply phù hợp.

Chọn backend tại `include/config.h` bằng `LIGHTING_OUTPUT_BACKEND`. Nếu chọn DALI khi chưa có driver module-specific, firmware sẽ fail-closed và giữ relay OFF.

## 3. Safety policy

| Điều kiện | Hành động |
|---|---|
| Nhiệt độ ≤75°C | Không thermal derating |
| Nhiệt độ >75°C và ≤90°C | Brightness × 0.8 |
| Nhiệt độ >90°C | Output OFF + relay OFF |
| Shutdown recovery | Nhiệt độ dưới 75°C liên tục 300 giây |
| NTC invalid/chưa cấu hình | Safety Supervisor giới hạn 30%; OFF theo lịch vẫn được phép |
| MQTT mất kết nối >300 giây | Chuyển local schedule nếu RTC hợp lệ |
| RTC invalid | Giữ mức sáng hợp lệ gần nhất; không tự tính lịch |

Lịch fallback: 18:00–22:00 100%; 22:00–00:00 70%; 00:00–05:00 40%; 05:00–05:30 dùng lux/hysteresis; 05:30–18:00 OFF.

## 4. Cấu hình cảm biến

- NTC ADC: GPIO35, ADC1. `NTC_SENSOR_CONFIGURED` mặc định `0`.
- Thông số mặc định 10kΩ/Beta 3950 chỉ là ví dụ. Chỉ bật NTC sau khi xác nhận datasheet, điện trở cố định và topology phân áp.
- LDR ADC: GPIO34; phép đổi ADC sang lux hiện là ước lượng, cần hiệu chuẩn hoặc thay bằng BH1750.
- Relay: GPIO23, active HIGH theo cấu hình mặc định; xác nhận module relay thật trước khi đấu tải.

## 5. Build firmware

```bash
cd src/firmware_esp32
pio run -e esp32dev
```

Build này cần PlatformIO và thư viện khai báo trong `platformio.ini`. Nếu nâng Arduino-ESP32 lên 3.x, phải rà soát API LEDC vì firmware hiện dùng API 2.x (`ledcSetup`, `ledcAttachPin`, `ledcWrite(channel, duty)`).

## 6. Host tests khi chưa có board

Từ root repository:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p "test_scrum28_output.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_lighting_control.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_safety_supervisor.py" -v
./tools/test_scrum28_cpp.sh
```

Host tests xác nhận logic, không thay thế PlatformIO build hoặc kiểm thử trên ESP32/Driver thật.

## 7. Tài liệu liên quan

- `docs/w5/iot/SCRUM-28_IMPLEMENTATION_GUIDE.md`
- `docs/w5/iot/SCRUM-28_HARDWARE_TEST_REPORT_TEMPLATE.md`
- `docs/w5/iot/SCRUM-28_TEST_REPORT.md`
- `docs/w5/iot/SCRUM-28_FILE_MANIFEST.md`

**Trạng thái nghiệm thu:** software/host preparation có test; hardware-in-the-loop và physical output verification đang PENDING do chưa có mạch/driver thật.
