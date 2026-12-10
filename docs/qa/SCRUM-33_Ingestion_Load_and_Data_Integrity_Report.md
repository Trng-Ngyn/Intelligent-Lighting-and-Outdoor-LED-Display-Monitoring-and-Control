# SCRUM-33 WP-06 — Ingestion Load and Data Integrity Report

**Controlled evidence access.** External evidence locators identify artifacts by run ID and filename. Access is pending approval.

Ngày 06/12/2026 (Asia/Bangkok). Branch `test/SCRUM-33-qa-only`, HEAD `332e60c0d2b7b6de2cf3db7bc821bc36bf41549f`. **Offline data-integrity assertions PASS. Product integration chưa sẵn sàng.** LOAD-01, LOSS-01 và REC-01 vẫn **BLOCKED**. Đây là evidence của QA harness in-memory, không có sản phẩm telemetry đi qua MQTT hoặc DB.

## 1. Offline verification

Đã dùng Python 3.11.9 trong `.venv`, `unittest` explicit selection, `tools.run_ci_tests.RecordingResult` và socket guards. Characterization default, runner và discovery policy giữ nguyên. Chỉ chạy `tests/qa/scrum33/test_integrity_scenarios.py`, gồm các delta so với suite WP-04 đã được chạy ở WP-05.

| Mục kiểm | Expected và observed |
| --- | --- |
| Strict boundary arithmetic | 2.000 valid unique offers. Với 1/2/3 missing IDs, exact loss lần lượt `1/2000`, `1/1000`, `3/2000`. So với strict `<1/1000` trả True/False/False, đúng expected. Đây là oracle toán học kiểm equality và hai phía ngưỡng, không chọn approved product SLA. |
| Temporal window | Same key commit trước start và sau cutoff không đóng missing của offer trong window. Late duplicate ngoài cutoff không sửa duplicate/payload verdict của cửa sổ; extra duplicates trong window được ghi riêng. |
| Identity và integrity | Reject cohort pollution ở case invalid flag: invalid offer cùng key không ghi đè valid expected payload hoặc tạo repeat; hai IDs có nội dung giống nhau vẫn là hai expected IDs. Wrong-payload duplicate ở trong cutoff vẫn là mismatch dù những bản cùng key đúng nội dung và loss ID bằng 0. |

**5 PASS, 3 subtests PASS, 7 fixture observations, exit 0, 0 FAIL/ERROR/loader errors.** Existing WP-04/WP-05 evidence đã cover unresolved denominator, invalid window, conflicting valid same-key offers, extras, duplicates, absolute rounding và pacing overrun. Không viết lại hoặc gán PASS mới cho các assertions đó. Test results (External evidence: 20261206T095235419Z/test_results.json) · Expected/observed fixture manifests (External evidence: 20261206T095235419Z/fixture-results.json) · Run log (External evidence: 20261206T095235419Z/unittest.log)

## 2. Harness findings và minimal fix proposals

Diagnostic probes có exit 0 do ghi nhận thành công các quan sát dưới đây. Chúng độc lập với verdict của 5 unit methods. Harness implementation giữ nguyên.

| ID | Phân loại và evidence | Hệ quả và đề xuất scope tối thiểu |
| --- | --- | --- |
| HAR-01 | **Intended pacing behavior; policy unresolved.** `tools/qa/scrum33/harness.py:38–65` giữ absolute slots, có thể yield các slot đã trễ ngay. WP-04/05 đã xác minh overrun với clock giả. | D-04 chốt catch-up/drop/reschedule, bounded burst và pacing timestamp. Chỉ thay QA scheduler/adapter khi owner duyệt semantics; verify chênh planned vs offered thật. |
| HAR-02 | **Intended separation.** `harness.py:97–99,129–146` loss chỉ absent IDs. Fixture new wrong duplicate có loss 0 và payload mismatch. | Report delivery loss và integrity defects riêng, đối soát DB row/terminal state. Owner chốt D-05/D-06; mất dữ liệu logic không được che do key vẫn present. |
| HAR-03 | **Discovery limitation.** `tools/run_ci_tests.py:104–109` default unittest discovery. QA harness dùng explicit selection và hai thư mục QA không có package marker. Không kiểm full CI ở lượt này. | Giữ targeted invocation. Nếu muốn CI gate, yêu cầu shared-scope approval và kiểm selection/retention, giữ characterization policy. |
| HAR-04 | **Confirmed causality gap, material trước integration.** Probe offer t=20, same-key commit t=15 trong window `[10,30]` được matched và loss=0. `harness.py:112–141` dùng global bounds và key set, không giữ first valid offer time hay run ID. Unit riêng xác nhận commit trước start bị loại, commit sau cutoff được list riêng. | Với causal delivery, prior commit chưa chứng minh offer current. Đề xuất QA-owned `harness.py` giữ earliest eligible offer time per key, exclude/classify pre-offer independently, yêu cầu run scoping hoặc approved isolated reset/key namespace. Chốt clock domain/uncertainty và policy trước sửa. Thêm regression cùng approved expected disposition. |
| HAR-05 | **Confirmed publication defect khi interrupted write.** `tools/qa/scrum33/evidence.py:13–16` exclusive-open final file trước write. Probe ghi prefix rồi ném `OSError`, final path còn JSON invalid, retry bị `FileExistsError`. | Đề xuất QA-owned `evidence.py` complete bytes vào temp sibling cùng filesystem rồi atomic publish với no-clobber, bảo toàn file đã có và xử lý temp leftovers. Test interrupted write, conflicting destination và successful exclusive publication. Durability/fsync là quyết định riêng theo evidence storage. |
| HAR-06 | **Confirmed validation gap ở boundary.** `harness.py:13–26,69–78,112–141` type hints và truthiness thông thường. Probe quan sát `valid="false"`, `committed_ns=NaN` và empty key vẫn được accepted/matched. | Nếu input đến từ adapter/file, validate strict bool, nonempty canonical key, comparable payload type, finite integer monotonic timestamps/window (loại bool-as-int) trước arithmetic. Chốt normalize/reject contract; QA-owned `harness.py`/adapter + invalid-data regressions. Không biến probe thành yêu cầu product normative. |
| HAR-07 | **Coverage gap được thu hẹp.** WP-04 có aggregate exact-set và loss/payload separation, thiếu strict equality, precise cutoff isolation, valid-versus-invalid same-key và wrong duplicate order. | WP-06 thêm duy nhất `test_integrity_scenarios.py`. HAR-04–06 được ghi dưới dạng probes vì causal/validation/publication behavior cần fix/authority trước khi đặt regression oracle. |

Probe observations (External evidence: 20261206T095235419Z/diagnostic-observations.json) · Probe log (External evidence: 20261206T095235419Z/diagnostics.log) · Commands (External evidence: 20261206T095235419Z/execution-command.txt) · Exit codes (External evidence: 20261206T095235419Z/exit-codes.txt) · Provenance (External evidence: 20261206T095235419Z/provenance.json)

## 3. Integration readiness và formal dispositions

| Case | Prerequisite chưa đủ tại baseline và required follow-up |
| --- | --- |
| `TC-G2-S33-LOAD-01` — **BLOCKED** | D-04 và D-01 chưa có approved pacing profile: DoD 200, PO >500 và Annex D giữ riêng. Chốt offered/durable rate, window/drain, catch-up policy HAR-01, sample/clock/resources. Cần isolated broker/DB/worker có authorization, reproducible topology và reset/seed manifest. `src/ingestion/publish_demo.py:70–103,144–169` là historical batch utility, không cung cấp approved paced oracle. |
| `TC-G2-S33-LOSS-01` — **BLOCKED** | D-04/05 chốt valid unique cohort, denominator, cutoff, DLQ/late/in-flight/exclusions và precision. Cần durable DB observation và independent offered ledger, không dựa vào MQTT ACK/receipts đơn lẻ. HAR-04/HAR-06 có thể làm sai matched set nếu source contamination/provenance/type không được kiểm soát. Chưa có controlled broker/DB snapshot đã reset. |
| `TC-G2-S33-REC-01` — **BLOCKED** | D-05/06 chốt canonical identity, expected payload/state, replay/outage epochs và deadline. Worker key tenant/site/asset/message ở `src/ingestion/worker.py:44,224–288`, normalized ID ở `src/ingestion/adapters.py:108–114,152–157`. Receipt PK ở `sql/w5_ingestion.sql:1–9`; `tools/data/reconcile.py:17–38` đọc receipts. Cần actual hypertable rows, independent expected normalized data, receipt vs commit timeline và run-scoped reset/ledger controls. Không suy ra commit timestamp từ source time hoặc receipt/app ACK. |

Chưa xác minh availability của broker/DB qua kết nối, theo scope offline. D-04/05/06 và canonical authority còn mở theo [RTM v0.2](RTM_G2_SCRUM-33_v0.2.xlsx) và [ATP G2](ATP_GATE_G2_SCRUM-33_v0.1.md). W5 native synthetic 10.000/10.000 là historical component evidence có môi trường riêng. WP-06 không tạo throughput hoặc loss acceptance evidence. Physical HIL và Gate G2 formal acceptance vẫn BLOCKED tương ứng.

**Remaining execution requirements.** TL/Data/PO chốt approved workload/canonical data và validity/state oracle; DevOps cung cấp isolated broker/DB, as-built hashes, fresh run-scoped database/receipt/cache state và independent durable timestamps, query/readback controls. QA cần evidence writer hardening và verification cho causal admission + typed adapter trước khi dùng harness làm basis cho loss verdict. Mỗi bước cần scope/authorization riêng và giữ historical evidence. Không sửa harness, Developer code/tests, CI hoặc dependencies ở lượt này.
