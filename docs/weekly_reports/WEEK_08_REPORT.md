# BÁO CÁO TIẾN ĐỘ HỌC KỲ DOANH NGHIỆP - TUẦN 08
## GIAI ĐOẠN: KẾT THÚC SPRINT 4 — RELEASE FREEZE, TÍCH HỢP TOÀN DIỆN & SẴN SÀNG OBSERVATION 30 NGÀY

---

### THÔNG TIN CHUNG HỌC PHẦN & DỰ ÁN
- **Cơ sở đào tạo:** Trường Đại học Giao thông Vận tải TP.HCM (UTH) — Khoa Công nghệ Thông tin
- **Học phần:** Đồ án Học kỳ Doanh nghiệp (Enterprise Semester Capstone)
- **Doanh nghiệp đồng hành & Thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)
- **Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH
- **Đề tài:** Intelligent Lighting and Outdoor LED Display Monitoring and Control (Hệ thống giám sát và điều khiển chiếu sáng thông minh & màn hình LED ngoài trời)
- **Giai đoạn:** Tuần 08 (Kết thúc Sprint 4, từ 17/12/2026 đến 23/12/2026; tổng hợp đến 19/12/2026)
- **Cột mốc hoàn thành:** **Sprint 4 Integrated System & Release Freeze** (Hoàn tất luồng duyệt nội dung LED đa tầng & Emergency 2FA, giao diện React đầy đủ, Firmware LED Driver DALI/PWM + cảm biến Adaptive Lighting, diễn tập Backup/Rollback và bộ công cụ Observation 30 ngày)
- **Jira Cloud:** `https://hockidoanhnghiep.atlassian.net` (Project Key: `SCRUM`, Sprint 4 ID: `37`)
- **GitHub Repository:** `https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control`

---

## 1. TỔNG KẾT TIẾN ĐỘ TUẦN 08 (KẾT THÚC SPRINT 4)

Trong Tuần 08, nhóm đã hợp nhất thành công **6 Pull Requests (`PR #31` đến `PR #36`)** cùng nhánh **`Developer-1`** vào nhánh chính `main` với **0 xung đột**:
- **Giao diện Web Operations Console (`SCRUM-51`, `SCRUM-61`, PR #31):** Đinh Nguyễn Công Bắc đã hoàn thiện đầy đủ UI quản lý nội dung LED (`Led.tsx`, `LedDetail.tsx`, `LedForm.tsx`, `LedPreview.tsx`, `ledContent.ts`), phát khẩn cấp (`Emergency.tsx`, `EmergencyBanner.tsx`), chẩn đoán (`Diagnostics.tsx`) và đồng bộ `api.ts`.
- **Release Freeze, Disaster Recovery & Monitoring (`SCRUM-56`, PR #32):** Trần Nhật Hào đã đóng băng phiên bản Staging (`Release-Freeze-Manifest.json`, `compose.freeze.yml`), diễn tập deploy/rollback/restore (`docs/week-08/evidence/`), sửa tương thích cAdvisor trên Docker Engine 29 và lập `Observation-30-Day-Plan.md`.
- **Energy Baseline & Observation 30 ngày (`SCRUM-59`, PR #33):** Lê Tiến Công đã xây dựng công cụ `tools/data/w8/` (`demo.py`, `observe.py`, `scheduled.sh`, `snapshot.sql`), dữ liệu chuẩn hóa năng lượng `AT 07` (`baseline_lighting.csv`, `baseline_led.csv`) và `tests/test_w8_de.py`.
- **E2E LED Workflow, Emergency 2FA & `SEC 04` Audit (`SCRUM-60`, PR #34):** Trần Hoài Nguyên Vỹ đã hoàn thiện gia cố toàn diện API Staging (`http_runtime.py`, `led_workflow.py`, `emergency.py`, `audit.py`, `controls_api.py`), tài liệu tích hợp Frontend (`W8_FE_INTEGRATION_NOTES_FOR_BAC.md`) và bộ kiểm thử E2E (`tests/test_w8_e2e_integration_and_audit.py` — 2.593 dòng).
- **Hồ sơ Quản trị Scrum Sprint 4 (`SCRUM-45`, `SCRUM-55`, PR #35):** Lê Hoàng Thanh đã hoàn tất Biên bản Sprint Planning 4, DoD Sprint 4, Review 4, Retrospective 4 và nhật ký Daily Scrum `07/12 – 18/12`.
- **Tích hợp Driver LED DALI / PWM 0-10V & NTC (`SCRUM-28, 38, 48, 58`, PR #36):** Nguyễn Tấn Vượng đã bổ sung đầy đủ lớp output driver (`arc_power_mapper`, `dali_bus_adapter`, `esp32_pwm_010v_output`, `pwm_fade_controller`), cảm biến nhiệt NTC, tài liệu triển khai và kiểm thử Python/C++.
- **Firmware ESP32 DIM Path & Demo Mapping (`SCRUM-47, 57`, nhánh `Developer-1`):** Bùi Mai Khánh Kiệt đã bổ sung luồng lệnh DIM, hardened reconnect, tinh chỉnh Hall/Reed polling và mapping `LGT_NODE_004` cho kịch bản Demo.

---

## 2. BẢNG TỔNG HỢP TIẾN ĐỘ & SẢN PHẨM BÀN GIAO (10 THÀNH VIÊN)

| STT | Thành viên | Vai trò Scrum | Task Jira W8 | Khối lượng hoàn thành trong Tuần 08 | Sản phẩm bàn giao (Deliverables) | Trạng thái |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: |
| 1 | **Trần Đình Trọng** | **Product Owner & Lead** | `SCRUM-54` | Kiểm tra trước/sau merge 6 PRs (`#31–#36`) & `Developer-1`; chạy 197 tests pass; tổng duyệt hồ sơ đóng Sprint 4 & lập Báo cáo Tuần 08. | `SPRINT_04_CLOSURE_AND_DEMO_REHEARSAL_W8.md`; Báo cáo Tuần 08; đồng bộ Jira/GitHub. | **HOÀN THÀNH** |
| 2 | **Lê Hoàng Thanh** | **Scrum Master** | `SCRUM-55`<br>*(PR #35)* | Hoàn tất Planning 4, DoD Sprint 4, Review 4, Retro 4 & tổng hợp Daily Scrum `07/12 – 18/12`. | `docs/scrum/sprint_04/` (5 tài liệu & biên bản Word). | **ĐÃ MERGE MAIN** |
| 3 | **Trần Nhật Hào** | **Technical Lead & DevOps** | `SCRUM-56`<br>*(PR #32)* | Đóng băng phiên bản Staging, diễn tập Backup/Restore/Rollback, sửa cAdvisor & lập kế hoạch Observation 30 ngày. | `docs/week-08/` (Manifest, `compose.freeze.yml`, Runbook & evidence logs). | **ĐÃ MERGE MAIN** |
| 4 | **Bùi Mai Khánh Kiệt** | **IoT & Edge Developer 1** | `SCRUM-47`<br>`SCRUM-57` | Bổ sung luồng lệnh DIM, hardened reconnect, tinh chỉnh Hall/Reed polling & mapping `LGT_NODE_004`. | 3 commits W7/W8 trên `Developer-1` đã merge sạch vào `main`. | **ĐÃ MERGE MAIN** |
| 5 | **Nguyễn Tấn Vượng** | **IoT & Edge Developer 2** | `SCRUM-28,38`<br>`SCRUM-48,58`<br>*(PR #36)* | Hoàn thiện module output DALI/PWM 0-10V, NTC Thermistor, fade controller & unit tests Python/C++. | `src/firmware_esp32/`, `src/lighting_control/`, `docs/w5/iot/`, `tests/test_scrum28_output.py`. | **ĐÃ MERGE MAIN** |
| 6 | **Lê Tiến Công** | **Data Engineer** | `SCRUM-59`<br>*(PR #33)* | Tạo dữ liệu Energy Baseline `AT 07`, kiểm soát chất lượng dữ liệu & công cụ Observation 30 ngày. | `docs/w8-de-scrum-59/`, `tools/data/w8/`, `tests/test_w8_de.py`. | **ĐÃ MERGE MAIN** |
| 7 | **Trần Hoài Nguyên Vỹ** | **Backend Developer** | `SCRUM-60`<br>*(PR #34)* | Gia cố E2E LED Workflow, Emergency 2FA, `SEC 04` Audit Log, OpenAPI 3.0.3 & tài liệu tích hợp FE. | `src/staging_api/`, `W8_FE_INTEGRATION_NOTES_FOR_BAC.md`, `test_w8_e2e_integration_and_audit.py`. | **ĐÃ MERGE MAIN** |
| 8 | **Đinh Nguyễn Công Bắc** | **Frontend Developer** | `SCRUM-61`<br>*(PR #31)* | Hoàn thiện UI LED Playlist, Approval, Emergency Alert & Diagnostics đồng bộ API. | `src/frontend/pccom-frontend/` (15 files cập nhật/mới). | **ĐÃ MERGE MAIN** |
| 9 | **Đặng Nguyễn Minh Phi** | **AI & ML Developer** | `SCRUM-52`<br>`SCRUM-62` | Tiếp tục tinh chỉnh ngưỡng phát hiện dị thường F01–F04 & đóng gói Model Card / báo cáo `AT 06`. | Đang hoàn thiện (`In Progress`, tiếp nối sang Sprint 5). | **ĐANG THỰC HIỆN** |
| 10 | **Nguyễn Đại Phước** | **QA & Test Developer** | `SCRUM-43,53`<br>`SCRUM-63` | Chờ tổng hợp kết quả chạy HIL Test End-to-End, 30 test cases LED Workflow (`AT 04`) & Defect Register. | Đang hoàn thiện (`To Do / In Progress`, tiếp nối sang Sprint 5). | **ĐANG THỰC HIỆN** |

---

## 3. KIỂM TRA TRƯỚC & SAU KHI MERGE GITHUB

- **Trước khi merge:** Kiểm tra trạng thái mergeable của cả 8 PR đang mở; loại trừ không merge **PR #25** (`SCRUM-40` — patch cũ upload nhầm ra thư mục gốc) và **PR #27** (`W5-ML` — nhánh cũ gây xung đột với `ai-inference/`). Cả 6 PR còn lại (`#31–#36`) đều ở trạng thái `clean` và nhánh `Developer-1` có 3 commits mới.
- **Sau khi merge:**
  - Merge sạch **6 PRs (`#31`, `#32`, `#33`, `#34`, `#35`, `#36`)** và nhánh **`Developer-1`** vào `main` (**0 xung đột**).
  - Kiểm thử tự động địa phương trên 14 file test cốt lõi & W7/W8: **197 passed, 7 skipped, 119 subtests passed trong 6.84 giây**.
  - Kiểm tra dấu vết xung đột trên toàn bộ repository: **0 conflict markers trong mã nguồn**.

---

## 4. KẾ HOẠCH HÀNH ĐỘNG TUẦN TIẾP THEO (TUẦN 09 — KHỞI ĐỘNG SPRINT 5 & OBSERVATION 30 NGÀY)

- **Bắt đầu quan sát 30 ngày (`AT 03, AT 06, AT 07, AT 08`):** Chạy liên tục stack Cloud Staging phiên bản đóng băng (`compose.freeze.yml`) và thu thập dữ liệu bằng `tools/data/w8/observe.py`.
- **Hoàn tất các hạng mục tồn đọng:** Minh Phi hoàn thiện Model Card & báo cáo `AT 06` (`SCRUM-52`, `SCRUM-62`); Đại Phước chạy nghiệm thu HIL Test End-to-End, `AT 04` & Defect Register (`SCRUM-43`, `SCRUM-53`, `SCRUM-63`).
- **Tổ chức Demo & Chuẩn bị Gate G3:** Trọng, Thanh và toàn đội tổng duyệt kịch bản Demo trước PCCOM và Giảng viên hướng dẫn **Hàn Trung Định**.

---

### PHÊ DUYỆT BÁO CÁO TIẾN ĐỘ TUẦN 08

| ĐẠI DIỆN NHÓM SINH VIÊN<br>*(Trưởng nhóm / Product Owner)* | GIẢNG VIÊN HƯỚNG DẪN<br>*(Khoa Công nghệ Thông tin)* | ĐẠI DIỆN DOANH NGHIỆP<br>*(PCCOM CO., LTD)* |
| :---: | :---: | :---: |
| *(Ký và ghi rõ họ tên)*<br><br><br><br>**Trần Đình Trọng** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Hàn Trung Định** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Đại diện PCCOM CO., LTD** |
