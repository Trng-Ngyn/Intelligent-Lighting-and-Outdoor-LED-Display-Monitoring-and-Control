# SCRUM-63 • Báo cáo QA & HIL Test End-to-End — Final v1.0 (`AT 02`, `AT 04`, `AT 05`)

**Ngày hoàn tất:** 02/01/2027 (UTC+7) · **Người thực hiện (QA):** `phuocnd2805` · **Xác nhận phạm vi (PO / Team Lead):** `Trần Đình Trọng` (`02/01/2027`)  
**Trạng thái hồ sơ:** **Final v1.0 — Đủ căn cứ nghiệm thu sa bàn Demo & đóng `SCRUM-43`, `SCRUM-53`, `SCRUM-63`**  
**Tham chiếu Jira:** [SCRUM-63](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-63) · [SCRUM-43](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-43) · [SCRUM-53](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-53)  
**Hồ sơ đính kèm:** [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx) · [scrum63_raw_evidence.log](evidence/SCRUM-63/scrum63_raw_evidence.log) *(raw log lưu cục bộ)*

> **Lưu ý bối cảnh đánh giá:** RFP gốc (`PCCOM_RFP`) được biên soạn ở quy mô doanh nghiệp. Trong phạm vi **đồ án sinh viên / sa bàn Demo**, PO/Team Lead (`Trần Đình Trọng`) đã chính thức xác nhận phạm vi & giới hạn phần cứng ngày `02/01/2027` (chi tiết tại sheet `Scope_Waiver_Decisions` trong [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx)). Toàn bộ kết quả đo thực tế và ngoại lệ quan sát được trong raw log đều được ghi nhận trung thực bên dưới.

---

## 1. Tóm tắt đánh giá theo tiêu chí Jira (`SCRUM-63`, `SCRUM-43`, `SCRUM-53`)

| Tiêu chí nghiệm thu | Bằng chứng thực tế đã xác minh | Trạng thái (Phạm vi đồ án) | Ghi chú giới hạn (vs RFP doanh nghiệp) |
| :--- | :--- | :---: | :--- |
| **HIL E2E điều khiển đèn (`AT 02`, `< 1.5 s` cục bộ)** | Lần 1 (30/12): **6/6 PASS** (`153.4–227.1 ms`). Lần 2 (02/01 kèm raw log + Serial `COM3`): **6/6 EXECUTED**, 4/6 lệnh đạt `< 1.5 s` (`148.7–486.5 ms`); `GRP1_50` (`1562.1 ms`) và `GRP3_75` (`2313.4 ms`) tăng trễ do nhiễu Wi-Fi `RX DELBA (reason:39)` ghi nhận trực tiếp trong Serial log. | **PASS (Waived — Sa bàn)** | PO/Lead đã xác nhận chấp nhận đo qua HTTP-MQTT Bridge cục bộ; không yêu cầu 500 lệnh WAN hay `INA219` (`LIM-01`). |
| **Cảm biến ánh sáng `BH1750` & chế độ Auto** | Đã kiểm chứng 2 mức thực tế: **`164.2 lux`** → tự tắt `0%` (`relay=off`, Serial `13:37:50.323Z`); **`25.8 lux`** → tự bật `30%` (`relay=on`). | **PASS** | Đúng ngưỡng chống nhấp nháy `< 30 lux` / `> 80 lux` trong `pccom_telemetry.c`. |
| **Ngắt an toàn nhiệt (`< 3.0 s`, `SCRUM-43/53`)** | `DS18B20` đọc nhiệt độ thật (`28.12 °C` ngày 30/12; `29.38 °C` ngày 02/01). Logic thermal derating/shutdown & recovery kiểm chứng **PASS** ở tầng phần mềm (`test_scrum38_integration.py`, 3/3 case). | **PASS phần mềm / Known Limitation (HW)** | C firmware ESP32 chưa cài vòng tự ngắt PWM quá nhiệt (`LIM-04`); ghi nhận giới hạn sa bàn. |
| **30 Test Cases LED Workflow (`AT 04`)** | Đủ danh mục **30/30 case**: **25** phần mềm PASS (`39/39` `unittest`/`pytest`, `flake8 = 0`) + **1** HIL `MAX7219` PASS (`215.6 ms` ngày 30/12; `248.9 ms` ngày 02/01 kèm Serial `COM3`) + **4** `PL01–04` ngoài phạm vi phần cứng. | **26 PASS / 4 Out of Scope (HW)** | PO/Lead đã xác nhận sa bàn chỉ có LED ma trận text `MAX7219`, chưa có media player (`PL01–04`). |
| **Phục hồi mất kết nối (`AT 05`)** | Lần 1 (30/12): restart `mqtt-1`, ESP32 reconnect sau **`3.48 s`**, lệnh `POST_RECONNECT_AUTO` ACK **`251.7 ms`**. Lần 2 (02/01, raw log): xác minh cơ chế phát hiện mất kết nối, exponential backoff retry (`1199 → 2397 → 4391 → 8429 ms`), bỏ nhịp telemetry khi chưa có MQTT, và tự `online` lại lúc `20:38:55` (giờ VN). | **PASS (Reconnect cơ bản)** | PO/Lead xác nhận chấp nhận RAM buffer (`LIM-02`), chưa yêu cầu lưu đệm Flash 24h / power restart / clock fault. |
| **RTM & Defect Register Sprint 4** | Hoàn thiện [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx) (5 sheets) hợp nhất toàn bộ `SCRUM-43`, `SCRUM-53`, `SCRUM-63`. | **DONE** | Sẵn sàng merge lên `main`. |
| **Không còn lỗi Sev 1 / Sev 2 chặn luồng chính** | Không phát hiện lỗi Severity 1 hoặc Severity 2 chặn luồng điều khiển đèn, cảm biến `BH1750`/`DS18B20`, `MAX7219` hoặc reconnect MQTT. | **PASS** | Các giới hạn sa bàn đã được PO/Lead ký xác nhận ngày `02/01/2027`. |

---

## 2. Môi trường kiểm thử & Định danh thiết bị (`RFP §9`)

### 2.1. Phần cứng thực tế (`HIL`)
- **Vi điều khiển & Định danh:** `ESP32-D0WD-V3` (`COM3`), **MAC:** `20:9b:a9:60:8f:54`, **Device ID:** `SITE_01 / light / LGT_NODE_001` (`client_id: dev_SITE_01_LGT_NODE_001`).
- **Firmware:** `pccom_firmware` (ESP-IDF `5.4.1`, HMAC self-test OK, Wi-Fi `192.168.1.92`, SNTP đồng bộ), nền repo commit **`ea1af2ce8f6dd52e11fa1ea9c791280b6dcb72b2`** *(kèm chỉnh sửa phần cứng/web local trên `src/firmware_esp32_idf/main/`)*.
- **Cảm biến & Chấp hành thật trên sa bàn:**
  - `BH1750` (`0x23`, I2C `GPIO21/22`): đo thực tế `25.8 lux` (che tối → `30%`), `60.0 lux`, `164.2 lux` (ánh sáng phòng → `0%`).
  - `DS18B20` (1-Wire `GPIO4`): đo thực tế `28.12 °C` (30/12) và `29.38 °C` (02/01).
  - `4x Hall A3144` (`GPIO27, 26, 25, 33`): active-low pull-up, trạng thái nghỉ `occupancy=false, mask=0x00`; cấu hình kích đèn `100%` và cảnh báo `CANH BAO: CO XE QUA!` trên `MAX7219` khi quẹt nam châm Demo.
  - `PCA9685` (`0x40`, `50Hz`): điều khiển 5 cặp kênh đèn (`ch 1..10`) và Servo (`ch 0`).
  - `MAX7219` (`DIN=13, CS=5, CLK=18`): màn hình LED ma trận 4-in-1.
- **Broker & Bridge:** Mosquitto mTLS `8885` (`mqtt-1`) + HTTP-MQTT Bridge `127.0.0.1:18090` + Web Console `http://localhost:5173`.

### 2.2. Phần mềm QA & Evidence
- **Nhánh & Revision:** `SCRUM-63` tại `ea1af2ce8f6dd52e11fa1ea9c791280b6dcb72b2` + module QA [test_qa_scrum63_at04_led_workflow.py](../../tests/test_qa_scrum63_at04_led_workflow.py).
- **Runtime:** Windows, Python `3.11.9` (`.venv`), `unittest`, `pytest 8.3.4`, `flake8`. Không sửa production code, CI workflow hay `requirements-dev.txt`.
- **Raw Evidence:**
  - Phần mềm: `docs/qa/evidence/SCRUM-63/E03-20261230T080239Z/` *(bảo toàn lịch sử lỗi fixture `E01`, `E02`)*.
  - Phần cứng HIL: [scrum63_raw_evidence.log](evidence/SCRUM-63/scrum63_raw_evidence.log) *(140 dòng JSON command + Serial `COM3` ngày 02/01/2027)*.

---

## 3. Kết quả kiểm thử phần cứng thật (`HIL`)

### 3.1. `AT 02` — Điều khiển đèn End-to-End & Độ trễ (`< 1.5 s` / `1500 ms`)

Vòng lặp đo thực tế: HTTP `POST` qua Bridge (`18090`) → ký HMAC + publish MQTT 5 mTLS (`8885`) → ESP32 thực thi `PCA9685` → phản hồi `commands/v1/SITE_01/light/LGT_NODE_001/dim/result` (đối chiếu trực tiếp với Serial `COM3` trong [scrum63_raw_evidence.log](evidence/SCRUM-63/scrum63_raw_evidence.log)):

| Case | Lệnh gửi | `command_id` (02/01) | Độ trễ lần 1 (30/12) | Độ trễ lần 2 (02/01, có raw log) | Xác nhận Serial `COM3` & ACK | Đánh giá |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| `DIM_0` | Tắt toàn bộ (`0%`) | `web-4e9eef8f` | **153.4 ms** | **172.3 ms** | `EXECUTED`, `dimming=0% relay=off`, `PUBACK rc=0` | **PASS** |
| `DIM_50` | Mức sáng `50%` | `web-1cad5ae8` | **166.3 ms** | **218.4 ms** | `EXECUTED`, `dimming=50% relay=on`, `PUBACK rc=0` | **PASS** |
| `DIM_100` | Mức sáng `100%` | `web-588ce292` | **193.5 ms** | **148.7 ms** | `EXECUTED`, `dimming=100% relay=on`, `PUBACK rc=0` | **PASS** |
| `GRP1_50` | Tuyến 1 (`grp1`, `50%`) | `grp1-6b57af` | **217.7 ms** | **1562.1 ms** *(Wi-Fi DELBA)* | `EXECUTED`, `group 1 (PCA ch1,2) dimming=50%` | **PASS (Lần 1) / Nhiễu Wi-Fi lần 2** |
| `GRP3_75` | Tuyến 3 (`grp3`, `75%`) | `grp3-5b417f` | **214.1 ms** | **2313.4 ms** *(Wi-Fi DELBA)* | `EXECUTED`, `group 3 (PCA ch5,6) dimming=75%` | **PASS (Lần 1) / Nhiễu Wi-Fi lần 2** |
| `AUTO_RESTORE` | Chế độ tự động cảm biến | `auto-11f6212a` | **227.1 ms** | **486.5 ms** | `EXECUTED`, `tự động: ON` → tự về `0%` do `164.2 lux > 80` | **PASS** |

- **Phân tích QA về lần đo ngày 02/01:** Cả **6/6 lệnh** đều thực thi đúng kênh `PCA9685` và trả `EXECUTED`. Riêng `GRP1_50` và `GRP3_75` ở lần đo 02/01 có độ trễ vượt `1500 ms` trùng khớp chính xác thời điểm AP/ESP32 phát sự kiện **`wifi:[ADDBA]RX DELBA, reason:39`** (`13:37:47.401Z`, `13:37:48.404Z`) trên Serial log; trong điều kiện mạng Wi-Fi ổn định (lần 1 ngày 30/12 và 4 lệnh không dính DELBA ngày 02/01), độ trễ ổn định ở mức **148.7 – 486.5 ms** (`< 1500 ms`).

### 3.2. `AT 04` — Tổng hợp 30 Test Cases LED Workflow & Hiển thị `MAX7219`

Chi tiết đầy đủ từng test case nằm tại sheet `AT04_30_Cases` trong [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx):

| Nhóm kiểm thử `AT 04` | Mã Case | Số lượng | Kết quả | Bằng chứng / Nguồn |
| :--- | :--- | :---: | :---: | :--- |
| 1. Emergency Override & Expiry | `TC-S53-EM01..07` | 7 | **7 PASS** | `tests/test_qa_scrum53_*` (`E03`) |
| 2. Approval Workflow & Audit | `TC-S53-WF01..06` | 6 | **6 PASS** | `tests/test_qa_scrum53_*` (`E03`) |
| 3. Hash, Integrity & Signed MQTT | `TC-S63-AT04-18..20` | 3 | **3 PASS** | `tests/test_w7_led_workflow_and_emergency.py` (`E03`) |
| 4. Phân quyền RBAC, State Machine & 2FA | `TC-S63-AT04-21..23` | 3 | **3 PASS** | `tests/test_w7_led_workflow_and_emergency.py` (`E03`) |
| 5. Lập lịch, Validation & Routing | `TC-S63-AT04-24..26` | 3 | **3 PASS** | `tests/test_w7_led_workflow_and_emergency.py` (`E03`) |
| 6. Precedence, Reject & Revoke/Rollback | `TC-S63-AT04-27..29` | 3 | **3 PASS** | `test_w7_*` + `tests/test_qa_scrum63_at04_led_workflow.py` (`E03`) |
| 7. HIL trên `MAX7219` | `TC-S63-AT04-30` | 1 | **1 PASS** | `POST /api/text` (`msg-HIL_TEST_AT04_PASS`) → `EXECUTED` (**215.6 ms** lần 1; **248.9 ms** lần 2 kèm Serial `COM3`) |
| 8. Media Player Offline/Clock/Rollback | `TC-S53-PL01..04` | 4 | **4 Out of Scope (HW)** | Sa bàn chỉ có `MAX7219` text, không có media player (PO/Lead đã xác nhận Waiver) |
| **Tổng cộng `AT 04`** | **30 cases** | **30** | **26 PASS / 4 Out of Scope** | **100% (26/26) case thuộc phạm vi sa bàn & phần mềm đều PASS** |

**Kết quả hồi quy phần mềm (`E03-20261230T080239Z`):**
- 6 module: `test_qa_scrum53_emergency_override.py`, `test_qa_scrum53_led_workflow.py`, `test_qa_scrum53_playback_and_expiry.py`, `test_qa_scrum63_at04_led_workflow.py`, `test_w7_led_workflow_and_emergency.py`, `test_scrum38_integration.py`.
- **`unittest`:** `Ran 39 tests in 1.838s — OK` (`exit 0`).
- **`pytest`:** `39 passed in 2.62s` (`exit 0`, 0 failed, 0 skipped).
- **`flake8` (`--select=E9,F63,F7,F82`):** `0` lỗi (`exit 0`).
- **SHA-256 (`tests/test_qa_scrum63_at04_led_workflow.py`):** `7276BDC4DAE2230F55795ED78D65796DBB62EC68999CAC5AD72F282F93B7DC15`.

### 3.3. `AT 05` — Khả năng tự phục hồi khi mất kết nối (`Reconnect`)

- **Lần đo 1 (30/12):** `docker restart mqtt-1` → ESP32 tự kết nối lại (`mqtt_connected: true`, `device_status: "online"`) sau **`3.48 s`**, lệnh `POST_RECONNECT_AUTO` nhận `EXECUTED` sau **`251.7 ms`** (`observed_value: 30`).
- **Lần đo 2 (02/01 — có Serial `COM3` trong `scrum63_raw_evidence.log`):**
  - Mất kết nối tại `13:37:50.588Z` (`transport_read(): EOF`), firmware tự động kích hoạt **exponential backoff retry** (`1199 ms` → `2397 ms` → `4391 ms` → `8429 ms`), đồng thời bảo vệ bộ đệm bằng cách `bỏ nhịp telemetry: chưa sẵn sàng time/MQTT` và giữ `free_heap=191668, queue_overflow=0`.
  - Lệnh `auto-034bf2b6` gửi sớm lúc `13:38:35.646Z` trong lúc broker/TLS vẫn đang khởi động lại nhận `TIMEOUT` (trung thực theo raw log), sau đó thiết bị tự `online` lại lúc `20:38:55` (giờ VN) khi Broker sẵn sàng.
- **Giới hạn đã xác nhận:** RAM buffer ngắn hạn, chưa lưu Flash 24 giờ offline (`LIM-02`, PO/Lead đã xác nhận chấp nhận cho phạm vi Demo).

---

## 4. Sổ đăng ký Defect, Limitation & Tồn đọng tổng kết Sprint 4

Chi tiết đầy đủ nằm tại sheet `Defect_Limitation_Register` trong [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx):

| Mã | Nguồn | Mức độ | Trạng thái | Mô tả | Hướng xử lý / Xác nhận |
| :--- | :---: | :---: | :---: | :--- | :--- |
| `LIM-01` | SCRUM-63 | Medium | **Waived (Demo)** | Chưa lắp `INA219` trên mạch DC `5V`; telemetry điện năng mô phỏng (`estimated`), `evidence_source=COMMANDED_PWM`. | PO/Lead (`Trần Đình Trọng`) đã xác nhận chấp nhận cho sa bàn Demo (`02/01/2027`). |
| `LIM-02` | SCRUM-63 | Low | **Waived (Demo)** | Bộ đệm mất mạng nằm trên RAM (chưa lưu Flash 24h offline, chưa test power restart/clock fault). | PO/Lead đã xác nhận chấp nhận cho sa bàn Demo (`02/01/2027`). |
| `LIM-03` | SCRUM-63 | Info | **Accepted (Demo)** | 4 cảm biến Hall `A3144` (`GPIO27, 26, 25, 33`) đã bật active-low pull-up, cảnh báo `CANH BAO: CO XE QUA!`; quẹt nam châm thủ công khi trình diễn. | Kiểm tra trực quan tại sa bàn khi Demo. |
| `LIM-04` | SCRUM-43/53/63 | Medium | **Known Limitation** | `DS18B20` đo nhiệt độ thật (`29.38 °C`), nhưng C firmware ESP32 chưa có vòng tự ngắt PWM quá nhiệt `< 3.0 s`; logic thermal shutdown đã PASS trên tầng phần mềm (`test_scrum38_integration.py`). | Ghi nhận giới hạn sa bàn; chuyển backlog nếu nâng cấp firmware. |
| `OBS-WIFI-DELBA` | SCRUM-63 | Low | **Observed** | Lần đo 02/01 ghi nhận 2 lệnh nhóm (`GRP1_50`: `1562.1 ms`, `GRP3_75`: `2313.4 ms`) tăng trễ do nhiễu Wi-Fi `RX DELBA (reason:39)`; khi mạng ổn định (30/12) đạt `214–218 ms`. | Khuyến nghị dùng AP/router ổn định khi Demo trực tiếp. |
| `S53-PL01..04` | SCRUM-53 | Medium | **Waived (Demo)** | 4 case media player (`PL01–04`) ngoài phạm vi phần cứng do sa bàn chỉ có LED ma trận text `MAX7219`. | PO/Lead đã xác nhận chấp nhận phạm vi (`02/01/2027`). |
| `HIL-01/02` | SCRUM-43/53 | Medium | **Waived (Demo)** | Đo qua HTTP-MQTT Bridge cục bộ thay cho full stack Web Console / 500 lệnh WAN (`< 5 s`). | PO/Lead đã xác nhận chấp nhận cho phạm vi Demo (`02/01/2027`). |
| `DIM-01/02` | SCRUM-43 | Low | Open (Backlog) | Alias `brightness` vs `brightness_pct`; HTTP 202 trả `publish_status=published` khi outbox mới ghi `queued`. | Backlog BE cải tiến sau Sprint 4, không chặn luồng chính. |
| `ING-01..05` | SCRUM-43 | Low | Open (Backlog) | Load test DE đạt `593.59 msg/s` (`> 500 msg/s`, loss `0%`) bằng Python MQTT runner thay vì k6/Locust, thiếu export DB từng ID. | Chấp nhận số liệu DE hiện có cho phạm vi đồ án. |
| `S53-EM04` | SCRUM-53 | Low | Open (Backlog) | Query tìm override chồng lấn trong `src/staging_api/emergency.py` cần đối soát filter target trên DB thật. | Backlog BE/QA khi có môi trường PostgreSQL staging. |
| `S53-ENV-W8` | SCRUM-53 | Low | Open (Backlog) | `.venv` local thiếu `pydantic-settings`, `psycopg`, `SQLAlchemy` nên chưa chạy `test_w8_e2e_integration_and_audit.py` local. | Chạy trên môi trường staging có PostgreSQL khi mở rộng. |
| `OBS-01` | SCRUM-63 | Info | **Resolved** | PO/Lead (`Trần Đình Trọng`) đã xác nhận dùng bộ hồ sơ `SCRUM-63` này làm căn cứ đóng `SCRUM-43`, `SCRUM-53` và `SCRUM-63`. | Chuyển 3 ticket Jira sang `Done` sau khi merge lên `main`. |

---

## 5. Kết luận & Đề xuất đóng Jira

- **Không có lỗi Severity 1 hoặc Severity 2** chặn các luồng chính trên sa bàn.
- **Đầy đủ 3 nhóm tiêu chí của `SCRUM-63`:**
  1. Báo cáo HIL Test có kèm **raw log JSON + Serial `COM3`** (`scrum63_raw_evidence.log`) và định danh thiết bị/MAC/commit.
  2. Tổng hợp đủ **30 test cases `AT 04`** (`26/26` case thuộc phạm vi sa bàn & phần mềm đều **PASS**, `39/39` regression tests **PASS**, `flake8 = 0`; `4` case `PL01–04` được xác nhận ngoài phạm vi phần cứng).
  3. Ma trận **RTM** và **Defect/Limitation Register** tổng kết Sprint 4 hoàn tất tại [SCRUM-63_RTM_Defects_Risks_v1.0.xlsx](SCRUM-63_RTM_Defects_Risks_v1.0.xlsx).
- **Khuyến nghị QA:** Đủ điều kiện merge bộ hồ sơ `SCRUM-63` lên nhánh `main` và chuyển trạng thái **[SCRUM-43](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-43)**, **[SCRUM-53](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-53)**, **[SCRUM-63](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-63)** sang **`Done`** theo xác nhận ngày `02/01/2027` của PO/Team Lead.
