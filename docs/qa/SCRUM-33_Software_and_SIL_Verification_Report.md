# SCRUM-33 WP-05 — Targeted Software & SIL Verification Report

**Controlled evidence access.** External evidence locators identify artifacts by run ID and filename. Access is pending approval.

Ngày 06/12/2026 (Asia/Bangkok). Branch `test/SCRUM-33-qa-only`, baseline `332e60c0d2b7b6de2cf3db7bc821bc36bf41549f`. **Targeted Software verification PASS. CTL-02 và REC-02 vẫn BLOCKED.** Case assessments trong [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx), [ATP G2 v0.1](ATP_GATE_G2_SCRUM-33_v0.1.md) và [Test Case Design](Test_Case_Design_G2_SCRUM-33_v0.1.xlsx) được giữ nguyên. Lượt này không chạy SIL case, formal acceptance hoặc integration.

## 1. Readiness, scope và kết quả

SCRUM-22 selections bên dưới giữ nguyên source so với `1b0feaa75d9c48fa5a16f4a22a66463e7c602fea` ở các test files đã đối chiếu. Harness giữ implementation của WP-04. Chạy Python **3.11.9** trong `.venv` từ root, dùng `unittest` explicit selection và `tools/run_ci_tests.py::RecordingResult`. Default discovery, existing assertions và `PCCOM_RUN_CHARACTERIZATION` giữ nguyên. Process scope dùng guards cấm socket connect/bind/listen/sendto, create_connection và getaddrinfo. Paho 2.2.0, jsonschema 4.26.0, referencing 0.37.0 và tzdata 2026.6 có sẵn trong local venv. Không sử dụng service/config local.

| Selected QA group | Oracle / prerequisite và coverage mapping | Actual |
| --- | --- | --- |
| `test_protocol_helper_regression` | SCRUM-22 helper assertions và synthetic payloads. L202–378 và L589–672 cover envelope/correlation, replay, ACK vocabulary. Evidence Software hỗ trợ TR-02/TR-12 ở helper level, không kiểm product routing, WAN timing hoặc real fallback. | **47 PASS, 6 SKIPPED** |
| `test_core_api_read` | L185–220,247–477 dùng memory handler fixture, independent aggregate assertions và socket guard; Paho dùng cho import. Cover state/summary read visibility và không có publish side effect. Chưa đo command transitions hoặc ACK lifecycle. | **8 PASS, 5 SKIPPED** |
| `test_contract_schema_candidates` selected Telemetry/Command/Ack/Receipt classes | L19–280, JSON Schema Draft 2020-12 và tracked candidate fixtures. Partial TR-02/09/11 về wire shape và evidence vocabulary. Chưa xác nhận canonical schema hoặc runtime validation. | **27 PASS** |
| `test_normalized_schema_candidates` selected Lighting/LED/CommandRequest/CommandResult classes | L38–258, Draft 7, offline registry, bundled tzdata. Partial TR-02/09/11 về normalized metrics/quality/clock/state shape. Chưa có ingest writer/ledger roundtrip. | **26 PASS** |
| `test_harness` (WP-04) | `tests/qa/scrum33/test_harness.py`, synthetic manifest, fake clock và independent expected sets. Partial TR-05/06/09/11 cho pacing/reconcile math. Không phải load test. | **10 PASS** |

**Tổng 129 methods, 118 PASS, 11 SKIPPED, 527 subtests PASS, 0 FAIL/ERROR/loader errors**, exit 0. SKIPPED là characterization default. Method IDs, raw logs, selectors, source locators và mapping là run evidence. Exact command (External evidence: 20261206T092148945Z/execution-command.txt) · Structured results (External evidence: 20261206T092148945Z/test_results.json) · Raw log (External evidence: 20261206T092148945Z/unittest.log) · Environment (External evidence: 20261206T092148945Z/environment.json) · Coverage mapping (External evidence: 20261206T092148945Z/coverage-executed.json) · Provenance (External evidence: 20261206T092148945Z/provenance.json)

## 2. Exclusions và case readiness

| Case hoặc suite | Disposition | Căn cứ |
| --- | --- | --- |
| `TC-G2-S33-CTL-02` | **BLOCKED**. Independent SIL case chưa đủ isolated product seam/oracle. | D-01/D-02 chưa chốt; `dispatcher.py:21–46` publish `/command` lệch bridge `cmd` (`bridge.py:185–190`). Staging state persistence/ACK boundaries cần được chủ interface duyệt. Library ACK roundtrip chưa exercise chuỗi này. |
| `TC-G2-S33-REC-02` | **BLOCKED**. Chưa có agreed boot/clock/replay/fallback fixture và product seam. | D-06 và DEP-03/07/08 mở. Topic Alignment L474–475 giữ spool/receipt mapping pending. ReplayGuard và harness arithmetic không cover expiry/restart/desired–actual recovery của hệ thống. |
| `test_core_api_commands` | **Excluded**. QA-owned nhưng call/double lệch signature ở baseline. | `core_api.py:273–279` truyền `wait_for_ack`; `test_core_api_commands.py:60–75` fake hiện không nhận. Historical patch chỉ chạm file này, SHA-256 `53d1f2ef518e08d58fdae7b2675563ee452705f43ebcb9e5a09bdd39925db3f0`, `git apply --check` exit 0. Đề xuất reuse trong task riêng với exact write allowlist `tests/test_core_api_commands.py`. Chưa apply hoặc chạy suite. |
| `test_telemetry_semantics`, full discovery | **Excluded**. Có mixed baseline blockers. | QA telemetry import Mock Cloud ở L52–54, `mock_cloud_service.py:34` phụ thuộc `app.db`. Historical mixed-worktree PASS không áp dụng vào clean baseline. ML pytest files trong default unittest tree và clean CI Paho gap cần owner. |
| Firmware/Safety, W5 DB/worker, live, load, HIL | **Outside authorized targeted QA scope**, Physical HIL **BLOCKED**. | Firmware/W5 Developer-owned test suites hoặc cần hardware/isolated broker/DB approvals. Giữ formal LOAD/LOSS/REC-01 và physical dispositions của ATP. |

Không thay product seam bằng fake mới để đánh dấu CTL-02/REC-02 PASS. Nếu TL giao SIL implementation, write scope đề xuất chỉ `tests/qa/scrum33/test_sil_command_trace.py` và `tests/qa/scrum33/test_sil_recovery_trace.py` sau khi có product seam và fixture oracle. Giữ Developer modules read-only.

## 3. Historical reuse và RPT-01

- SCRUM-22 remote `46003610320` và QA W5 harness run có historical evidence phạm vi riêng. WP-05 chạy lại selected assertions trên baseline hiện tại và ghi method IDs mới. Không nâng partial evidence thành formal requirement acceptance. [SCRUM-22 run summary](Remote_CI_Verification_AUTO_G1_017B_v0.1.md) · [WP-04 report](SCRUM-33_QA_Test_Harness_Report.md)
- **RPT-01 hiện giữ PASS trong scoped document review của WP-04**, 6/6 checks, exit 0. Sáu input SHA-256 trong structured evidence còn khớp ở lượt này. Không rerun; trạng thái NOT RUN trong design workbook là pre-execution disposition. Formal/G2 approval vẫn chưa được xác lập. Historical RPT-01 actual (External evidence: 20261206T091054278Z/rpt-01.json)

## 4. Integration considerations và WP-06 readiness

| ID | Quan sát và disposition đề xuất |
| --- | --- |
| HAR-01 pacing overrun | `harness.py:38–65` giữ absolute deadlines, slot trễ có thể được trả ngay và tạo catch-up burst khi tích hợp sender. Unit run verify observed deadlines, chưa chứng minh sustainable paced rate. D-04 cần quyết định skip/reschedule/catch-up, record planned vs actual pacing, resource clocks và backpressure. |
| HAR-02 loss/integrity separation | `harness.py:82–143` dùng missing expected ID fraction. Present ID có payload sai tăng integrity finding riêng; zero loss không chứng minh exact payload/state. Case `test_zero_loss_does_not_hide_payload_mismatch` chạy PASS. D-05/D-06 cần hai dispositions, DLQ/late rules, known exclusions và product row/state keys. |
| HAR-03 CI discovery | `tools/run_ci_tests.py:104–109` default discover `tests/test_*.py`. `tests/qa/` và `tests/qa/scrum33/` không có package marker. WP-04/05 dùng explicit invocation. Chưa xác minh hoặc thay đổi default CI discovery; nếu cần gate thì yêu cầu explicit shared-scope authorization và verify inclusion/exclusion, giữ characterization policy. |

**WP-06 readiness.** Design offline data/evidence reconciliation và oracle review có thể tiếp tục. **Execution tích hợp synthetic vẫn BLOCKED** khi chưa duyệt D-04/05/06, canonical identity/payload và durable observations, isolated broker/DB and state reset/configuration, HAR-01 policy. Implement hoặc run load chỉ khi có task riêng. Physical HIL và Gate G2 acceptance vẫn ở scope chờ prerequisites.

WP-05 chỉ thêm report và run evidence. Không sửa source/test code, CI/dependencies hoặc historical artifacts. Không chạy benchmark, integration, deploy, hardware, stage, commit hay push.
