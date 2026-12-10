# BÁO CÁO TIẾN ĐỘ HỌC KỲ DOANH NGHIỆP - TUẦN 06
## GIAI ĐOẠN: KẾT THÚC SPRINT 3 — HOÀN TẤT TÍCH HỢP GATE G2 INTEGRATED PILOT & ĐỒNG BỘ CI/CD

---

### THÔNG TIN CHUNG HỌC PHẦN & DỰ ÁN
- **Cơ sở đào tạo:** Trường Đại học Giao thông Vận tải TP.HCM (UTH) — Khoa Công nghệ Thông tin
- **Học phần:** Đồ án Học kỳ Doanh nghiệp (Enterprise Semester Capstone)
- **Doanh nghiệp đồng hành & Thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)
- **Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH
- **Đề tài:** Intelligent Lighting and Outdoor LED Display Monitoring and Control (Hệ thống giám sát và điều khiển chiếu sáng thông minh & màn hình LED ngoài trời)
- **Giai đoạn:** Tuần 06 (Kết thúc Sprint 3, từ 02/12/2026 đến 09/12/2026)
- **Cột mốc hoàn thành:** **Gate G2 Integrated Pilot** (Tích hợp End-to-End ESP32 Firmware + Cảm biến Adaptive Lighting, Cloud Staging, Ingestion TimescaleDB, Core FastAPI, AI Inference Docker và Web Operations Console React)
- **Jira Cloud:** `https://hockidoanhnghiep.atlassian.net` (Project Key: `SCRUM`, Sprint 3 ID: `4`)
- **GitHub Repository:** `https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control`

---

## 1. TỔNG KẾT TIẾN ĐỘ TUẦN 06 (KẾT THÚC SPRINT 3)

### 1.1. Kết quả hoàn thành mục tiêu Gate G2
Trong Tuần 06, nhóm đã hoàn tất giai đoạn nước rút của Sprint 3 với hầu hết các phân hệ cốt lõi được tích hợp thành công lên nhánh chính `main`:
- **Khắc phục lỗi GitHub Actions CI (`SCRUM-36`, PR #23 & bản vá tích hợp):** Trần Nhật Hào đã sửa lỗi test MQTT/API trên CI (`PR #23`); sau khi hợp nhất thêm `PR #24` (`feature/w6-ml` di chuyển `app/` vào `ai-inference/app/`), Product Owner đã cập nhật `sys.path` trong `tests/test_api.py` và `tests/test_latency.py` để khôi phục đồng bộ toàn bộ pipeline kiểm thử CI.
- **Firmware ESP32 & Adaptive Lighting (`SCRUM-37`, nhánh `Developer-1`):** Bùi Mai Khánh Kiệt hoàn thiện đọc cảm biến ánh sáng BH1750, cảm biến từ Hall/Reed Switch với chữ ký xác thực cảnh báo xe di chuyển, triển khai `svc-adaptive` và runbook chạy E2E trên Cloud Staging.
- **Kiểm thử tải Ingestion & Đối soát năng lượng (`SCRUM-39`, PR #21):** Lê Tiến Công bổ sung script `tools/staging/w6-de-test.sh` cùng đầy đủ log bằng chứng tải (`load.log`, `energy-check.json`, `result.json` với `0` missing IDs).
- **AI Inference Docker Staging (`SCRUM-42`, PR #24):** Đặng Nguyễn Minh Phi đóng gói hoàn chỉnh `ai-inference/` với Docker Compose, hướng dẫn tích hợp (`W6-HUONG-DAN.md`) và kiểm chứng độ trễ dự đoán F01–F04.
- **Web Operations Console React (`SCRUM-41`, nhánh `W6-FE`):** Đinh Nguyễn Công Bắc hoàn thiện `src/frontend/pccom-frontend/` tích hợp API Staging, màn hình cảnh báo `Alerts.tsx`, `MapView.tsx`, `Dimming.tsx` và `FE_TEST_PLAN_W6.md`.
- **QA Harness & Hồ sơ Gate G2 (`SCRUM-33`, PR #22):** Nguyễn Đại Phước hoàn thiện bộ tài liệu QA Gate G2 (`ATP_GATE_G2_SCRUM-33_v0.1.md`, `RTM_G2_SCRUM-33_v0.2.xlsx`, `SCRUM-33_Final_QA_Report_v1.0.md`) cùng `tests/qa/scrum33/`.
- **Quản trị Scrum (`SCRUM-35`, nhánh `SM-Sprint3`):** Lê Hoàng Thanh cập nhật nhật ký Daily Scrum tuần 23/11–05/12, biên bản Sprint Review & Retrospective Sprint 3.

---

## 2. BẢNG TỔNG HỢP TIẾN ĐỘ & SẢN PHẨM BÀN GIAO (10 THÀNH VIÊN)

| STT | Thành viên | Vai trò Scrum | Task Jira W6 | Khối lượng hoàn thành trong Tuần 06 | Sản phẩm bàn giao (Deliverables) | Trạng thái |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: |
| 1 | **Trần Đình Trọng** | **Product Owner & Lead** | `SCRUM-34` | Kiểm tra & merge PRs (#21–#24) và 3 nhánh (`Developer-1`, `SM-Sprint3`, `W6-FE`); xử lý xung đột `bootstrap.py`; sửa lỗi import CI `test_api.py`/`test_latency.py`; lập hồ sơ Gate G2 & Demo. | `GATE_G2_ACCEPTANCE_AND_DEMO_W6.md`; Báo cáo Tuần 06; đồng bộ sạch nhánh `main`. | **HOÀN THÀNH** |
| 2 | **Lê Hoàng Thanh** | **Scrum Master** | `SCRUM-35` | Theo dõi Burndown Chart; thu thập Daily Scrum tuần 23/11–05/12; lập biên bản Sprint Review 3 & Retrospective 3. | `daily_week_23_11-05_12.docx`; `BIÊN BẢN SPRINT REVIEW.docx`; `RETROSPECTIVE.docx`. | **ĐÃ MERGE MAIN** |
| 3 | **Trần Nhật Hào** | **Technical Lead & DevOps** | `SCRUM-36`<br>*(PR #23)* | Khắc phục lỗi GitHub Actions CI cho MQTT và API tests; cập nhật `requirements-dev.txt`, `ci.yml`; duy trì hạ tầng Cloud Staging. | `PR #23` (`fix/scrum-36-pr21-ci`); CI workflow xanh trở lại. | **ĐÃ MERGE MAIN** |
| 4 | **Bùi Mai Khánh Kiệt** | **IoT & Edge Developer 1** | `SCRUM-37` | Tích hợp cảm biến BH1750 & Hall/Reed Switch với signed vehicle alerts; lập trình bộ điều khiển Adaptive Lighting & runbook E2E. | `src/firmware_esp32_idf/`; `svc-adaptive` & runbook trong `Developer-1`. | **ĐÃ MERGE MAIN** |
| 5 | **Nguyễn Tấn Vượng** | **IoT & Edge Developer 2** | `SCRUM-28`<br>`SCRUM-38` | Tiếp tục hoàn thiện đấu nối phần cứng mạch Driver LED thực tế & đo kiểm Fade / Thermal Derating / Fallback ngoài phòng Lab. | Đang hoàn tất đo kiểm phần cứng thực tế (chuyển tiếp sang Sprint 4). | **ĐANG THỰC HIỆN** |
| 6 | **Lê Tiến Công** | **Data Engineer** | `SCRUM-39`<br>*(PR #21)* | Viết script `w6-de-test.sh`; chạy kiểm thử tải Ingestion & đối soát dữ liệu năng lượng TimescaleDB (`0` missing IDs). | `tools/staging/w6-de-test.sh`; `docs/w6-de-scrum-39/evidence/`. | **ĐÃ MERGE MAIN** |
| 7 | **Trần Hoài Nguyên Vỹ** | **Backend Developer** | `SCRUM-40` | Hỗ trợ tích hợp Core REST API với Frontend (`W6-FE`) và phối hợp kiểm thử luồng lệnh MQTT/API trên Staging. | Cập nhật hỗ trợ tích hợp API Staging (chuyển tiếp tinh chỉnh ở Sprint 4). | **ĐANG THỰC HIỆN** |
| 8 | **Đinh Nguyễn Công Bắc** | **Frontend Developer** | `SCRUM-41` | Hoàn thiện `src/frontend/pccom-frontend/` kết nối Staging API, trang `Alerts.tsx`, `MapView.tsx`, `Dimming.tsx`, đề xuất Alerts API & test plan. | `src/frontend/pccom-frontend/`; `docs/ui/ALERTS_API_PROPOSAL.md`; `FE_TEST_PLAN_W6.md`. | **ĐÃ MERGE MAIN** |
| 9 | **Đặng Nguyễn Minh Phi** | **AI & ML Developer** | `SCRUM-42`<br>*(PR #24)* | Đóng gói `ai-inference/` tích hợp Docker Staging; viết tài liệu hướng dẫn và kiểm chứng độ trễ dự đoán F01–F04. | `ai-inference/` (Docker, models, app); `W6-HUONG-DAN.md`; `RUN-W6.cmd`. | **ĐÃ MERGE MAIN** |
| 10 | **Nguyễn Đại Phước** | **QA & Test Developer** | `SCRUM-33`<br>`SCRUM-43`<br>*(PR #22)* | Hoàn tất `SCRUM-33` (ATP G2, RTM v0.2, QA Test Harness & Báo cáo tổng hợp QA); chuẩn bị bước HIL Test thực tế (`SCRUM-43`). | `docs/qa/` (9 tài liệu G2); `tests/qa/scrum33/`; `tools/qa/scrum33/`. | **ĐÃ MERGE PR #22**<br>*(Đang làm `SCRUM-43`)* |

---

## 3. TỔNG KẾT TÍCH HỢP GITHUB & SỬA LỖI GITHUB ACTIONS

- **Kiểm tra & Merge Pull Requests:** Đã rà soát kỹ từng PR trước khi merge:
  - Merge sạch **4 Pull Requests**: **PR #23** (Hào - CI fix), **PR #21** (Công - DE Load/Energy), **PR #22** (Phước - QA G2 Harness), **PR #24** (Phi - ML Staging).
  - Merge sạch **3 nhánh làm việc**: **`Developer-1`** (Kiệt — đã xử lý xung đột tại `tools/staging/bootstrap.py` giữ cả `svc-ai-inference` và `svc-adaptive`), **`SM-Sprint3`** (Thanh), và **`W6-FE`** (Bắc).
  - Bỏ qua không merge **PR #18** (do sửa nhầm xóa nhiều dòng trong `.gitignore`/`.env.example` và đã được thay thế hoàn chỉnh bởi nhánh `W6-FE`) và **PR #20** (đã được thay thế bởi `PR #24`).
- **Khắc phục lỗi GitHub Actions:** Nguyên nhân chính khiến các PR trước đó báo đỏ ở bước `Run unittest discovery` là do thiếu phụ thuộc trong `requirements-dev.txt` (đã được sửa ở `PR #23`) và xung đột đường dẫn khi `PR #24` chuyển `app/` vào `ai-inference/app/`. Đã bổ sung `sys.path` vào `tests/test_api.py` và `tests/test_latency.py` để CI chạy xanh toàn diện.

---

## 4. KẾ HOẠCH HÀNH ĐỘNG TUẦN TIẾP THEO (TUẦN 07 — KHỞI ĐỘNG SPRINT 4)

Tuần 07 (từ 10/12/2026 đến 16/12/2026) mở đầu **Sprint 4** hướng tới hoàn thiện toàn diện hệ thống (LED Display Workflow, HIL Thực Tế & Gate G3 Readiness):
- **Trọng (PO) & Thanh (SM):** Đóng Sprint 3, khởi tạo Sprint 4 trên Jira, hoàn tất biên bản Gate G2 và chốt kịch bản demo tổng thể (bao gồm sa bàn Adaptive Lighting).
- **Hào (TL), Vỹ (BE) & Công (DE):** Khép kín hoàn toàn luồng LED Display Playlist Approval + Emergency Broadcast Override trên Core API & TimescaleDB Staging.
- **Kiệt & Vượng (IoT):** Hoàn tất đấu nối mạch phần cứng thật (`SCRUM-38`), chạy thực nghiệm liên hoàn ESP32 $\leftrightarrow$ Driver LED $\leftrightarrow$ cảm biến từ/ánh sáng với độ trễ `< 1.5s`.
- **Bắc (FE), Phi (ML) & Phước (QA):** Kết nối UI quản lý nội dung LED + cảnh báo AI realtime (`Alerts.tsx`), thực thi kiểm thử HIL End-to-End (`SCRUM-43`) và xuất báo cáo nghiệm thu.

---

### PHÊ DUYỆT BÁO CÁO TIẾN ĐỘ TUẦN 06

| ĐẠI DIỆN NHÓM SINH VIÊN<br>*(Trưởng nhóm / Product Owner)* | GIẢNG VIÊN HƯỚNG DẪN<br>*(Khoa Công nghệ Thông tin)* | ĐẠI DIỆN DOANH NGHIỆP<br>*(PCCOM CO., LTD)* |
| :---: | :---: | :---: |
| *(Ký và ghi rõ họ tên)*<br><br><br><br>**Trần Đình Trọng** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Hàn Trung Định** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Đại diện PCCOM CO., LTD** |
