# SCRUM-53 • Báo cáo QA v1.0 — LED Workflow, Emergency Override và HIL

**20/12/2026 · Đề nghị giữ mở [SCRUM-53](https://hockidoanhnghiep.atlassian.net/browse/SCRUM-53).** 13 case phần mềm đã PASS trên máy QA. Bốn case player còn BLOCKED. Chưa có kết quả CI cho SCRUM-53 hoặc số đo HIL để xác nhận hai tiêu chí Jira.

| Tiêu chí | Kết quả | Phần còn thiếu |
|---|---|---|
| Web Console → FastAPI → Mosquitto Staging → ESP32 → LED, độ trễ < 1,5 s | BLOCKED | Chưa có phép đo đồng bộ từ thao tác UI đến đầu ra vật lý. |
| Ngắt an toàn < 3,0 s theo mô tả công việc | BLOCKED | Thiếu profile nhiệt được duyệt, thiết bị tham chiếu và đo ngắt thực tế. |
| Cập nhật LED Workflow và PASS trên CI | 13 method đã triển khai và PASS local. CI NOT RUN. | Kiểm tra workflow, revision và kết quả từng method trên PR vào main. |

## 1. Phạm vi và traceability

[Matrix 17 case](SCRUM-53_Test_Design_Matrix_v0.1.xlsx) ghi bước thử, oracle, actual và tham chiếu evidence. [RTM, rủi ro và kết quả](SCRUM-53_RTM_Defects_Risks_v0.1.xlsx) ánh xạ case với method và log. Trạng thái PASS giới hạn ở cấp kiểm thử ghi trong matrix.

Baseline `SCRUM-53` tại `bcb4e1e5f624ffddccc08ac81c8a1738ca50ef50` cùng ba module QA local. Windows, Git Bash, Python 3.11.9. Source gồm [payload emergency](../../tests/test_qa_scrum53_emergency_override.py), [workflow và restore](../../tests/test_qa_scrum53_led_workflow.py), [playback và expiry](../../tests/test_qa_scrum53_playback_and_expiry.py). QA không thay đổi production, dependency hoặc CI.

| Phạm vi | Kết quả và giới hạn |
|---|---|
| EM01–07 • DSP 07/08, CTL 03 | 7 PASS. Kiểm tra biên TTL, chuyển playlist, authority và reason, fallback và hai đích chồng lấn. EM05 giả lập truy vấn không còn playlist hợp lệ. |
| WF01–06 • PUB 01/02, DSP 03, SEC 04 | 6 PASS. Kiểm tra digest, đổi lịch sau duyệt, biên phát, cấm tự duyệt và audit khi bị từ chối. Kiểm tra handler trực tiếp với actor giả và logic role thật. Chưa xác nhận HTTP transport, JWT, transaction và audit lưu bền vững. |
| PL01–04 • DSP 04/07/08, PUB 02/03 | 4 BLOCKED. Thiếu player để kiểm tra tải dở, rollback theo lịch, clock không tin cậy và hết hạn khi offline. |

RFP tiếng Anh local, dòng 214, yêu cầu AT 04 gồm 30 case thống nhất. Điều kiện activation ±5 giây áp dụng khi nội dung đã preload ít nhất 15 phút và player đồng bộ. Báo riêng thời gian truyền mạng. Chưa có cơ sở quy đổi các case trên thành tỷ lệ đạt AT 04.

## 2. Evidence và kết quả kiểm tra

QA lưu raw evidence tại `docs/qa/evidence/SCRUM-53/` trên máy local. Sheet Evidence ghi thư mục UTC, file và exit code. Mỗi lượt có `run.txt` lưu lệnh và thông tin thực thi. Nhóm review có thể đề nghị QA cung cấp bản gốc.

| ID | Kết quả |
|---|---|
| E01 / E02 | 7 unit và 6 component PASS lần đầu. |
| E03 | 11 PASS gồm 4 test Developer W7 và 7 kiểm tra tạm. Đã kiểm tra role, xác nhận tường minh, dual-control, hủy, TTL, lệnh phục hồi và yêu cầu ghi audit. Vector TOTP kiểm tra helper. Chưa chạy suite W8 do thiếu pydantic-settings. |
| E04 | 4 SIL PASS. OFF 0%, FULL 100%, hai bản sao lệnh 65% chỉ áp dụng một lần, trễ giả lập 12 giây với TTL 10 giây không áp dụng. |
| E05 | Chạy lại 13 method bằng discovery có lọc và RecordingResult. 13 PASS, 19 subtest PASS, 0 FAIL, ERROR, SKIP và loader error. Flake8 7.5.0 trên ba file với E9,F63,F7,F82 trả 0. |

Tổng 28 kiểm tra thành công gồm 13 method mới, 4 test W7 và 11 kiểm tra tạm. E05 là regression của 13 method, không cộng lần hai. Các script tạm nằm trong provenance, ngoài discovery CI. Hash E05 khớp ba file QA tại thời điểm tổng hợp.

## 3. Ý nghĩa của SIL và rủi ro

E04 dùng fixture Dimming của SCRUM-43 từ commit `a38cfa3`, router FastAPI, outbox giả, gói DIM trong bộ nhớ, parser và trạng thái actuator portable biên dịch bằng g++ 16.2.0. Harness điều phối replay, dựng phản hồi bằng renderer firmware và tạo header phản hồi bằng helper Python. Dispatcher nhận cùng command ID và yêu cầu ghi trạng thái cùng audit qua test double. Trạng thái executed phản ánh giá trị đã ra lệnh. Chưa chạy Web Console, broker thật, runtime ESP-IDF hay đo ánh sáng. Không dùng thời gian chạy unittest làm SLA.

Chưa xác nhận defect sản phẩm mới. Có một rủi ro cần đối soát trong [restore theo đích](../../src/staging_api/emergency.py#L257-L279). Sau khi E2 thay E1 trên A, E1 có thể còn active trên B. Nếu E2 hết trước, truy vấn tìm broadcast khác không lọc trạng thái target của E1 trên A. EM04 chỉ kiểm tra chiều E1 hết trước E2 với kết quả truy vấn giả. BE và QA cần xác nhận policy và hành vi thực tế trước khi phân loại defect.

## 4. Điều kiện để đánh giá lại

1. QA và TL kiểm tra [workflow](../../.github/workflows/ci.yml) trên PR vào main, đối chiếu SHA, 13 method ID ở sheet Execution và outcome. Push riêng SCRUM-53 không kích hoạt workflow hiện tại.
2. BE và TL cung cấp môi trường integration cô lập cho DB, audit và W8. Nhóm player xác nhận khả năng kiểm soát cache, clock và fallback theo site.
3. IoT, Safety và QA chốt lab, quyền thực thi, build, thiết bị đo, mốc thời gian, sai số và statistic trước HIL. Tách ACK, trạng thái được báo cáo và đo đầu ra độc lập. PO và TL xác nhận danh mục nghiệm thu.

Báo cáo này chốt kết quả local tại WP-08. Quyết định nghiệm thu thuộc nhóm có thẩm quyền.
