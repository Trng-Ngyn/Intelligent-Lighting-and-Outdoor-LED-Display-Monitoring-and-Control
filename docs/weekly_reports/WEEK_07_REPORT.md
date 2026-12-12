# BÁO CÁO TIẾN ĐỘ HỌC KỲ DOANH NGHIỆP - TUẦN 07
## GIAI ĐOẠN: MỞ ĐẦU SPRINT 4 — LUỒNG DUYỆT LED ĐA TẦNG, VẬN HÀNH STAGING 24/7 & KỊCH BẢN DEMO TỔNG HỢP

---

### THÔNG TIN CHUNG HỌC PHẦN & DỰ ÁN
- **Cơ sở đào tạo:** Trường Đại học Giao thông Vận tải TP.HCM (UTH) — Khoa Công nghệ Thông tin
- **Học phần:** Đồ án Học kỳ Doanh nghiệp (Enterprise Semester Capstone)
- **Doanh nghiệp đồng hành & Thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)
- **Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH
- **Đề tài:** Intelligent Lighting and Outdoor LED Display Monitoring and Control (Hệ thống giám sát và điều khiển chiếu sáng thông minh & màn hình LED ngoài trời)
- **Giai đoạn:** Tuần 07 (Tuần 1 của Sprint 4, từ 10/12/2026 đến 16/12/2026)
- **Cột mốc mục tiêu:** **Gate G3 System Readiness & LED Workflow** (Hoàn thiện luồng duyệt nội dung màn hình LED đa tầng, Emergency Override 2FA, vận hành Cloud Staging 24/7 và khép kín HIL Test End-to-End)
- **Jira Cloud:** `https://hockidoanhnghiep.atlassian.net` (Project Key: `SCRUM`, Sprint 4 ID: `37`)
- **GitHub Repository:** `https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control`

---

## 1. TỔNG KẾT TIẾN ĐỘ TUẦN 07 (MỞ ĐẦU SPRINT 4)

### 1.1. Các kết quả nổi bật đạt được trong tuần
Trong Tuần 07 (tính đến ngày 12/12/2026), nhóm đã hoàn tất chuyển giao từ Sprint 3 sang Sprint 4 (`ID: 37`) và merge thành công 3 Pull Requests kỹ thuật quan trọng lên nhánh chính `main`:
- **Luồng duyệt nội dung LED đa tầng & Emergency 2FA (`SCRUM-50`, PR #28):** Trần Hoài Nguyên Vỹ đã hoàn thiện hệ thống API nghiệp vụ màn hình LED (`src/staging_api/led_workflow.py`, `emergency.py`, `controls_api.py`, `audit.py`, `005_led_workflow_and_emergency.sql`) hỗ trợ vòng đời `Draft -> Review -> Approved -> Scheduled -> Expired` tách quyền phê duyệt, phát khẩn cấp 2FA tự hết hạn TTL và bộ kiểm thử `tests/test_w7_led_workflow_and_emergency.py`.
- **Hạ tầng Cloud Staging 24/7 & Uptime Monitoring (`SCRUM-46`, PR #29):** Trần Nhật Hào đã thiết lập `pccom-uptime.service`, `pccom-uptime.timer`, script `tools/staging/uptime-check.sh`, tài liệu `docs/week-07/Cloud-Staging-Runbook.md` cùng đầy đủ log bằng chứng Loki/migration rehearsal.
- **Đối soát dữ liệu & Bằng chứng DE (`SCRUM-49`, PR #30):** Lê Tiến Công đã bổ sung tài liệu bằng chứng vận hành và kiểm thử dữ liệu tại `docs/w7-de-scrum-49/W7-DE-SCRUM-49.md`.
- **Quản trị Jira & Chuẩn hóa tài liệu RFP (`SCRUM-44`):** Product Owner đã hoàn tất đóng Sprint 3, kích hoạt Sprint 4 (`ID: 37` — giúp toàn bộ thành viên nhìn thấy task trên Board), xử lý kiểm tra PR/xung đột GitHub và đối chiếu chuẩn **LGT 04 / AI 01 / Annex B (B 03)** từ tài liệu RFP gốc về mối liên hệ giữa ánh sáng môi trường (`Ambient lux`) và mật độ phương tiện/hiện diện (`Approved occupancy count`).

---

## 2. BẢNG TỔNG HỢP TIẾN ĐỘ & SẢN PHẨM BÀN GIAO (10 THÀNH VIÊN)

| STT | Thành viên | Vai trò Scrum | Task Jira W7 | Khối lượng công việc Tuần 07 | Sản phẩm bàn giao (Deliverables) | Trạng thái |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: |
| 1 | **Trần Đình Trọng** | **Product Owner & Lead** | `SCRUM-44` | Đóng Sprint 3, kích hoạt Sprint 4 trên Jira; kiểm tra & merge PRs (#28, #29, #30); đối chiếu chuẩn RFP LGT 04/AI 01 (`occupancy`); lập Biên bản Gate G2, Kịch bản Demo & Báo cáo Tuần 07. | `GATE_G2_ACCEPTANCE_MINUTES_AND_DEMO_SCRIPT_W7.md`; Báo cáo Tuần 07; đồng bộ Jira/GitHub. | **HOÀN THÀNH** |
| 2 | **Lê Hoàng Thanh** | **Scrum Master** | `SCRUM-45` | Tổ chức Sprint Planning 4; thiết lập Burndown Chart Sprint 4 & điều phối Daily Scrum hàng ngày. | Cập nhật kế hoạch & điều phối Sprint 4 (`In Progress`). | **ĐANG THỰC HIỆN** |
| 3 | **Trần Nhật Hào** | **Technical Lead & DevOps** | `SCRUM-46`<br>*(PR #29)* | Thiết lập giám sát Cloud Staging 24/7 (`uptime-check.sh`, systemd timer), cập nhật `Cloud-Staging-Runbook.md` & lưu log bằng chứng Loki/migration. | `deploy/staging/pccom-uptime.*`; `docs/week-07/`; `PR #29`. | **ĐÃ MERGE MAIN** |
| 4 | **Bùi Mai Khánh Kiệt** | **IoT & Edge Developer 1** | `SCRUM-47` | Chạy burn-in test liên hoàn ESP32 thật cùng cảm biến BH1750 & cảm biến từ Hall/Reed Switch cho kịch bản Adaptive Lighting (`LGT 04`). | Đang tinh chỉnh độ ổn định & debounce cảm biến sa bàn. | **CHỜ TRIỂN KHAI** |
| 5 | **Nguyễn Tấn Vượng** | **IoT & Edge Developer 2** | `SCRUM-48`<br>*(tồn `SCRUM-28,38`)* | Hoàn tất đấu nối mạch phần cứng Driver LED thực tế và ghi nhận số liệu Fade, Thermal Derating & Fallback. | Đang hoàn tất đo kiểm phần cứng thực tế ngoài Lab. | **CHỜ TRIỂN KHAI** |
| 6 | **Lê Tiến Công** | **Data Engineer** | `SCRUM-49`<br>*(PR #30)* | Kiểm chứng lưu trữ TimescaleDB và tổng hợp bằng chứng vận hành Tuần 07 (`W7-DE-SCRUM-49.md`). | `docs/w7-de-scrum-49/W7-DE-SCRUM-49.md` (`PR #30`). | **ĐÃ MERGE MAIN** |
| 7 | **Trần Hoài Nguyên Vỹ** | **Backend Developer** | `SCRUM-50`<br>*(PR #28)* | Hoàn thiện luồng duyệt nội dung LED đa tầng (Draft -> Approved -> Scheduled), Emergency Broadcast Override 2FA, Audit trail & OpenAPI 3.0.3. | `src/staging_api/` (`led_workflow.py`, `emergency.py`, `controls_api.py`); `005_led_workflow_and_emergency.sql`; 493 lines tests. | **ĐÃ MERGE MAIN** |
| 8 | **Đinh Nguyễn Công Bắc** | **Frontend Developer** | `SCRUM-51` | Xây dựng UI quản lý Playlist màn hình LED ngoài trời, nút phát khẩn cấp Emergency Alert & đồng bộ API thật từ `SCRUM-50`. | Đang triển khai UI Playlist LED & Emergency Alert (`In Progress`). | **ĐANG THỰC HIỆN** |
| 9 | **Đặng Nguyễn Minh Phi** | **AI & ML Developer** | `SCRUM-52` | Thu thập dữ liệu Staging và tinh chỉnh ngưỡng phân loại dị thường F01–F04 nhằm giảm cảnh báo giả (`FPR < 5%`). | Đang tinh chỉnh threshold mô hình (`In Progress`). | **ĐANG THỰC HIỆN** |
| 10 | **Nguyễn Đại Phước** | **QA & Test Developer** | `SCRUM-53`<br>*(tồn `SCRUM-43`)* | Thực thi kiểm thử Hardware-in-the-Loop (HIL Test) End-to-End, đo độ trễ `< 1.5s` và bổ sung test cases cho LED Workflow. | Chuẩn bị thực thi HIL Test cùng đội IoT & Backend. | **CHỜ TRIỂN KHAI** |

---

## 3. TỔNG KẾT TÍCH HỢP GITHUB & KIỂM TRA XUNG ĐỘT

- **Hợp nhất Pull Requests hợp lệ:** Đã kiểm tra xung đột trước khi merge và hợp nhất sạch 3 PRs mới vào nhánh `main`:
  - **PR #30** (`feature/w7-de-evidence` — Công): 0 xung đột.
  - **PR #29** (`feature/w7-tl-cloud-staging` — Hào): 0 xung đột.
  - **PR #28** (`SCRUM50` — Vỹ): Tự động merge sạch kể cả `docker-compose.staging.yml` cùng PR #29; chạy kiểm thử nhóm module đạt **65 passed, 15 skipped, 37 subtests passed trong 1.41s**.
- **Rà soát PR không merge để bảo vệ cấu trúc Repo:**
  - **PR #25** (`SCRUM-40`): Chứa 5 file patch upload nhầm ra thư mục gốc repo, và đã được thay thế bởi bộ API hoàn chỉnh trong **PR #28**.
  - **PR #27** (`W5-ML`): Nhánh cũ Tuần 05 sửa vào thư mục `app/` đã di chuyển sang `ai-inference/app/` ở Tuần 06 (nếu merge sẽ gây xung đột và lỗi CI).

---

## 4. KẾ HOẠCH HÀNH ĐỘNG TUẦN TIẾP THEO (TUẦN 08 — ĐÓNG SPRINT 4 & CHỐT DEMO GATE G2/G3)

- **Hoàn thiện Phần cứng & HIL (`Kiệt, Vượng, Phước`):** Đóng dứt điểm các đầu việc phần cứng còn tồn (`SCRUM-28`, `SCRUM-38`, `SCRUM-43`, `SCRUM-47`, `SCRUM-48`, `SCRUM-53`), chạy diễn tập sa bàn thực tế đo độ trễ `< 1.5s`.
- **Hoàn thiện Giao diện LED Workflow & AI Tuning (`Bắc, Phi, Công, Vỹ`):** Mở PR merge màn hình quản lý Playlist LED + Emergency Alert (`SCRUM-51`), hoàn tất tinh chỉnh ngưỡng AI (`SCRUM-52`) và kết nối dữ liệu thực trên TimescaleDB.
- **Chuẩn bị Bảo vệ/Thẩm định (`Trọng, Thanh, Hào`):** Chạy tổng duyệt Demo tổng hợp 2 phân hệ Chiếu sáng thông minh + Màn hình LED ngoài trời trên Cloud Staging với PCCOM và Thầy Hàn Trung Định.

---

### PHÊ DUYỆT BÁO CÁO TIẾN ĐỘ TUẦN 07

| ĐẠI DIỆN NHÓM SINH VIÊN<br>*(Trưởng nhóm / Product Owner)* | GIẢNG VIÊN HƯỚNG DẪN<br>*(Khoa Công nghệ Thông tin)* | ĐẠI DIỆN DOANH NGHIỆP<br>*(PCCOM CO., LTD)* |
| :---: | :---: | :---: |
| *(Ký và ghi rõ họ tên)*<br><br><br><br>**Trần Đình Trọng** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Hàn Trung Định** | *(Ký và ghi rõ họ tên)*<br><br><br><br>**Đại diện PCCOM CO., LTD** |
