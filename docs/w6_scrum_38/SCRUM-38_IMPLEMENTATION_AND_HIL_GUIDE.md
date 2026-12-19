# SCRUM-38 — Hoàn tất điều khiển cụm đèn LED thực tế (DALI / PWM)

**Vai trò:** IoT & Edge Developer 2  
**Phạm vi:** Tích hợp output, Fade, Thermal Derating, Offline Fallback và chuẩn bị nghiệm thu HIL.  
**Trạng thái tại bản bàn giao này:** Software/host validation đã chạy; Hardware-in-the-Loop (HIL) **PENDING / NOT RUN** vì chưa có bo ESP32, module giao tiếp, driver và cụm đèn để đo.

> Tài liệu này không thay thế biên bản đo phần cứng. Không điền số liệu giả hoặc đánh dấu PASS cho phép đo chưa thực hiện.

## 1. Mục tiêu và tiêu chí nghiệm thu

| Mã | Tiêu chí | Bằng chứng cần có | Trạng thái hiện tại |
|---|---|---|---|
| S38-01 | Cụm đèn nhận lệnh dimming từ Web Console qua MQTT | Capture command/result, video/ảnh đèn, timestamp end-to-end | PENDING HIL |
| S38-02 | Fade Time/Rate chuyển tiếp mượt trong khoảng 2–5 giây | Log thời gian, video và quan sát flicker | Host logic PASS; đèn thật PENDING |
| S38-03 | Trên 75°C giảm công suất theo chính sách 0.8 | Nhiệt độ tham chiếu, target trước/sau, output đo | Host logic PASS; NTC HIL PENDING |
| S38-04 | Trên 90°C yêu cầu shutdown | Log Safety Supervisor, relay/output và phép đo | Host logic PASS; shutdown vật lý PENDING |
| S38-05 | Mất MQTT trên 300 giây kích hoạt lịch local | Log disconnect timer, clock, local schedule và output | Host logic PASS; đèn thật PENDING |
| S38-06 | Có báo cáo đo kiểm được lưu trong GitHub | Báo cáo điền số liệu thật, ảnh/video/capture đã loại secret | Template đã tạo; report thực tế PENDING |

## 2. Kiến trúc điều khiển được kiểm chứng trên host

```text
Web Console / MQTT command
          |
          v
Command validation (range / expiry / replay policy)
          |
          v
Safety Supervisor <---- Thermal Derating Engine
          ^              Offline Fallback Manager
          |
          v
Lighting Output Manager
          |
          +---- PWM backend ---- ESP32 LEDC ---- PWM-to-0-10V converter ---- LED Driver
          |
          +---- DALI backend --- DALI adapter/interface ------------------- DALI DT6 Driver
```

- Chỉ `Safety Supervisor` quyết định `final_brightness_pct` và quyền thực thi.
- `LightingOutputManager` chỉ nhận `SafetyDecision`, không trực tiếp actuate từ giá trị MQTT thô.
- Chọn một backend cho mỗi driver/fixture. Không phát PWM và DALI đồng thời tới cùng một input dimming.
- `command_sent` hoặc DALI bus acknowledgement không chứng minh đèn đã phát đúng quang thông. Cần feedback đo độc lập nếu muốn kết luận physical output verified.
- PWM-to-0–10V là một đường điều khiển riêng; GPIO ESP32 chỉ phát logic PWM, không phát trực tiếp 0–10V.

## 3. Cấu hình phần cứng đang có trong repository

Các giá trị dưới đây là cấu hình phần mềm hiện tại, không thay thế việc đối chiếu datasheet và sơ đồ Lab:

| Thành phần | Cấu hình hiện tại | Ghi chú |
|---|---|---|
| ESP32 PWM output | GPIO18, LEDC 5 kHz, 12-bit | Logic 3.3V; phải qua converter phù hợp |
| Relay | GPIO23, active HIGH theo config | Xác nhận polarity, contact rating và tải trước khi cấp điện |
| NTC ADC | GPIO35, ADC1 | `NTC_SENSOR_CONFIGURED=0` mặc định; chưa bật nếu chưa xác nhận R25/Beta/topology |
| LDR ADC | GPIO34 | Giá trị ADC chỉ là ước lượng; không thay thế lux meter/BH1750 đã hiệu chuẩn |
| DALI | `IDaliMasterModule` adapter contract | Chưa có model/datasheet để hoàn thiện driver module-specific |
| PCA9685 | Chưa cấu hình trong firmware Scrum 28 | Chỉ dùng nếu BOM/board thực tế chọn PCA9685; cần xác định giao tiếp I2C, địa chỉ và output stage riêng |

### 3.1 PWM-to-0–10V

```text
ESP32 GPIO18 (3.3V PWM)
        |
        v
PWM-to-0–10V converter (đúng mức logic, isolation/common reference theo datasheet)
        |
        +---- DIM+ / DIM- ---- LED Driver 0–10V
```

- Không nối GPIO18 trực tiếp vào DIM+/DIM-.
- Xác nhận converter nhận PWM 3.3V hay cần logic 5V; không tự giả định tương thích.
- Xác nhận output 0–10V, polarity, sink/source mode, common ground/isolation và giới hạn dòng theo datasheet driver.
- Giá trị `expected_analog_voltage_v` là kỳ vọng lý tưởng từ mapper, không phải số đo.

### 3.2 DALI

```text
ESP32 UART/GPIO (logic side)
        |
        v
DALI Master / opto-isolated interface + DALI bus supply
        |
        +---- DA / DA ---- DALI LED Driver (DT6)
```

- Không nối GPIO ESP32 trực tiếp vào DA/DA.
- Xác nhận module có DALI master/transceiver, cách ly, nguồn bus và mức logic phù hợp.
- Driver DALI cụ thể phải được xác nhận DT6, địa chỉ, physical minimum/maximum và Fade Time/Rate.
- Chưa có model module DALI Master trong repo nên driver UART/SPI/bit timing cụ thể vẫn là integration item chưa thể nghiệm thu.

### 3.3 NTC

Firmware NTC hiện dùng Beta equation. Trước khi bật `NTC_SENSOR_CONFIGURED=1`, phải nhập đúng:

- `NTC_R25_OHMS` theo datasheet;
- `NTC_BETA_KELVIN` theo đúng khoảng nhiệt làm việc;
- `NTC_FIXED_RESISTOR_OHMS`;
- `NTC_TO_GROUND` theo đúng topology;
- ADC attenuation/reference và hiệu chuẩn ESP32.

Đặt NTC đúng vị trí cần đo và so sánh với nhiệt kế tham chiếu. Không làm nóng driver/LED công suất lớn vượt 90°C chỉ để thử; ưu tiên bộ giả lập điện trở NTC hoặc thiết bị mô phỏng cảm biến được kiểm soát.

## 4. Chính sách điều khiển và ngưỡng

| Điều kiện | Hành động logic |
|---|---|
| Nhiệt độ ≤75°C | Không thermal derating |
| 75°C < nhiệt độ ≤90°C | `final_brightness = requested_brightness × 0.8` |
| Nhiệt độ >90°C | Shutdown, target 0%; firmware mở relay theo safety path |
| Sau thermal shutdown | Chỉ hồi phục sau khi nhiệt độ <75°C liên tục 300 giây; vượt lại ngưỡng thì reset timer |
| MQTT mất kết nối ≤300 giây | Chưa kích hoạt local fallback chỉ vì timeout |
| MQTT mất kết nối >300 giây | Dùng local schedule nếu clock hợp lệ |
| Clock không hợp lệ khi offline | Không đoán lịch; HOLD mức hợp lệ gần nhất theo Safety Supervisor |

Local schedule theo thiết kế hiện tại:

| Khung giờ | Mức sáng mục tiêu |
|---|---:|
| 18:00–22:00 | 100% |
| 22:00–00:00 | 70% |
| 00:00–05:00 | 40% |
| 05:00–05:30 | LDR/lux hysteresis |
| 05:30–18:00 | OFF |

Trong 05:00–05:30: lux ≤50 ổn định 120 giây → 40%; lux ≥80 ổn định 120 giây → OFF; 50–80 → giữ trạng thái trước. Sensor fault không được hiểu là 0 lux.

## 5. Host-side integration validation

Chạy từ thư mục gốc repository:

```bash
bash tools/run_scrum38_host_validation.sh
```

Bộ test Scrum 38 mới `tests/test_scrum38_integration.py` kiểm tra:

1. Lệnh brightness đã qua validation → Safety Supervisor → PWM output simulator → Fade 4 giây.
2. Nhiệt độ 80°C: 80% × 0.8 = 64% trước khi xuất output.
3. Nhiệt độ 91°C: Safety Supervisor yêu cầu SHUTDOWN/0%.
4. Sau shutdown: không phục hồi trước đủ 300 giây dưới 75°C.
5. MQTT offline 301 giây: áp dụng lịch local 40% trong khung 02:00.
6. Offline nhưng clock invalid: không tự đoán lịch, HOLD trạng thái hợp lệ cuối.
7. DALI simulator map 50% thành Arc Power 229 nhưng không tuyên bố đã xác minh đèn thật.

Các test này bắt đầu ở boundary sau khi lệnh đã được xác thực; không giả lập hay khẳng định Web Console, broker MQTT và đèn thật đã chạy end-to-end.

## 6. Quy trình Hardware-in-the-Loop (chỉ chạy khi có thiết bị)

### 6.1 Pre-flight an toàn

- [ ] Xác nhận model ESP32, LED Driver, converter/DALI Master, NTC, relay và nguồn.
- [ ] Đọc datasheet và xác nhận chân, polarity, điện áp, isolation, current rating.
- [ ] Tải cấu hình đúng board; không bật NTC nếu chưa hiệu chuẩn.
- [ ] Thử output OFF khi boot; kiểm tra relay ở trạng thái an toàn trước khi nối tải.
- [ ] Dùng nguồn có giới hạn dòng và tải thử phù hợp; không đấu/nối dây khi đang cấp điện.
- [ ] Kiểm tra PE/earth, cách ly và quy trình an toàn điện của Lab.
- [ ] Không dùng GPIO ESP32 làm nguồn bus DALI hoặc nguồn DIM 0–10V.
- [ ] Chỉ thử một backend đúng với driver đã chọn.

### 6.2 Lệnh từ Web Console

1. Khởi động ESP32 và broker; xác nhận thiết bị online.
2. Từ Web Console gửi các mức 0%, 25%, 50%, 75%, 100% (theo giới hạn được duyệt).
3. Ghi `command_id`, timestamp gửi/nhận, MQTT topic, firmware result và mức sáng quan sát/đo.
4. Đo thời gian từ lúc gửi lệnh đến lúc đầu ra vật lý ổn định; tiêu chí chung của task là phản hồi đúng và mượt. Nếu áp dụng SLA Gate G2 `<1.5s`, ghi riêng latency của lệnh; không gộp latency với thời gian Fade 2–5s.
5. Kiểm tra lệnh hết hạn, ngoài dải và replay bị từ chối.

### 6.3 Fade

- Thử tăng và giảm sáng với target step đại diện, mặc định 4 giây.
- Ghi thời gian bắt đầu/kết thúc bằng timestamp/oscilloscope/photodiode hoặc lux meter có logging.
- Quan sát flicker bằng phương pháp đo phù hợp; video điện thoại chỉ là bằng chứng phụ, không thay thế flicker meter.
- Chấp nhận khi ramp đạt 2–5 giây, không có bước nhảy bất thường hoặc nhấp nháy nhìn thấy/đo được theo tiêu chuẩn Lab.

### 6.4 Thermal Derating / Shutdown

- Ưu tiên NTC simulator/resistance decade box để tạo các điểm nhiệt tương ứng.
- Test 74°C, 76°C, 89°C, 91°C; ghi nhiệt độ tham chiếu, nhiệt độ firmware, target trước/sau, trạng thái relay và output.
- 76°C: target 80% phải thành 64% theo chính sách 0.8.
- 91°C: output target 0%, relay safety state phải đúng.
- Recovery: giữ mô phỏng dưới 75°C liên tục 300 giây; thử tăng lại ≥75°C để xác nhận timer reset.
- Không vô hiệu hóa bảo vệ nhiệt độc lập của driver/nguồn.

### 6.5 Offline Fallback

- Đồng bộ clock trước khi test.
- Đang ở khung lịch đã biết, ngắt broker/network.
- Ghi mốc disconnect, mốc 300 giây và thời điểm fallback được kích hoạt (>300 giây theo policy hiện tại).
- Kiểm tra mức lịch thực tế tại khung giờ hiện tại; kiểm tra reconnect và không replay lệnh stale.
- Lặp lại với clock invalid để xác nhận HOLD, không chọn lịch dựa trên thời gian không tin cậy.

## 7. Bằng chứng cần lưu

Lưu vào `docs/w6/iot/evidence/` (không commit secrets):

- Serial log đã loại Wi-Fi password, MQTT credential, token, certificate/private key;
- MQTT command/result capture đã loại credential;
- ảnh sơ đồ đấu nối và ảnh setup;
- video/đồ thị Fade;
- log nhiệt độ tham chiếu/NTC/relay/output;
- log MQTT disconnect/reconnect và schedule output;
- model/part number và phiên bản firmware.

Không commit `.pem`, private key, HMAC secret, Wi-Fi password hoặc file provisioning.

## 8. Kết luận hiện tại

- Host integration scenarios: PASS (7 test mới).
- Existing Lighting Control/Safety/Output regression: PASS (59 test).
- C++ host validation: PASS theo `tools/test_scrum28_cpp.sh`.
- PlatformIO target build và HIL: chưa xác nhận trong môi trường này; cần chạy trên máy dev và phần cứng thật.
- Không có số đo quang học, điện áp DIM, nhiệt độ NTC hoặc relay/driver thật được ghi nhận ở bản này.

Vì vậy, phần mềm và hồ sơ chuẩn bị Scrum 38 đã được bổ sung; tiêu chí nghiệm thu phần cứng vẫn PENDING.
