# SCRUM-28 — Hướng dẫn tích hợp ESP32 với Driver LED DALI / PWM-to-0–10V

**Phụ trách:** IoT & Edge Developer 2  
**Phạm vi:** W5-IoT — chuẩn bị tích hợp phần cứng, hoàn thiện firmware và kiểm thử phần mềm trước khi có mạch.  
**Trạng thái:** SOFTWARE/HOST PREPARATION IMPLEMENTED; HARDWARE VALIDATION PENDING.

> Tài liệu này không xác nhận đã đấu nối hoặc đo kiểm trên đèn thật. Các sơ đồ là sơ đồ khối kết nối tín hiệu, không thay thế datasheet, sơ đồ nguyên lý của nhà sản xuất hoặc quy trình an toàn điện của phòng Lab.

## 1. Mục tiêu và phạm vi

Hoàn thiện luồng điều khiển độ sáng từ MQTT đến ESP32, qua Safety Supervisor và một backend đầu ra được chọn:

- **DALI DT6:** ESP32 → module DALI Master cách ly → bus DALI → LED Driver DT6.
- **PWM-to-0–10V:** ESP32 PWM 3.3V → bộ chuyển đổi PWM-to-0–10V → ngõ DIM của LED Driver.

Hai backend được thiết kế chung qua `LightingOutputManager`, nhưng mỗi thiết bị/driver chỉ dùng một đường điều khiển tại một thời điểm. Không phát PWM và DALI đồng thời đến cùng một driver trừ khi datasheet của driver nêu rõ cách sử dụng.

Phạm vi phần mềm bao gồm:

1. Nhận lệnh MQTT và kiểm tra expiry/range.
2. Đưa yêu cầu qua Safety Supervisor.
3. Áp dụng Thermal Derating, Thermal Shutdown và Offline Fallback.
4. Chuyển mức sáng thành DALI Arc Power hoặc PWM duty.
5. Fade không blocking cho PWM; Native Fade cho DALI khi module bus thực tế hỗ trợ.
6. Báo trạng thái `SENT_UNVERIFIED`; không coi lệnh gửi thành công là đo được độ sáng thực tế.

## 2. Kiến trúc tích hợp

```text
Web Console / MQTT
        |
        v
ESP32 Command Handler
        |
        v
Input validation (range / expiry)
        |
        v
Thermal Engine + Offline Fallback Manager
        |
        v
Safety Supervisor  ----> final_brightness_pct / SHUTDOWN / HOLD
        |
        v
LightingOutputManager (chỉ chọn một backend)
        |                                  |
        | PWM_0_10V                        | DALI
        v                                  v
ESP32 LEDC PWM                     DALI Controller
        |                                  |
        v                                  v
PWM-to-0–10V Converter             DALI Bus Adapter
        |                                  |
        v                                  v
LED Driver DIM input               Isolated DALI Master
                                           |
                                           v
                                      DALI Bus / DT6 Driver
```

### 2.1. Trách nhiệm từng lớp

| Thành phần | Trách nhiệm |
|---|---|
| `SafetySupervisor` | Nguồn duy nhất quyết định `final_brightness_pct`; chặn lệnh không an toàn. |
| `ThermalDeratingEngine` | >75°C giảm còn 80% mức yêu cầu; >90°C Shutdown; hồi phục sau 300 giây liên tục dưới 75°C. |
| `OfflineFallbackManager` | Sau hơn 300 giây mất MQTT, dùng lịch cục bộ nếu RTC hợp lệ. |
| `LightingOutputManager` | Chọn duy nhất PWM-to-0–10V hoặc DALI. |
| `DaliLogarithmicArcPowerMapper` | Chuyển brightness % thành Arc Power 0–254 theo đường cong log danh định. |
| `DaliBusAdapter` | Chuyển lệnh controller sang module DALI Master cụ thể. Module cụ thể phải xử lý Manchester/timing/điện áp/cách ly. |
| `Esp32Pwm010VOutput` | Xuất PWM bằng ESP32 LEDC để đưa vào bộ chuyển đổi PWM-to-0–10V. |
| `PwmFadeController` | Tạo ramp PWM không blocking, mặc định 4 giây. |

## 3. Phần cứng và sơ đồ đấu nối

### 3.1. BOM theo hồ sơ Lab hiện có

| Thiết bị | Thông tin trong hồ sơ Lab | Ghi chú trước khi đấu nối |
|---|---|---|
| ESP32-WROOM-32 DevKit | 2 bộ | Kiểm tra đúng phiên bản board và logic GPIO 3.3V. |
| DALI Master / Opto-Isolated | Cách ly quang 2.5kV, nguồn bus DALI 16V theo BOM | Phải lấy đúng model/datasheet; xác định chân logic, nguồn cấp và cách ly. |
| PWM-to-0–10V Analog Dimmer | BOM mô tả PWM 5V sang 0–10V | ESP32 GPIO là 3.3V; cần xác nhận ngưỡng HIGH đầu vào hoặc dùng level shifter phù hợp. |
| LED Driver DALI / 0–10V | 30–50W, theo BOM | Xác nhận model hỗ trợ đúng giao thức và đúng loại dimming input. |
| NTC / DS18B20 | Theo BOM | Firmware hiện chuẩn bị NTC analog; phải cấu hình đúng R25, Beta và mạch phân áp trước khi bật. |
| BH1750 | I2C | Khuyến nghị dùng BH1750 để có lux đo thực; LDR ADC hiện chỉ là ước lượng cần hiệu chuẩn. |

### 3.2. Đường PWM-to-0–10V

```text
ESP32-WROOM-32                         PWM-to-0–10V module             LED Driver
+----------------+                    +--------------------+          +-------------+
| GPIO18 (PWM) --+-------------------> | PWM / CTRL INPUT   |          |             |
| GND -----------+-------------------> | Signal GND         |          |             |
|                |                    |                    |          | DIM+ <------+--- 0–10V OUT+
|                |                    |                    |          | DIM- <------+--- 0–10V OUT-
+----------------+                    +--------------------+          +-------------+
```

Cấu hình firmware hiện tại:

- GPIO PWM: `GPIO18`.
- LEDC frequency: `5000 Hz` (phải xác nhận nằm trong dải đầu vào của converter).
- Độ phân giải: `12-bit`, duty 0–4095.
- 0% → duty 0; 50% → duty 2048; 100% → duty 4095.
- Điện áp analog dự kiến sau converter: `Vout = brightness_pct / 10` (ví dụ 50% → 5V, 100% → 10V). Đây là giá trị lý tưởng, phải đo thực tế để xác nhận.

**Cảnh báo:** GPIO ESP32 chỉ tạo tín hiệu logic 3.3V PWM, không tạo điện áp analog 0–10V. Không nối GPIO18 trực tiếp vào DIM+/DIM− nếu driver yêu cầu tín hiệu 0–10V. Phải sử dụng converter phù hợp, kiểm tra common ground/isolation và ngưỡng logic input trong datasheet. Nếu module yêu cầu PWM 5V, cần mạch chuyển mức logic được thiết kế đúng.

### 3.3. Đường DALI

```text
ESP32 GPIO / UART
       |
       v
DALI Master logic interface
       |
       v
Opto-isolation + DALI line driver / bus interface
       |
       +====================== DALI DA / DA ======================+
                                                               LED Driver
                                                               DT6 Control Gear
```

- DALI bus cần bus power supply phù hợp; hướng dẫn DALI Alliance mô tả điện áp bus điển hình khoảng 16V và nguồn bus có thể cấp tối đa 250mA tùy hệ thống.
- Hai dây bus DALI thường không phân cực, nhưng vẫn phải tuân theo tài liệu của module và driver.
- Không nối trực tiếp GPIO ESP32 vào DA/DA.
- Không tự tạo nguồn bus từ GPIO hoặc 3.3V ESP32.
- Không coi bus DALI là SELV chỉ vì điện áp danh định thấp; phải tuân thủ quy định lắp đặt và an toàn điện của nhà sản xuất/phòng Lab.
- Module DALI Master trong BOM chưa có mã model ở project ZIP. Vì vậy `IDaliMasterModule` là hợp đồng phần mềm; driver cụ thể cho chân/UART/SPI của module cần được viết sau khi có datasheet.

### 3.4. Cảm biến NTC

Firmware hỗ trợ công thức Beta cho mạch phân áp. Cấu hình mặc định trong mã là ví dụ 10kΩ @25°C, Beta 3950, điện trở cố định 10kΩ, topology:

```text
3V3 ---- R_FIXED ----+---- ADC GPIO35
                     |
                    NTC
                     |
                    GND
```

- `NTC_SENSOR_CONFIGURED` mặc định là `0` để không dùng thông số giả định làm dữ liệu nhiệt độ thật.
- Chỉ đặt thành `1` sau khi xác nhận datasheet NTC, điện trở cố định, topology, điện áp tham chiếu và hiệu chuẩn ADC.
- GPIO35 thuộc ADC1 và là input-only trên ESP32-WROOM-32.
- ADC sát 0 hoặc full-scale được coi là lỗi/đứt/chập cảm biến, không quy đổi thành nhiệt độ hợp lệ.

### 3.5. Các chân trong firmware

| Chức năng | GPIO | Cấu hình |
|---|---:|---|
| PWM sang converter 0–10V | 18 | LEDC, 5kHz, 12-bit |
| Relay cắt nguồn điều khiển | 23 | Active HIGH theo cấu hình mặc định hiện tại; xác nhận module relay thật trước khi cấp nguồn tải |
| LDR ADC | 34 | ADC1 input-only; lux tuyến tính chỉ là ước lượng |
| NTC ADC | 35 | ADC1 input-only; NTC mặc định chưa enable |
| Status LED | 2 | Trạng thái kết nối |
| BH1750 (nếu lắp) | SDA 21 / SCL 22 | I2C; cần bổ sung driver BH1750 vào luồng đo nếu chọn dùng |

## 4. Ánh xạ và điều khiển DALI

### 4.1. Arc Power Level

DALI control gear sử dụng:

- `0`: OFF.
- `1..254`: các mức điều khiển dimming.
- `255`: MASK/no change, không phải mức sáng hợp lệ để gửi như giá trị output thông thường.

Đường cong log danh định có thể biểu diễn:

`X(n) = 10 ** ((n - 1) / (253 / 3) - 1)`

Trong đó `n` là Arc Power Level từ 1 đến 254 và `X(n)` là mức output danh định (%). Bộ ánh xạ nghịch đảo:

`n = 1 + (253 / 3) * (log10(X) + 1)`

Quy tắc triển khai:

1. Brightness 0% → Arc Power 0.
2. Brightness dương → giới hạn tối thiểu 0.1% trước khi tính log.
3. Làm tròn nearest integer.
4. Clamp theo `min_level` và `max_level` của driver đã cấu hình.
5. Không phát 255.
6. Physical minimum của từng driver có thể cao hơn 1; phải lấy từ datasheet/commissioning, không tự giả định driver nào cũng dim được đến 0.1%.

Các điểm kiểm tra danh định trong host test:

| Brightness đầu vào | Arc Power mong đợi |
|---:|---:|
| 0% | 0 (OFF) |
| 0.1% | 1 |
| 1% | 85 |
| 3% | 126 |
| 10% | 170 |
| 20% | 195 |
| 50% | 229 |
| 100% | 254 |

Các giá trị trên kiểm tra phép ánh xạ theo đường cong log danh định; không khẳng định đèn thật tạo ra đúng tỷ lệ lumen tuyệt đối vì driver/LED có physical minimum và đặc tính riêng.

### 4.2. Fade

- PWM-to-0–10V: `PwmFadeController` tạo ramp tuyến tính theo thời gian, mặc định 4 giây, không dùng `delay()` để chặn MQTT loop.
- DALI: cấu hình Native Fade trên driver rồi gửi target level. Preset đã có: setting 5 ≈2.8s, setting 6 ≈4.0s, setting 7 ≈5.7s. Với yêu cầu 2–5 giây, chọn setting 5 hoặc 6; mặc định 4 giây.
- Độ mượt quang học, nhấp nháy và thời gian thực tế chỉ được xác nhận bằng đèn/driver thật.

## 5. Thermal Derating và bảo vệ

| Điều kiện | Hành động firmware |
|---|---|
| T ≤ 75°C | Không áp dụng thermal derating |
| 75°C < T ≤ 90°C | `final = requested × 0.8` |
| T > 90°C | Thermal Shutdown, output OFF và relay OFF |
| Sau Shutdown | Chỉ hồi phục khi T < 75°C liên tục 300 giây; nếu T ≥75°C thì reset timer |
| NTC invalid/chưa cấu hình | Không giả định nhiệt độ an toàn; Safety Supervisor áp dụng giới hạn sensor-fault 30% (lịch/command OFF vẫn được phép tắt) |

Relay chỉ là lớp ngắt phụ trợ. Bảo vệ quá nhiệt độc lập của LED driver/nguồn và bảo vệ phần cứng đúng định mức vẫn cần thiết; firmware không thay thế bảo vệ điện của nhà sản xuất.

## 6. Offline Fallback

- Timeout: `300 giây` kể từ khi MQTT disconnect được xác định, không phải 300 giây kể từ bản tin command gần nhất.
- Cần RTC/NTP hợp lệ mới tính lịch; nếu clock invalid, Safety Supervisor giữ mức đã biết thay vì đoán lịch.
- Lịch cục bộ hiện có:

| Khoảng thời gian | Mức mục tiêu |
|---|---:|
| 18:00–22:00 | 100% |
| 22:00–00:00 | 70% |
| 00:00–05:00 | 40% |
| 05:00–05:30 | Dựa trên lux + hysteresis |
| 05:30–18:00 | OFF |

Trong 05:00–05:30: lux ≤50 liên tục 120 giây → giữ 40%; lux ≥80 liên tục 120 giây → OFF; vùng 50–80 giữ trạng thái trước. Lỗi cảm biến không được coi là 0 lux.

## 7. Cách build và chạy kiểm thử khi chưa có mạch

### 7.1. Python unit tests

Từ thư mục gốc repository:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p "test_scrum28_output.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_lighting_control.py" -v
PYTHONPATH=src python -m unittest discover -s tests -p "test_safety_supervisor.py" -v
```

### 7.2. C++ host tests

Cần `g++`:

```bash
./tools/test_scrum28_cpp.sh
```

Script dùng Arduino host stub để kiểm tra mapper, backend selection, DALI bus adapter contract, PWM duty, NTC conversion và PWM Fade. Đây không phải PlatformIO build và không thay thế kiểm thử trên ESP32.

### 7.3. PlatformIO build

Khi đã cài PlatformIO và dependency:

```bash
cd src/firmware_esp32
pio run -e esp32dev
```

Firmware hiện dùng Arduino-ESP32 2.x API theo `espressif32@6.10.0` (`ledcSetup`, `ledcAttachPin`, `ledcWrite`). Không đổi API LEDC sang 3.x trừ khi nâng platform và cập nhật toàn bộ firmware.

## 8. Kịch bản kiểm thử

### 8.1. Software/host tests (có thể chạy ngay)

| ID | Kịch bản | Đầu vào | Kết quả mong đợi |
|---|---|---|---|
| SW-01 | DALI OFF | 0% | Arc Power 0 |
| SW-02 | DALI min | 0.1% | Arc Power 1 hoặc physical min đã cấu hình |
| SW-03 | DALI midpoint | 50% | Arc Power 229 theo công thức danh định |
| SW-04 | DALI max | 100% | Arc Power 254 |
| SW-05 | DALI invalid | -1%, 101%, NaN | Reject |
| SW-06 | PWM min/mid/max | 0/50/100% | duty 0/2048/4095 (12-bit) |
| SW-07 | Backend isolation | chọn PWM | Không phát frame DALI; ngược lại khi chọn DALI không ghi PWM |
| SW-08 | Fade up/down | 0→100 và 80→20, 4s | Ramp monotonic, kết thúc đúng target |
| SW-09 | NTC nominal | Rntc=Rfixed tại 25°C | Khoảng 25°C |
| SW-10 | NTC fault | ADC 0/full scale | Sensor invalid |
| SW-11 | Thermal | 74/76/91°C | normal/derate/shutdown |
| SW-12 | Offline | mất MQTT 301s | local schedule nếu RTC hợp lệ |

### 8.2. Hardware tests (PENDING — chưa có mạch)

| ID | Kịch bản | Cách thực hiện khi có thiết bị | Bằng chứng cần lưu |
|---|---|---|---|
| HW-01 | PWM converter range | Đo DIM output tại 0/25/50/75/100% bằng DMM | Ảnh đồng hồ + bảng đo |
| HW-02 | Driver response | Gửi MQTT dimming 0→100→0 | Video/ảnh đèn + command IDs |
| HW-03 | Fade | Đo thời gian chuyển 2–5s, quan sát nhấp nháy | Video + thời gian đo |
| HW-04 | DALI bus | Kiểm tra bus, địa chỉ và lệnh Arc Power bằng DALI analyzer/module log | Log module và model driver |
| HW-05 | NTC calibration | So sánh NTC với nhiệt kế tham chiếu ở các điểm an toàn | Bảng raw ADC/R/T |
| HW-06 | Thermal derating | Dùng simulator NTC/thermistor calibrator; không cố tình quá nhiệt thiết bị công suất | Log ngưỡng 75/90 và relay state |
| HW-07 | Offline fallback | Ngắt MQTT trên 300s, kiểm tra lịch cục bộ | Log disconnect/start/end + đèn |
| HW-08 | Relay safety | Kiểm tra relay OFF khi shutdown, không đấu tải điện lưới khi chưa được phép | Log + ảnh đấu nối an toàn |

## 9. Điều kiện an toàn trước khi cấp nguồn

1. Xác nhận model LED Driver, điện áp/công suất/dòng LED và loại dimming input.
2. Xác nhận converter PWM-to-0–10V nhận được logic 3.3V hoặc bổ sung level shifter đúng thiết kế.
3. Xác nhận relay module active HIGH/LOW; không mặc định theo code nếu module thực tế khác.
4. Xác nhận NTC R25/Beta và sơ đồ phân áp; chỉ bật `NTC_SENSOR_CONFIGURED=1` khi đã kiểm chứng.
5. DALI phải dùng DALI Master/transceiver và bus power supply được thiết kế cho DALI; không nối trực tiếp GPIO.
6. Tách biệt phần logic điện áp thấp và phần nguồn LED/mains; chỉ người có chuyên môn thực hiện phần đấu nối nguồn công suất.
7. Khởi động firmware mặc định output OFF; kiểm tra không có lệnh tự bật đèn trước khi operator command hoặc schedule hợp lệ.

## 10. Giới hạn còn chờ phần cứng

- Chưa xác định mã model DALI Master trong BOM; lớp `IDaliMasterModule` là adapter contract, chưa có driver vendor-specific.
- Chưa có model PWM-to-0–10V cụ thể; phải xác nhận input threshold, tần số PWM và cách ly.
- `NTC_SENSOR_CONFIGURED=0` mặc định; cần nhập thông số NTC thật trước khi dùng phép đo nhiệt.
- LDR ADC chỉ là lux ước lượng; cần hiệu chuẩn hoặc tích hợp BH1750.
- PWM output command không phải physical feedback. Cần đo DIM voltage/driver feedback hoặc lux meter để đánh dấu VERIFIED.
- Chưa chạy PlatformIO build trên board/ESP32; host test chỉ kiểm tra logic độc lập.

## 11. Tài liệu tham khảo

- DALI Alliance — Device Types: https://www.dali-alliance.org/tech-notes/device-types.html
- DALI Alliance — IEC 62386 status: https://www.dali-alliance.org/standards/IEC62386.html
- DALI Alliance — Quick Start Guide 2023: https://www.dali-alliance.org/data/downloadables/3/4/8/dali-quick-start-guide_public-v1_1_april-2023.pdf
- Arduino-ESP32 LEDC API (legacy 2.x API reference): https://docs.espressif.com/projects/arduino-esp32/en/latest/api/ledc.html
- IEC 62386-102 defines general control-gear requirements and dimming/fading behavior; Part 207 covers LED control gear (DT6). Consult the licensed standard and driver datasheet for formal conformity work.
