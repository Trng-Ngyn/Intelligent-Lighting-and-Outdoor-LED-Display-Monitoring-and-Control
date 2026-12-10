# SCRUM-33 WP-04 — Independent QA Test Harness Report

**Controlled evidence access.** External evidence locators identify artifacts by run ID and filename. Access is pending approval. RPT-01 PASS applies to the original WP-04 review snapshot.

Ngày 06/12/2026 (Asia/Bangkok). Branch `test/SCRUM-33-qa-only`, HEAD `332e60c0d2b7b6de2cf3db7bc821bc36bf41549f`. **Harness unit verification PASS. RPT-01 PASS cho scoped document review.** Formal acceptance và các case integration/physical vẫn giữ disposition của RTM/ATP; không có execution evidence mới cho chúng.

## 1. Targeted assessment và quyền sở hữu

| Thành phần hiện có | Reuse / boundary |
| --- | --- |
| `tools/run_ci_tests.py:104–134,160–170,221–236` (SCRUM-22 QA runner) | Tái sử dụng targeted unittest `--start tests/qa/scrum33`, capture exit và structured `test_results.json`. Invocation qua `-m` từ repo root. Không sửa runner, CI hoặc thêm package markers vào tree để bật default discovery. |
| `src/ingestion/publish_demo.py:70–103,144–169` | Developer-owned demo/benchmark dùng MQTT/database và chạy batch rate. Evidence W5 có ích cho protocol review. Harness không import, chạy hoặc tạo bản sao utility này. |
| `tools/data/reconcile.py:17–38` và `sql/w5_ingestion.sql:1–20` | Reconciler live dùng receipt ledger và DB, chỉ kiểm missing expected IDs. Reuse khái niệm offered/stored identity làm integration seam; harness dùng key/payload do caller cung cấp và kiểm in-memory exact sets. |
| `src/ingestion/worker.py:224–307,347–388,413–465`, `docker-compose.staging.yml:67–89` | Worker business key/dedup, commit và MQTT ACK là integration references. Cần signed canonical mapping, writer/ledger-to-row binding và isolated environment trước integration. Harness không khẳng định consumer thực enforce đúng oracle. |

Căn cứ [WP-01](SCRUM-33_Requirement_Analysis_and_Gap_Assessment.md), [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx), [ATP G2 v0.1](ATP_GATE_G2_SCRUM-33_v0.1.md) và [Test Case Design G2 v0.1](Test_Case_Design_G2_SCRUM-33_v0.1.xlsx). Scope chỉ thêm QA tools/tests, report và run evidence. Không có product adapter, live publishers hoặc phụ thuộc package mới.

## 2. Harness architecture

- **Fixture** `tools/qa/scrum33/harness.py::fixture_manifest` sinh stable UUID5 theo fixture ID và sequence, payload synthetic riêng. Có fixture manifest IDs thực tế trong evidence. Caller phải cung cấp approved product mapping nếu thực hiện integration sau này.
- **Pacing** `pace` tính absolute deadlines theo rational rate, round về ns, inject clock/wait và trả scheduled/observed time. Deadline lấy mốc đầu, không rebasing khi overrun. Các slot quá hạn được trả ngay, nên adapter sau này cần chính sách late/drop/backpressure trước khi dùng làm scheduler live. Harness tự nó không gửi message.
- **Reconciliation** `reconcile` nhận offers trong `[start,end)` và commits trong `[start,cutoff]`. Count valid unique denominator, subtract missing IDs, report extras, duplicate repeats, payload mismatch, after-cutoff IDs và invalid attempts. Reject denominator rỗng, window sai và conflicting valid offers cùng key. Loss là exact fraction của absent IDs; integrity mismatch giữ riêng. Caller phải đưa keys/payloads so sánh được. Receipt, DLQ, late semantics và business-state verifier của product còn open.
- **Evidence** `tools/qa/scrum33/evidence.py::write_json/sha256_file` tạo JSON mới exclusive, reject NaN và hash bytes. Structured unit results do runner hiện có ghi. Evidence schema không đặt workload SLA, thermal limits hoặc acceptance rule.

## 3. Verification và RPT-01

| Check | Expected | Actual / disposition |
| --- | --- | --- |
| QA harness unit suite | Fixture deterministic, absolute schedule và overrun behavior, exact set/payload/loss, undefined denominator và exclusive evidence writer. Offline. | **10 PASS, 6 subtests PASS**, 0 FAIL/ERROR/discovery errors, exit 0. Python 3.11.9 từ `.venv`. Không kết nối broker, DB, network hoặc hardware. Structured results (External evidence: 20261206T091054278Z/test_results.json) · Run log (External evidence: 20261206T091054278Z/unittest.log) |
| `TC-G2-S33-RPT-01` D-07 | Local QA document-review snapshot, case→evidence links, scope/status, unresolved authority và provenance fields nhất quán. | **PASS, 6/6 checks**, exit 0. Đối soát 15 trace rows và 8 case IDs RTM/ATP/design, 7 cases còn BLOCKED trong design và RPT case trước execution là NOT RUN. Ghi actual riêng cho RPT-01. Gate G2/requirements không được adjudicate. RPT structured actual (External evidence: 20261206T091054278Z/rpt-01.json) · Review log (External evidence: 20261206T091054278Z/rpt-01.log) |

Unit commands (External evidence: 20261206T091054278Z/harness-commands.txt) · Review command (External evidence: 20261206T091054278Z/rpt-01-command.txt) · Fixture manifest (External evidence: 20261206T091054278Z/fixture-manifest.json) · Run provenance (External evidence: 20261206T091054278Z/provenance.json)

## 4. Remaining blockers và residual risks

- **D-01 / DEP-01/02** còn thiếu issued SCRUM-33 AC, signed interface matrix và scope authority. RPT PASS chỉ kiểm hồ sơ hiện có và việc ghi rõ gaps.
- **D-04/05/06 / SCRUM-33:BLK-03** còn workload 200/>500 và window/cutoff, valid/invalid rules, per-device identity, expected normalized payload/terminal state, duplicate/DLQ and approved persistent-state semantics. Unit fixtures chỉ có oracle toán học. Chưa verify actual MQTT/DB pacing, record delivery, durable semantics hoặc real outage.
- **D-02/06 / SCRUM-33:BLK-02/04** cần owner xử lý MQTT routing, Backend seam và clean QA/CI baseline. Run này targeted theo scope, không thay full unittest hoặc chứng minh legacy product tests xanh.
- **D-03 / SCRUM-33:BLK-01** Physical HIL, latency to independent output, thermal response và real safe recovery vẫn BLOCKED theo AGENTS.md §14. Chọn instrumentation và lab readiness trước execution. Không suy ra Gate G2 từ synthetic check hoặc app ACK.

## 5. Proposed WP-05/06

- **WP-05 — targeted Software/SIL.** Sau scope/oracle và isolation approval, thiết kế adapter QA-only dùng synthetic command/replay fixtures cho CTL-02 và REC-02. Xác minh correlation/recovery traces theo observed behavior, record deviations và blocker disposition. Giữ riêng capture events phát sinh từ fake clock và output thật.
- **WP-06 — synthetic integration candidate.** Sau D-04/05/06 và môi trường isolated được duyệt, kết nối approved pacing/validity adapters với broker/DB fixtures, thêm per-ID DLQ/late and persisted-state comparison, rồi chạy workload đã chốt với raw evidence. Hardware, Gate G2 approval và live production workload cần task riêng.

Không sửa Developer code/tests, shared CI/dependencies hoặc evidence cũ. Không chạy product load, integration, HIL, deploy hay benchmark. Chưa stage, commit hoặc push.
