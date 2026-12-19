# SCRUM-38 — File Manifest

## File mới

| File | Mục đích |
|---|---|
| `tests/test_scrum38_integration.py` | 7 host integration tests cho luồng Safety → PWM/DALI simulator, Fade, Thermal Derating/Shutdown/Recovery và Offline Fallback. |
| `tools/run_scrum38_host_validation.sh` | Chạy Scrum 38 integration tests, regression tests của Lighting Control/Safety và C++ host tests. |
| `docs/w6/iot/SCRUM-38_IMPLEMENTATION_AND_HIL_GUIDE.md` | Kiến trúc, giới hạn phần cứng, checklist đấu nối, test procedure và trạng thái nghiệm thu. |
| `docs/w6/iot/SCRUM-38_HARDWARE_TEST_REPORT_TEMPLATE.md` | Biểu mẫu ghi số liệu thật khi có phần cứng. |
| `docs/w6/iot/SCRUM-38_FILE_MANIFEST.md` | Danh sách file và giải thích. |

## Production code

Không thay đổi production firmware hoặc logic điều khiển trong lần bổ sung Scrum 38 này. Lý do: các phần code cần thiết đã có trong Scrum 28; thay đổi driver phần cứng cụ thể khi chưa có model/datasheet có thể tạo giả định sai. Scrum 38 bổ sung integration verification và HIL handoff.

## Phạm vi chưa được chứng minh

- Không có PlatformIO target build được xác nhận trong lần chạy này.
- Không có ESP32/driver/converter/NTC thật để đo.
- DALI module-specific driver chưa thể hoàn thiện khi chưa có model và datasheet.
- Không có capture Web Console → MQTT broker → ESP32 thật trong host tests.
- Không có photometric/flicker/voltage/temperature physical measurements.
