# SCRUM-33 — Final QA Report & Handoff v1.0

Ngày 06/12/2026 (Asia/Bangkok). Branch `test/SCRUM-33-qa-only`, baseline `332e60c0d2b7b6de2cf3db7bc821bc36bf41549f`.

## 1. Executive Summary

**QA handoff sẵn sàng để Team Lead review. Formal SCRUM-33 execution và Gate G2 acceptance chưa xác lập.** Trong 8 case của SCRUM-33, **RPT-01 PASS cho scoped document review**, **7 case BLOCKED**. Targeted Software evidence hiện có gồm **134 method IDs duy nhất** (123 PASS, 11 characterization SKIPPED), **144 method executions** và **536 PASS subtest events**. Không có FAIL/ERROR hoặc discovery/loader errors trong ba run targeted đã đối chiếu. Các diagnostic probes độc lập xác nhận HAR-04/05/06, nên kết quả unit xanh chưa đủ để đưa harness vào integrated loss/reconciliation verdict.

Mức coverage hoàn thành gồm traceability, test design và offline QA checks. Thiếu approved AC/matrix, canonical runtime mapping, controlled isolated integration và hardware/lab. Không có run product load, deployment hoặc physical HIL mới ở các evidence runs này.

## 2. Scope, baseline và deliverables

WP-08 đối soát WP-01–06 và historical investigations bằng local source, reviewed summaries và raw JSON/logs. Không chạy lại tests. Git HEAD và index giữ nguyên, tracked diff rỗng. Ba run hiện hành cùng trỏ HEAD nêu trên nhưng có QA files local chưa commit; hashes theo run ghi đúng input snapshot. Không lập thêm kết quả cho WP nào thiếu evidence.

| Work package | Deliverable và disposition |
| --- | --- |
| WP-01 | [Requirement Analysis & Gap Assessment](SCRUM-33_Requirement_Analysis_and_Gap_Assessment.md). Trace scope, authority và measurement gaps. Jira SCRUM-33 issued AC và signed matrix chưa có. |
| WP-02 | RTM G2 v0.1 (historical local-only, `RTM_G2_SCRUM-33_v0.1.xlsx`). Working reference: [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx). 15 trace rows, 8 provisional IDs. Workbook historical giữ nguyên. |
| WP-03 | [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx), [ATP G2 v0.1](ATP_GATE_G2_SCRUM-33_v0.1.md), [Test Case Design G2 v0.1](Test_Case_Design_G2_SCRUM-33_v0.1.xlsx). Tách scope applicability, status, dependency và decision. Giữ 5 formal designs, 2 SIL characterization designs và 1 document review. |
| WP-04 | [Harness report](SCRUM-33_QA_Test_Harness_Report.md). Offline fixture/pacing/reconcile/evidence helper đã implement, unit suite và RPT-01 đã execute. |
| WP-05 | [Software & SIL report](SCRUM-33_Software_and_SIL_Verification_Report.md). Targeted Software execute. CTL-02/REC-02 không đủ prerequisites nên BLOCKED. |
| WP-06 | [Load & Data Integrity report](SCRUM-33_Ingestion_Load_and_Data_Integrity_Report.md). Offline integrity test delta đã execute. HAR-04–06 xác nhận bằng probes riêng, giữ implementation chưa sửa. |
| WP-08 | Report này và [ATP G2 Execution Matrix v0.1](ATP_G2_SCRUM-33_Execution_Matrix_v0.1.xlsx). Ghi actual dispositions, bảo toàn design/historical workbooks. |

## 3. Evidence integrity và execution reconciliation

**Controlled evidence access.** External evidence locators identify artifacts by run ID and filename. Access is pending approval. RPT-01 PASS applies to the original WP-04 review snapshot. Publication copies have separate SHA-256 hashes.

| Run | Method executions | Subtest events | Evidence scope |
| --- | --- | --- | --- |
| WP-04 `20261206T091054278Z` | 10 PASS | 6 PASS | Deterministic harness suite. RPT-01 6/6 checks PASS là review riêng. Unit (External evidence: 20261206T091054278Z/test_results.json) · RPT-01 (External evidence: 20261206T091054278Z/rpt-01.json) |
| WP-05 `20261206T092148945Z` | 118 PASS, 11 SKIPPED | 527 PASS | Targeted protocol/read/schema/harness. Harness 10 methods chạy lại. Không execute CTL-02/REC-02. Unit (External evidence: 20261206T092148945Z/test_results.json) · Coverage (External evidence: 20261206T092148945Z/coverage-executed.json) |
| WP-06 `20261206T095235419Z` | 5 PASS | 3 PASS | New offline exact-set/loss/cutoff checks. 7 fixture observations và 3 HAR probes nằm ngoài method totals. Unit (External evidence: 20261206T095235419Z/test_results.json) · Fixtures (External evidence: 20261206T095235419Z/fixture-results.json) · Probes (External evidence: 20261206T095235419Z/diagnostic-observations.json) |
| Tổng execution events | **133 PASS + 11 SKIPPED = 144** | **536 PASS** | Ba unit runs exit 0. Không cộng RPT checks, diagnostics hoặc historical runs. |
| Đối soát duy nhất | **123 PASS + 11 SKIPPED = 134 method IDs** | **518 distinct (parent method ID, subtest ID) labels** | Loại 10 repeated method IDs. Giữ event counts riêng do 6 subtest events lặp giữa WP-04/WP-05 và 12 repeated labels nội bộ WP-05. |

**Evidence audit.** Đọc được 13 JSON files trong ba run directories, đối soát 23 run-file hashes, 7 changed-file entries, 16 input-file entries và 6 RPT source hashes. Không thấy missing/mismatched artifacts trong ba provenance inventories. Kiểm đúng SHA/branch, counts, unique method IDs trong từng run, WP-05 selected IDs/coverage equality, structured outcomes và raw unittest totals/exit. Đối soát 7 WP-06 fixture expected/observed objects. `software-sil.zip` có CRC hợp lệ và 8 file members khớp run directory WP-05, tính như bản sao lưu chứ không thêm run. WP-04 provenance (External evidence: 20261206T091054278Z/provenance.json) · WP-05 provenance (External evidence: 20261206T092148945Z/provenance.json) · WP-06 provenance (External evidence: 20261206T095235419Z/provenance.json)

**Material limitation về counting.** 12 label repeats WP-05 thuộc năm methods normalized schema: Lighting/LED `test_metric_shape_and_quality` (2+2), `test_actions` (4), `test_approval_policy_shape` (1), `test_status_and_clock` (3). Các events giữ đầy đủ. Distinct labels không cho biết có bao nhiêu unique assertions/inputs phía sau nhãn trùng. Giữ riêng counts methods, subtests và characterization. 11 SKIPPED thuộc default policy, không tính PASS.

**Historical evidence, tách khỏi totals.** SCRUM-22 remote `46003610320` ở `1b0feaa75d9c48fa5a16f4a22a66463e7c602fea` có 233 PASS, 25 SKIPPED, 678 subtests guarded scope và 28 formal cases NOT RUN. Mixed post-merge snapshot có 257 QA PASS/25 SKIPPED và ML hai HTTP 422. W5-DE native synthetic 10.000/10.000 trong 7,942 s ở profile batch khác. MQTT historical 262 ms đo simulator command→cloud result. Các reports/summary này là evidence tham chiếu theo snapshot gốc; raw SCRUM-22 được dẫn ở summary chỉ có nếu reviewer được cấp access. Chúng không nâng current throughput, latency, loss, physical hay gate verdict. [SCRUM-22 CI summary](Remote_CI_Verification_AUTO_G1_017B_v0.1.md) · Post-merge resolution (Historical local artifact: `Post_Merge_CI_Regression_Resolution_Report.md`) · [W5-DE evidence](../w5/de/TEST_REPORT.md) · [MQTT E2E record](../test_reports/MQTT5_E2E_REPORT.md)

## 4. Requirement coverage và case disposition

RTM v0.2 có **15 trace rows trên 21 mã nguồn** gồm SCRUM-33 và RFP IDs. Trace rows map candidate sources; chưa phải danh sách contractual coverage đã approve. TR-07/08/10/15 giữ reference-only và N/A cho execution trong scope này; TR-13 là G1 carry-forward physical, BLOCKED. Giữ ranh giới DoD 200 msg/s, PO >500 msg/s, Annex D scale/burst khác nhau. Control <1.5 s, application ACK và verified-state p95 ở AT 02 có điểm đo khác nhau, còn loss Sprint <0.1% không đồng nghĩa AT 03 completeness hoặc AT 09 reconciliation.

| Case | Current status | Actual và coverage boundary |
| --- | --- | --- |
| CTL-01 | **BLOCKED** | Không có physical UI→driver output. Helper/API read evidence một phần cho trace stages, giữ separate ACK/telemetry/electrical feedback. |
| CTL-02 | **BLOCKED** | Targeted helper correlation/ACK/replay PASS trong Software. SIL case chưa chạy, thiếu isolated product routing/state seam và D-02. |
| THM-01 | **BLOCKED** | Safety host logic và firmware mô phỏng là inputs thiết kế. Chưa có approved thermal trip, sensor calibration và measured derate/cutoff. |
| LOAD-01 | **BLOCKED** | Harness fake-clock pacing verified. Không có product run ở 200 hay >500 profile approved. |
| LOSS-01 | **BLOCKED** | Fixture arithmetic đúng dưới, bằng và trên strict 0.1%. HAR-04/06 có thể gây false matched record; actual product loss chưa đo. |
| REC-01 | **BLOCKED** | In-memory exact set/payload checks verified. Chưa có run-scoped durable broker/DB state và actual business reconciliation. |
| REC-02 | **BLOCKED** | Replay helper coverage một phần. Chưa chạy SIL case do thiếu stable policy/clock/boot fixture và product seam. |
| RPT-01 | **PASS** | 6/6 scoped document checks theo D-07, exit 0. Chỉ review snapshot, IDs, scope/status, missing approvals và evidence provenance. |

**Distinction.** Implemented nghĩa code/fixture có trong worktree. Executed nghĩa có actual runner/evidence trên revision và source hashes đã ghi. Verified ở đây giới hạn cho targeted Software/harness assertions và document review. Requirement acceptance là quyết định theo approved oracle, scope và evidence đúng cấp. 5 formal designs và 2 SIL characterization cases vẫn BLOCKED. Không có formal case PASS hoặc Gate G2 sign-off.

## 5. Developer defects, dependency và decision register

| Finding / owner dự kiến | Evidence, impact và handoff |
| --- | --- |
| Backend/IoT/TL · canonical control route | `src/staging_api/dispatcher.py:21–46` publish `/command`, `src/edge_gateway_bridge/bridge.py:185–190` subscribe `cmd`. Firmware IDF `pccom_network.c:234–255` còn reserved command path. Confirm selected runtime profile, authorization/expiry and ACK evidence before CTL execution. |
| Backend · Mock Cloud namespace và persistence | `src/backend/mock_cloud_service.py:34` import `app.db`, root `app/` thuộc ML. Historical loader error. Duyệt package/entry points và stable QA seam. QA không nhận sửa production imports. |
| TL/DevOps và MQTT runtime owner · dependency/shared CI | `requirements-dev.txt:1` kéo root manifest thiếu Paho trên clean baseline. Hai ML pytest modules vẫn nằm trong unittest tree. Full discovery/CI recovery cần shared approval. Existing venv package không chứng minh fresh CI. |
| ML/SCRUM-32 owner · payload/lifecycle/model packaging | Historical pytest 2 HTTP 422 với test input legacy. Root model/threshold và Dockerfile chưa có, artifact versions lệch runtime pin, health có thể degraded. Handoff riêng cho Developer, ngoài SCRUM-33 acceptance. ML audit (Historical local artifact: `ML_Contract_and_Model_Readiness_Audit.md`) |
| FE/TL · Web image delivery | `deploy/staging/Dockerfile.web:3–7` cần build inputs gồm package lock vắng ở baseline. Web→driver topology cần reproducible snapshot. |
| QA · MQTT fake signature | `tests/test_core_api_commands.py:67` chưa nhận `wait_for_ack`, caller ở `src/backend/core_api.py:273–279`. Patch backup QA-specific kiểm apply được và chưa áp dụng. Review trong task riêng trước khi mở targeted command suite. QA-only reconciliation (Historical local artifact: `QA_Scope_Reconciliation_Report.md`) |

| Open decision | Owner cần quyết định / impact |
| --- | --- |
| D-01 · missing issued inputs | PO/PCCOM/TL cung cấp Jira AC có revision, issued agreement/addenda, approved matrix and scope. |
| D-02 · command and timing | Backend/IoT/QA chốt canonical route, command/ACK state mapping, t0/t1, valid/no-feedback treatment, clock uncertainty và statistic. |
| D-03 · thermal oracle | IoT/Safety/PO chốt site/driver limit, >85/≥85/>90°C conflict, stimulus, measured derate/cutoff boundaries. |
| D-04 · workload/pacing | Data/TL/PO chốt 200/>500/Annex D profile assignment, offered vs durable rate, burst, payload/resource mix và HAR-01 policy. |
| D-05 · loss window và validity | Data/QA/PO chốt expected valid unique set, denominator/exclusions, cutoff/drain, late/DLQ và held-out windows. |
| D-06 · recovery and data identity | Data/Backend/IoT chốt key/routing, payload/state, timebase, boot/replay policy, reset/seed và durable observations. |
| D-07 · scoped report oracle | Scoped check available, đã dùng cho RPT-01. Giữ decision scope documentation, không mở rộng sang formal acceptance. |
| D-08 · G2 scope/authorization | PO/TL/PCCOM chốt nội bộ week 6 vs RFP week 8, dossier boundaries, approved display/fallback, rollback và protected observation. |

DEP-01…08 kế thừa SCRUM-22 cho issued inputs, signed architecture/interfaces, hardware/limits, alarm, player, security, schema và environment/evidence. SCRUM-33:BLK-01…04 giữ theo RTM G2, không là aliases của AUTO-G1 labels.

## 6. HAR register và ownership

| ID | Disposition / owner | Điều kiện trước integration |
| --- | --- | --- |
| HAR-01 | QA pacing behavior intended trên fake clock; overrun có thể catch up khi nối sender. | Data/TL duyệt late/drop/reschedule/burst policy trước paced run. Report actual offered timestamps. |
| HAR-02 | QA loss/integrity separation intended. Present ID có payload sai vẫn có thể loss=0. | Hai verdict riêng và independent expected DB state/payload. |
| HAR-03 | QA suite targeted, default CI discover không đổi; chưa xác minh inclusion trên clean CI. | TL/DevOps phê duyệt explicit gate nếu cần. Giữ characterization policy. |
| HAR-04 | **Confirmed QA-owned harness causality gap. Fix deferred.** Same-key commit trong window nhưng trước offer được matched. | QA giữ earliest eligible offer và classify pre-offer sau oracle review. Chốt run namespace/reset và clock. Regression phải chứng minh prior rows không được promote thành current delivery evidence. |
| HAR-05 | **Confirmed QA-owned evidence publication defect. Fix deferred.** Interrupted exclusive write để lại JSON dở và retry bị chặn. | QA bổ sung atomic no-clobber publish cùng filesystem, failure injection test và evidence storage controls được duyệt. |
| HAR-06 | **Confirmed QA-owned validation gap. Fix deferred.** Truthy string, NaN timestamp và empty key có thể vào matched set. | QA validate typed boundary/adapter theo agreed canonical keys, finite timestamps và valid flag. Data/Backend cung cấp runtime semantics. |
| HAR-07 | QA coverage delta đã thực thi, 5 methods PASS ở WP-06. HAR-04–06 mới có diagnostics. | Thêm regression specific sau fix/oracle approval; không biến observed defect thành accepted behavior. |

Đề xuất exact QA write scope ở lượt riêng cho HAR-04–06 là `tools/qa/scrum33/harness.py`, `tools/qa/scrum33/evidence.py` và `tests/qa/scrum33/test_integrity_scenarios.py`, trong giới hạn approved causality, validation và atomicity. Sau fix cần targeted independent re-verification và evidence riêng. Không sửa semantics trong WP-08. WP-06 probe evidence (External evidence: 20261206T095235419Z/diagnostic-observations.json)

## 7. Hardware limitations, residual risks và remaining validation

- **Physical HIL và thermal BLOCKED.** AGENTS.md §14 xác định procurement/lab đang planning. Cần approved driver/site/firmware, protection independent, real sensors, calibrated instruments, uncertainty, safety sign-off và required authorization. RFP §9 L228 yêu cầu phân biệt application ACK, electrical feedback và measured light/image.
- **Risk cao về false delivery/state verdict.** Khi không có approved per-ID clocks, provenance, isolated reset và durable state, stale rows hoặc wrong payload có thể làm sai loss/safe state. Chặn integrated load/reconciliation verdict cho đến khi có HAR-04/06 controls và independent oracle.
- **Risk cao về evidence completeness.** HAR-05 cho thấy final JSON dở có thể tồn tại khi ghi lỗi. Unit summaries và/archive byte hashes hỗ trợ current integrity check, nhưng cần atomic writer và shared evidence retention trước handoff formal.
- **Risk về CI và maintainability.** Targeted result giữ đúng phạm vi. Full CI chưa verified trên current QA-only snapshot. Shared dependency, ML suite và Backend import thuộc owner-specific fix, QA không sửa để tạo verdict xanh.
- **Execution sequence cần xác nhận.** Chốt D-01/02/04–06 và as-built environment. Sửa và verify QA HAR gaps. Xác minh phần Software/SIL trên isolated fixtures. Sau đó chạy approved synthetic-load/reconciliation with clean broker/DB, independent offered/committed/state lookups và raw signed-off evidence. Physical controls/thermal/lab và G2 approval giữ scope riêng.

## 8. QA recommendation và Team Lead decision points

**Chấp nhận hồ sơ QA cho handoff review. Giữ 7 case BLOCKED và RPT-01 PASS chỉ ở document review.** Team Lead cần xác nhận owner/priority cho Backend/IoT route/import, FE build inputs, ML and shared CI; ký scope QA hardening HAR-04–06; phối hợp PO/Data đóng D-01–D-06 và D-08; duyệt isolated environment, evidence retention và prerequisite hardware/lab. Ghi action/owner/due date vào blocker register khi có quyết định. Formal Gate G2 decision thuộc thẩm quyền dự án/Purchaser.

## 9. Proposed Final Staging Manifest

Index trống, tracked diff rỗng ở final review. Những paths dưới đây là **đề xuất** để TL/QA duyệt. Jira/hardware acceptance và git staging không nằm trong WP-08.

- **QA source/tests (4 exact paths).** `tools/qa/scrum33/harness.py`, `tools/qa/scrum33/evidence.py`, `tests/qa/scrum33/test_harness.py`, `tests/qa/scrum33/test_integrity_scenarios.py`. Không có production, Developer tests, shared dependencies/CI edits.
- **QA documentation (9 exact paths dưới `docs/qa/`).** `SCRUM-33_Requirement_Analysis_and_Gap_Assessment.md`, `RTM_G2_SCRUM-33_v0.2.xlsx`, `ATP_GATE_G2_SCRUM-33_v0.1.md`, `Test_Case_Design_G2_SCRUM-33_v0.1.xlsx`, `SCRUM-33_QA_Test_Harness_Report.md`, `SCRUM-33_Software_and_SIL_Verification_Report.md`, `SCRUM-33_Ingestion_Load_and_Data_Integrity_Report.md`, `SCRUM-33_Final_QA_Report_v1.0.md`, `ATP_G2_SCRUM-33_Execution_Matrix_v0.1.xlsx`. RTM v0.2 là working reference. RTM v0.1 giữ local để truy vết lịch sử.
- **Raw evidence, handoff riêng.** 26 files trong ba exact run dirs `docs/qa/evidence/SCRUM-33/harness/20261206T091054278Z/`, `software-sil/20261206T092148945Z/`, `data-integrity/20261206T095235419Z/` dưới cùng evidence root. Các `provenance.json` và nội dung inventory là approved-candidate evidence set, controlled evidence access đang chờ TL phê duyệt. Giữ `software-sil.zip` ở local như duplicate archive, không cộng vào evidence run set.
- **Local-only / historical handoff.** `AGENTS.md`, hai RFP, `.venv`, historical workbooks tracked, old run/backup dirs và archives giữ theo current local policy. Các local investigation/preparation reports `ML_Contract_and_Model_Readiness_Audit.md`, `Post_Merge_CI_Regression_Resolution_Report.md`, `QA_Scope_Reconciliation_Report.md`, `SCRUM-33_Baseline_and_Worktree_Initialization_Report.md` và `SCRUM-33_Workspace_Preparation_Report.md` là references lịch sử, ngoài proposed source/documentation bundle. Khi gửi bundle cho reviewer, cung cấp approved access tới những referenced historical artifacts hoặc annotate locators external to bundle.

Final review chỉ tạo hai deliverables WP-08, đối chiếu evidence và design/status linkage. Không sửa inputs, rerun tests, stage, commit hoặc push.
