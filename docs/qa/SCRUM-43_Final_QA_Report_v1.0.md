# SCRUM-43 — Gate G2 Integrated Pilot | Final QA Report v1.0

**Ngày báo cáo** 19/12/2026 (UTC+7) · **Phạm vi** [SCRUM-43](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-43) · **Người nhận** Team Lead, PO và các nhóm phụ trách tích hợp.

**Khuyến nghị QA — Giữ mở SCRUM-43.** QA chưa có số đo điều khiển từ Web đến đèn hoặc thời gian ngắt an toàn trên thiết bị thật. Chưa xác nhận được toàn bộ critical test cases đều PASS. Hồ sơ này tổng hợp kết quả hiện có để Team Lead xem xét. Quyết định nghiệm thu thuộc bên có thẩm quyền.

## 1. Mức đáp ứng tiêu chí

| Tiêu chí | Bằng chứng tại thời điểm báo cáo | Đánh giá QA |
|---|---|---|
| Web Console → FastAPI → MQTT Staging → ESP32 → LED | Đã kiểm tra router và lệnh ghi vào outbox bằng test double. Thiếu bằng chứng thực thi DIM trên bo và đầu ra LED. | BLOCKED |
| Control E2E < 1,5 s | Chưa đo từ thao tác UI đến thay đổi đầu ra độc lập. | BLOCKED |
| Safety cutoff < 3,0 s | Chưa có profile nhiệt được duyệt và phép đo ngắt vật lý. | BLOCKED |
| Ingestion > 500 msg/s | DE ghi 593,586648 msg/s. QA đối chiếu được phép tính. Chưa xác nhận tương đương với bài chạy k6/Locust theo ticket. | Đạt ngưỡng trong lần chạy DE. Xác minh chính thức BLOCKED |
| Đủ số liệu thực tế, toàn bộ case trọng yếu PASS | Thiếu hai phép đo SLA, danh sách critical được phê duyệt và bằng chứng tương ứng. | BLOCKED |

[Hồ sơ tuần 6](../specifications/GATE_G2_ACCEPTANCE_AND_DEMO_W6.md) chuyển phần HIL sang Sprint 4. [Biên bản PO tuần 7](../specifications/GATE_G2_ACCEPTANCE_MINUTES_AND_DEMO_SCRIPT_W7.md) ghi firmware đạt, trong khi [hồ sơ lab](../test_reports/FIRMWARE_W6_HARDWARE_VALIDATION.md#L3-L5) vẫn ghi PENDING / NOT RUN. QA giữ nguyên kết luận của PO trong nguồn và đề nghị đối soát build, thiết bị và log thực tế. RFP tiếng Anh (bản local `PCCOM_RFP_Intelligent_Lighting_and_Outdoor_LED_Display_Systems.md`, dòng 238) đặt G2 ở tuần 8, gồm cả display publishing, fallback, diễn tập triển khai và rollback, cùng khả năng bắt đầu quan sát. SCRUM-43 chưa xác minh trọn phạm vi đó.

## 2. Baseline và phương pháp

- Nhánh `SCRUM-43`, HEAD `54a36d7fc9b330a77b0ffcfa52d10e82c643620b` cùng các thay đổi QA local. Các suite chạy ở những thời điểm khác nhau. Chỉ checkout HEAD sẽ thiếu thay đổi QA.
- Windows, Git Bash, Python 3.11.9 trong `.venv`, unittest, dữ liệu tổng hợp. QA không chạy lại tải, không truy cập broker, Cloud Staging, PostgreSQL thật hoặc thiết bị trong các lượt offline. Không có lượt SIL khép kín.
- Môi trường thiếu psycopg, SQLAlchemy, pydantic-settings và PostgreSQL cô lập. Paho MQTT 2.2.0 lệch pin 2.1.0 trong [requirements-dev.txt](../../requirements-dev.txt). Chưa xác nhận khả năng tái lập trên CI.
- Thay đổi QA gồm [harness](../../tools/qa/scrum33/harness.py), [evidence writer](../../tools/qa/scrum33/evidence.py), [harness tests](../../tests/qa/scrum33/test_harness.py), [integrity tests](../../tests/qa/scrum33/test_integrity_scenarios.py) và [Dimming API tests](../../tests/qa/scrum43/test_staging_dimming_api.py). WP-05 đối chiếu đủ 5 SHA-256 với log tương ứng. Không sửa production, CI hay dependency.

## 3. Kết quả phần mềm và chỉ mục execution

**Lưu trữ evidence.** QA giữ 7 file `run.txt` và 9 log của E01–E07 tại `docs/qa/evidence/SCRUM-43/` trên máy QA. Các đường dẫn dưới đây tính từ thư mục đó. Khi cần đối soát, Team Lead liên hệ QA để xem bản gốc. GitHub chỉ chứa chỉ mục cho các lượt chạy này. SHA-256 trong log áp dụng cho file local lúc chạy, có thể khác Git blob khi Git chuẩn hóa CRLF thành LF.

Tính mỗi method ID một lần theo lần chạy mới nhất của suite. Trong **89 method ID**, có **78 PASS, 11 SKIP, 0 FAIL và 0 ERROR** ở các lượt cuối. Không cộng discovery, subtest hoặc lần chạy lại. Thời gian runner không phải độ trễ điều khiển.

| Suite | PASS | SKIP | Evidence local |
|---|---:|---:|---|
| Lighting Control / Safety Supervisor | 17 + 25 | 0 | E01 · `WP-02.2-20261219T063024Z/lighting.log` |
| Core API Commands | 9 | 9 | E02 · `WP-02.3-20261219T063537Z/commands.log` |
| Harness và Integrity sau sửa | 19 | 0 | E04 · `WP-03.2-after-20261219T064353Z/tests.log` |
| Staging request model | 1 | 0 | E05 · `WP-04.1-20261219T064812Z/dimming.log` |
| Staging Dimming router | 7 | 2 | E07 · `WP-04.2-20261219T065054Z/dimming.log` |

**Lịch sử lỗi được giữ nguyên.** E04 thay thế 15 method harness ban đầu (`WP-02.2-20261219T063024Z/qa.log`). E03 (`WP-03.2-before-20261219T064332Z/tests.log`) ghi 9 failure events, gồm 6 subtest, exit 1 trước sửa. E06 (`WP-04.2-20261219T065036Z/dimming.log`) ghi 7 FAIL khi khởi tạo fixture và 2 SKIP, exit 1. QA chuyển network guard xuống sau khi TestClient khởi tạo event loop Windows và trước mọi request. E04 và E07 đều exit 0. Các file run.txt cùng thư mục lưu lệnh, thời gian UTC và exit code.

**11 SKIP** là characterization mặc định tắt, gồm 9 case Core API và 2 case DIM-01/02. QA chưa thực thi các hành vi này và không tính chúng vào compliance.

## 4. Findings và rủi ro còn lại

[Workbook WP-05](SCRUM-43_RTM_Defects_Risks_v0.1.xlsx) ghi chi tiết 15 findings, 6 rủi ro và 19 tham chiếu evidence. Mức ảnh hưởng và owner là đề xuất QA. Hai rủi ro Critical liên quan đến điều khiển và bảo vệ nhiệt. Bốn rủi ro High liên quan đến tải, trạng thái API, môi trường integration và tiêu chí đóng Gate.

### 4.1. Điều khiển và phản hồi thiết bị — HIL-01 đến HIL-05

[React](../../src/frontend/pccom-frontend/src/api.ts#L153) gọi `/api/v1/controls/lighting/dim`. E02 kiểm tra Core API khác tại `/api/v1/controls/dim`. E07 dùng [router Staging](../../src/staging_api/controls_api.py#L202), kiểm tra biên 0/100, request sai, tenant/site, role, asset thiếu hoặc chưa có binding, replay và conflict. Assertion kiểm tra command ID, correlation, pending và ý định ghi queued. Danh tính, DB và audit dùng test double. JWT, transaction thực, lưu bền vững, cạnh tranh đồng thời và MQTT chưa được kiểm chứng.

[Handler ESP-IDF](../../src/firmware_esp32_idf/main/pccom_reserved.c#L36-L43) trả ESP_ERR_NOT_SUPPORTED. [Hồ sơ firmware](../test_reports/FIRMWARE_W6_HARDWARE_VALIDATION.md#L172-L174) ghi chưa subscribe DIM trực tiếp. Cần xác nhận mode triển khai, gateway nếu có và firmware build. [Nhiệt độ telemetry](../../src/firmware_esp32_idf/main/pccom_telemetry.c#L250) vẫn được mô phỏng.

### 4.2. Hợp đồng Dimming — DIM-01/02 còn mở

- **DIM-01.** [OpenAPI](../backend/SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml#L1341-L1351) yêu cầu brightness_pct. [Model](../../src/staging_api/domain.py#L131-L156) chấp nhận brightness thay thế. E05 kiểm tra hành vi model. Cần BE/PO chốt alias ở cấp HTTP.
- **DIM-02.** [Handler](../../src/staging_api/controls_api.py#L311-L338) ghi queued nhưng phản hồi publish_status=published và command_status=pending. Cần BE/TL thống nhất ý nghĩa published. HTTP 202 chỉ xác nhận tiếp nhận. QA chưa có bằng chứng broker PUBACK, ACK ứng dụng hoặc đầu ra vật lý từ phản hồi đó.

### 4.3. Tải và toàn vẹn dữ liệu — ING-01 đến ING-05

Nguồn DE ngày 06/12/2026 gồm [manifest](../w6-de-scrum-39/evidence/20261206T071121Z-load.vC8DYu/publisher.jsonl), [kết quả](../w6-de-scrum-39/evidence/20261206T071121Z-load.vC8DYu/result.json), [log](../w6-de-scrum-39/evidence/20261206T071121Z-load.vC8DYu/load.log) và [missing IDs](../w6-de-scrum-39/evidence/20261206T071121Z-load.vC8DYu/missing-ids.json). WP-03.1 đối chiếu trong phiên làm việc, không lưu raw log QA riêng.

- Manifest có 18.000 UUID duy nhất, sequence liên tục 0–17.999, một asset. DE dùng synthetic MQTT QoS 1, mục tiêu 600 msg/s trong 30 s, báo 18.000 PUBACK thành công và không có publisher error.
- Từ số liệu DE, 17.860 / 30,088278 ≈ 593,586645 msg/s. Chênh lệch với kết quả DE phù hợp với làm tròn thời gian. [Runner](../../tools/staging/w6-de-test.sh#L218-L241) đo đến sau truy vấn DB và cho phép drain tối đa 15 s.
- Cuối cửa sổ còn chênh 140 ID. DE ghi đủ 18.000 sau drain, danh sách thiếu rỗng, loss báo cáo 0%, dưới ngưỡng 0,1% của [SCRUM-39](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-39). Không có dữ liệu để xác định độ trễ từng ID.
- Manifest tạo trước publish. Tập ID không thể hiện số dòng DB trùng. Thiếu export DB và dấu thời gian theo ID để tái lập độc lập. Không suy rộng sang tải dài hạn hoặc nhiều asset. DE/TL/PO cần chốt workload, cửa sổ và tính tương đương của Python publisher.

### 4.4. Harness — HAR-04/05/06 đã sửa trong phạm vi QA

E04 xác nhận tách commit trước offer hợp lệ đầu tiên, ghi JSON qua file tạm và hard link không ghi đè, kiểm tra cờ boolean, timestamp nanosecond nguyên và key không trống. Cần kiểm tra hỗ trợ hard link khi đổi filesystem và thống nhất timebase, key khi tích hợp. Kết quả này không bổ sung dữ liệu DB còn thiếu của DE.

## 5. Traceability và điều kiện bàn giao

[RTM v0.2](RTM_G2_SCRUM-33_v0.2.xlsx) và [ATP Execution Matrix](ATP_G2_SCRUM-33_Execution_Matrix_v0.1.xlsx) cung cấp 15 trace rows và 8 case kế thừa. WP-05 ghi **9 BLOCKED, 5 N/A, 1 NOT RUN**. Bảng dưới cập nhật trạng thái hồ sơ tại WP-06, giữ nguyên snapshot WP-05. Tiền tố case là `TC-G2-S33-`.

| Trace | Case | Trạng thái và điều kiện còn thiếu |
|---|---|---|
| TR-01/03 | CTL-01 | BLOCKED · E2E và verified state vật lý |
| TR-02 | CTL-02 | BLOCKED · thiếu vòng ACK và replay đúng topology |
| TR-04 | THM-01 | BLOCKED · thiếu oracle nhiệt và đo ngắt độc lập |
| TR-06/09/11 | LOAD-01, LOSS-01, REC-01 | BLOCKED · thiếu phê duyệt profile và đối soát DB theo ID |
| TR-12/13 | REC-02 và phần G1 chuyển tiếp | BLOCKED · thiếu replay theo boot/clock, phục hồi và bảo vệ thực |
| TR-05/07/08/10/15 | Profile 200 msg/s và các mục tham chiếu | N/A trong WP-05. Vẫn giữ yêu cầu gốc ngoài phạm vi này. |
| TR-14 | RPT-01 | WP-05 NOT RUN. WP-06 đã lập báo cáo. Chưa chạy lại RPT-01 theo oracle được duyệt cho SCRUM-43. |

**Quyết định đề nghị Team Lead điều phối**

1. **PO/TL/QA** chốt danh sách critical, phạm vi G2 và phần giao với [SCRUM-53](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-53). Giữ nguyên tiêu chí chưa xác minh.
2. **BE/IoT/QA** chốt mốc UI, đầu ra độc lập, đồng bộ clock, sai số, cỡ mẫu, statistic và xử lý thiếu feedback. Tách AT 02 (RFP tiếng Anh, dòng 212) đề xuất ≥99% của 500 lệnh hợp lệ được ACK trong 5 s trên WAN quy định và p95 verified state ≤10 s nơi có feedback khỏi SLA E2E <1,5 s.
3. **IoT/Safety/PO** đối soát SCRUM-38/47/48 và [ATP mục 4](ATP_GATE_G2_SCRUM-33_v0.1.md#L39-L44). Chốt profile áp dụng trước xung đột >85, ≥85 và >90 °C. Xác nhận lab, bảo vệ độc lập, hiệu chuẩn và thẩm quyền thực thi. Đo từ lúc vượt ngưỡng được duyệt đến ngắt đầu ra, phân biệt với giảm công suất.
4. **DE/TL** bổ sung dữ liệu theo ID và xác nhận điều kiện dùng lại evidence tải. **BE/TL** chốt DIM-01/02 và môi trường integration cô lập.

Báo cáo đã được lập tại workspace local. Chưa công bố lên GitHub, chưa có xác nhận nghiệm thu hoặc miễn trừ tiêu chí.
