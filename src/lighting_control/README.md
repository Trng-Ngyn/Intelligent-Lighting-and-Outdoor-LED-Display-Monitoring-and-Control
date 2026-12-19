# Lighting Control Modules

Các module điều khiển được chia thành lớp logic độc lập và backend đầu ra:

- `dali/`: DALI Dimming Controller, quản lý thiết bị/địa chỉ/lệnh.
- `fade/`: DALI Native Fade preset.
- `thermal/`: Thermal Derating và Shutdown.
- `offline/`: lịch chiếu sáng cục bộ khi MQTT mất kết nối.
- `safety/`: Safety Supervisor, Fault Manager và Decision Engine.
- `output/`: Arc Power Mapper logarithmic, PWM-to-0–10V mapper, backend selection và software Fade.
- `sensors/`: tiện ích chuyển đổi ADC NTC sang nhiệt độ.

## Output backends

`LightingOutputManager` chỉ chọn một backend trong mỗi cấu hình:

- `OutputMode.PWM_0_10V`: ESP32 PWM đi qua converter bên ngoài để tạo 0–10V.
- `OutputMode.DALI`: DALI Controller đi qua DALI bus adapter.

Không sử dụng PWM logic 3.3V trực tiếp như tín hiệu analog 0–10V. DALI GPIO cũng không được nối trực tiếp vào bus.

## Safety integration

Output Manager có API `apply_safety_decision()` và không thực thi khi `execution_authorized=False`. Firmware C++ tích hợp Safety Supervisor trước khi gọi `LightingOutputManager::setFinalBrightness()`.

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -p "test_lighting_control.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_safety_supervisor.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_scrum28_output.py" -v
./tools/test_scrum28_cpp.sh
```

Xem `docs/w5/iot/SCRUM-28_IMPLEMENTATION_GUIDE.md` để biết pinout, sơ đồ đấu nối, cấu hình NTC, test plan và các giới hạn phần cứng.
