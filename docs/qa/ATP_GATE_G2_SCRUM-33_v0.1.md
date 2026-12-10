# ATP Gate G2 — SCRUM-33 v0.1

Ngày 06/12/2026 (Asia/Bangkok). **DRAFT — WP-03 design, approval PENDING.** Branch `test/SCRUM-33-qa-only`, baseline `332e60c0d2b7b6de2cf3db7bc821bc36bf41549f`. Revision v0.1 thiết kế delta cho SCRUM-33. Formal execution chưa bắt đầu. Review tài liệu QA độc lập đã có prerequisites cho phạm vi hẹp, trạng thái NOT RUN.

## 1. Scope và authority

Dùng [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx) cho traceability/decision/blocker và [Test Case Design G2 v0.1](Test_Case_Design_G2_SCRUM-33_v0.1.xlsx) sheet **Test Cases** cho procedure design theo ID. [WP-01](SCRUM-33_Requirement_Analysis_and_Gap_Assessment.md) cung cấp authority analysis và findings. Tái sử dụng [G1 ATP](ATP_GATE_G1_v0.2.md) §§8–14,18 và G1 Test Case Design/RTM qua ID đã link, không sao chép lại formal cases cũ. Các revised links nằm trong Working RTM v0.2; v0.1 được giữ nguyên làm historical baseline.

Thứ tự normative từ AGENTS.md §3. English RFP §8 L205–207 yêu cầu issued criterion và approved matrix, §9 L226–246 tách evidence và quy trình acceptance. RFP L212–215 và Annex D L585–598 chứa proposed criteria. DoD Sprint 3 L48 là criterion cấp Sprint. PO dossier `docs/specifications/GATE_G1_ACCEPTANCE_AND_LAB_BOM_W5.md:44–51` là candidate SLA nội bộ. Jira SCRUM-33 AC có revision, issued addenda và signed interface matrix chưa có trong baseline local. Owner chốt trước formal execution/acceptance. Giữ reference-only TR-07/08/10/15 và full G2 display/rollback scope ngoài execution bundle hiện tại.

## 2. Test strategy và execution matrix

**Formal acceptance design.** Design case mô tả protocol và expected boundaries; cần approved oracle, prereq và execution authorization trước khi lập verdict. Physical HIL chỉ có prerequisite checklist, evidence requirements và status BLOCKED. Gate G2 formal decision thuộc authority project/purchaser.

**Independent QA checks.** Hai SIL cases là characterization của observed behavior theo fixed baseline/fixtures. Report deviations và known limits; results không đổi requirement acceptance hoặc characterization policy hiện hành. Một case Software review chỉ xác minh hồ sơ và traceability. Scope limit và current status ghi ở từng dòng.

| Case ID | Scope / level | Oracle gate và trạng thái |
| --- | --- | --- |
| TC-G2-S33-CTL-01 | Formal · Physical HIL · UI→driver/output | D-01/D-02, signed path, real driver/lab/instruments. **BLOCKED**. |
| TC-G2-S33-CTL-02 | Independent characterization · SIL · application ACK/state | D-01/D-02, approved isolated fixture và stable routing/ACK seam. **BLOCKED**. Formal AT 02 ACK execution vẫn cần plan riêng. |
| TC-G2-S33-THM-01 | Formal · Physical HIL · thermal protection | D-01/D-03, approved thermal profile, hardware and calibrated instrumentation. **BLOCKED**. |
| TC-G2-S33-LOAD-01 | Formal · Synthetic Load · ingestion | D-01/D-04, approved paced profile và isolated writer/topology. **BLOCKED**. |
| TC-G2-S33-LOSS-01 | Formal · Synthetic Load · packet/data loss | D-04/D-05, denominator, cutoff và expected fixture outcomes. **BLOCKED**. |
| TC-G2-S33-REC-01 | Formal · Synthetic Load · exact-set/payload reconciliation | D-05/D-06, approved keys/state and durable deadline. **BLOCKED**. |
| TC-G2-S33-REC-02 | Independent characterization · SIL · offline/reconnect | D-01/D-06, isolated clock/boot/policy fixture. **BLOCKED**. Formal AT 05/11 không được đóng bằng kết quả SIL. |
| TC-G2-S33-RPT-01 | Independent QA review · Software documentation | D-07 cho scoped review; D-08 mở cho formal G2; inputs review local có sẵn. **NOT RUN**. |

Giữ G1 carry-forward `TC-G1-LGT-07-002` và `TC-G1-LGT-07-003` tại RTM Coverage Delta `CARRY-01`. `CTX-01` duy trì liên kết G1 display cases để owner đối soát, không mở rộng Sprint scope. N/A tại RTM scope reference-only có nghĩa không được giao execution trong ATP này. Nếu các physical scope đó được giao ở lượt khác, áp dụng hardware BLOCKED cho đến khi prerequisites khả dụng.

## 3. Entry, execution gates và role

1. **Freeze scope.** QA xác nhận baseline SHA, changed-file hashes và intended trace/case IDs. PO/TL cung cấp issued revision, scope and oracle disposition. Không duyệt oracle thay owner.
2. **Kiểm isolation và fixture.** TL/DevOps và Data confirm offline/synthetic topology, seed state, clocks, routes, role/profile, provenance và snapshot cutoffs. Chỉ dùng QA-owned fixtures/tools khi authorized. Không chạm Developer code/tests, dependencies hoặc CI để làm test pass.
3. **Physical checklist.** IoT/Safety và chủ lab xác nhận hardware, driver, sensors, rated operating envelope, power and protection independence, safe lab readiness, authorized plan và calibrated independent output. Lượt WP-03 không có thiết bị hoặc authorization thực thi. Giữ BLOCKED và chỉ review checklist/metadata.
4. **Run decision.** Với từng case, qa record owner, approvals, boundary, relevant blockers, artifact storage và reviewer. Báo BLOCKED khi bất kỳ prerequisite thiết yếu còn thiếu; tiếp tục independent checks được giao khi đủ scope. NOT RUN dùng cho case đủ prerequisites nhưng chưa chạy; không tạo kết quả dự đoán.

Namespacing dùng `DEP-xx` nguyên ID từ [G1 Dependency Register](QA_Dependency_Register_v0.1.md), `SCRUM-33:BLK-xx` chỉ thuộc [RTM G2 v0.2](RTM_G2_SCRUM-33_v0.2.xlsx), `D-xx` là decision register của RTM này. `AUTO-G1-xxx` là lịch sử SCRUM-22, không phải alias của blocker mới. QA điều phối documentation, TL/DevOps nhập môi trường, IoT/Safety nhập lab/site profile, Backend/Data nhập contract/writer và PO/Purchaser chốt criteria, sign-off.

## 4. Boundaries và disposition

- **Control.** Ghi t0 nguồn command/UI, API acceptance, broker PUBACK, application ACK/result, reported state, t1 independent electrical/optical output khi thực sự đo. Ghép command_id/correlation_id theo từng asset và group outcome. SLA <1.5 s, proposed AT 02 ACK ≥99%/500 trong 5 s, p95 verified ≤10 s và Annex D p95 API ≤2 s đều có endpoint/statistic khác. Approved workload, no-feedback treatment và synchronized clocks chờ D-02.
- **Thermal.** Tách threshold crossing của reference instrument và measured derate/cutoff; chọn profile/uncertainty/hysteresis theo approved site safety. PO <3 s và các trip proposals >85°C, ≥85°C, >90°C được giữ riêng để chốt D-03. Không có procedure chạy vật lý trong ATP này.
- **Load/loss.** Chốt D-04 trước pacing. Không trộn 200 msg/s DoD, >500 msg/s PO hoặc Annex D ≈168 steady + 5× burst và concurrency. Ghi actual load per stage, warmup, steady, drain/cutoff và clocks. Mỗi ID được trace từ valid unique offered manifest đến durable row. Ghi duplicates/conflicts, DLQ/rejected, late/in-flight và missing rõ ràng. Candidate strict <0.1% chỉ xét khi nonzero denominator/approved cutoffs có đủ evidence. AT 03 ≥99%/30 ngày và AT 09 reconcile ≤24h giữ window riêng.
- **Recovery.** D-05/D-06 chốt canonical per-ID key, clock/replay epoch, expected payload/state và deadline. So independently defined expected/observed sets, content, terminal state và DLQ. Receipt count chỉ là một evidence point. SIL không chứng minh real WAN outage, protection, electrical feedback hay safe resumption.
- **Historical evidence.** SCRUM-22 automation và W5-DE synthetic run giữ scope/revision cũ. Không tính characterization hoặc synthetic evidence thành physical acceptance. Existing G1 formal cases vẫn NOT RUN theo historical records.

## 5. Evidence, defects và exit

Evidence ở run directory mới thuộc approved QA evidence root khi WP-04 được phép. Run manifest ghi exact command, exit, UTC time window, SHA/hashes, environment, versioned fixture/oracle, procedure, stage, dispositions, reviewer, exclusions và evidence locators. Per-case expected/actual ghi qua case ID trong execution artifact được giao. Giữ raw failed/skipped events, log và structured results riêng. Đính kèm expected vs observed ID contents, counters/state, timing series và uncertainty khi yêu cầu. Không ghi credentials/sensitive configuration. Chỉ dùng historical artifact references cho các test đã thực thi trên snapshot gốc.

Phản ánh FAIL, ERROR, SKIPPED, BLOCKED, NOT RUN hoặc N/A theo evidence và scope. Ghi defect bằng case/trace, actual vs oracle hoặc observed-vs-expected, source/owner và impact; tránh bỏ testcase hoặc yếu assertion để đổi verdict. Preparation completeness và formal execution/requirement acceptance là các checkpoints độc lập. **Exit WP-03** là 8 case designs traceable, D/DEP/BLK links consistent, hardware cases BLOCKED, không còn unmapped case IDs. **Exit approval/execution sau này** cần đủ signed data, prerequisites, approved scopes và evidence. Cập nhật unresolved blockers vào Final QA Report.

## 6. Proposed WP-04 scope

Bắt đầu với review độc lập `TC-G2-S33-RPT-01` khi được giao. Sau khi chốt D-02/D-06 và isolation, cho phép targeted QA-owned SIL fixtures/runner cho `TC-G2-S33-CTL-02` và `TC-G2-S33-REC-02`; giữ observation-only. Nếu D-04/05/06 và isolated broker/DB prerequisites được duyệt thì đề xuất một controlled paced workload, per-ID loss/reconciliation và evidence manifest cho ba synthetic designs. Giữ HIL/thermal và formal Gate acceptance ngoài WP-04 khi chưa đủ authority/hardware. Không quyết định đổi test harness, dependencies hoặc CI trong WP-03.
