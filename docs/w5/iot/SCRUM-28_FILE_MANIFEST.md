# SCRUM-28 — Danh sách file thay đổi

## A. File mới — Python software

| File | Mục đích |
|---|---|
| `src/lighting_control/output/__init__.py` | Export các lớp output và mapper. |
| `src/lighting_control/output/arc_power_mapper.py` | Ánh xạ brightness % sang DALI Arc Power theo đường cong logarithmic. |
| `src/lighting_control/output/pwm_mapper.py` | Chuyển brightness % thành duty PWM 12-bit và điện áp 0–10V lý tưởng. |
| `src/lighting_control/output/backends.py` | Protocol backend, DALI/PWM simulator; simulator không giả mạo physical feedback. |
| `src/lighting_control/output/manager.py` | Chọn duy nhất backend và chặn output nếu SafetyDecision không authorize. |
| `src/lighting_control/output/fade.py` | Software Fade non-blocking cho PWM. |
| `src/lighting_control/sensors/__init__.py` | Export tiện ích cảm biến. |
| `src/lighting_control/sensors/ntc.py` | Chuyển ADC NTC sang °C bằng phương trình Beta, cấu hình được. |

## B. File mới — ESP32 C++ firmware

| File | Mục đích |
|---|---|
| `src/firmware_esp32/include/lighting_control/output/arc_power_mapper.h` | Khai báo mapper DALI logarithmic. |
| `src/firmware_esp32/src/lighting_control/output/arc_power_mapper.cpp` | Triển khai công thức nghịch đảo DALI logarithmic. |
| `src/firmware_esp32/include/lighting_control/output/pwm_010v_mapper.h` | Khai báo chuyển đổi % sang duty và điện áp dự kiến. |
| `src/firmware_esp32/src/lighting_control/output/pwm_010v_mapper.cpp` | Triển khai PWM mapping. |
| `src/firmware_esp32/include/lighting_control/output/lighting_output.h` | Interface output dùng chung và LightingOutputManager. |
| `src/firmware_esp32/src/lighting_control/output/lighting_output.cpp` | Chọn backend đơn và quản lý lệnh output. |
| `src/firmware_esp32/include/lighting_control/output/esp32_pwm_010v_output.h` | Khai báo ESP32 LEDC PWM output. |
| `src/firmware_esp32/src/lighting_control/output/esp32_pwm_010v_output.cpp` | Xuất PWM 3.3V logic bằng LEDC; cần converter ngoài. |
| `src/firmware_esp32/include/lighting_control/output/pwm_fade_controller.h` | Khai báo software fade không blocking. |
| `src/firmware_esp32/src/lighting_control/output/pwm_fade_controller.cpp` | Ramp PWM theo thời gian, hỗ trợ millis wrap. |
| `src/firmware_esp32/include/lighting_control/output/dali_bus_adapter.h` | Hợp đồng cho module DALI Master cụ thể và adapter IDaliBus. |
| `src/firmware_esp32/src/lighting_control/output/dali_bus_adapter.cpp` | Validate địa chỉ/arc power/fade setting và delegate sang module master. |
| `src/firmware_esp32/include/lighting_control/output/dali_output_adapter.h` | Nối DALI Controller vào output backend dùng chung. |
| `src/firmware_esp32/src/lighting_control/output/dali_output_adapter.cpp` | Adapter DALI controller → ILightingOutput. |
| `src/firmware_esp32/include/lighting_control/ntc_thermistor.h` | Cấu hình NTC và API chuyển ADC. |
| `src/firmware_esp32/src/lighting_control/ntc_thermistor.cpp` | Công thức Beta chuyển ADC thành nhiệt độ. |

## C. File mới — tests và tài liệu

| File | Mục đích |
|---|---|
| `tests/test_scrum28_output.py` | 17 unit tests Python cho DALI, PWM, backend manager, Fade và NTC. |
| `tests/cpp/test_scrum28_output.cpp` | C++ host tests cho mapper, backend, DALI adapter, Fade và NTC. |
| `tests/cpp/host_stubs/Arduino.h` | Stub tối thiểu để compile một số module C++ trên host. |
| `tools/test_scrum28_cpp.sh` | Lệnh build và chạy C++ host tests. |
| `docs/w5/iot/SCRUM-28_IMPLEMENTATION_GUIDE.md` | Thiết kế, wiring, pinout, thuật toán, build và test plan. |
| `docs/w5/iot/SCRUM-28_HARDWARE_TEST_REPORT_TEMPLATE.md` | Biểu mẫu ghi kết quả đo phần cứng khi có board. |
| `docs/w5/iot/SCRUM-28_FILE_MANIFEST.md` | Danh sách và giải thích file mới/sửa. |
| `docs/w5/iot/SCRUM-28_TEST_REPORT.md` | Kết quả kiểm thử thực tế đã chạy trên host. |

## D. File sửa đổi

| File | Nội dung thay đổi |
|---|---|
| `src/firmware_esp32/include/config.h` | Timeout MQTT thành 300s, ngưỡng shutdown 90°C, cấu hình backend/PWM/NTC/relay. |
| `src/firmware_esp32/src/main.cpp` | Nối command flow qua Thermal Engine, Offline Fallback và Safety Supervisor; PWM output manager; software fade; boot OFF; không dùng nhiệt độ giả; kiểm tra expiry. |
| `src/firmware_esp32/include/lighting_control/output/pwm_fade_controller.h` | Thêm getter target, hold và forceOff cho tích hợp safety. |
| `src/firmware_esp32/include/lighting_control/output/esp32_pwm_010v_output.h` | Giữ độ phân giải PWM trong cấu hình adapter. |
| `src/firmware_esp32/src/lighting_control/output/esp32_pwm_010v_output.cpp` | Dùng đúng độ phân giải cấu hình LEDC. |
| `src/firmware_esp32/src/lighting_control/thermal_engine.cpp` | Bổ sung include math rõ ràng để host compile. |
| `src/firmware_esp32/src/lighting_control/offline_fallback_manager.cpp` | Bổ sung include math rõ ràng để host compile. |
| `src/lighting_control/output/__init__.py` | Export `DaliDeviceRange` và API output. |

## E. Không thay đổi

- `src/firmware_esp32_idf/` không bị thay đổi trong Scrum 28 này.
- Các phần frontend/backend/cloud không bị thay đổi.
- Không ghi nhận bất kỳ phép đo vật lý nào khi chưa có mạch.
