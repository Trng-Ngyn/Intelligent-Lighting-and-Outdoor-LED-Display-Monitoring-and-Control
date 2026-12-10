# HỒ SƠ ĐIỀU PHỐI NGHIỆM THU GATE G2 INTEGRATED PILOT & KỊCH BẢN DEMO SA BÀN (W6-PO)

**Dự án:** Intelligent Lighting and Outdoor LED Display Monitoring and Control  
**Mã công việc Jira:** `SCRUM-34` (Sprint 3 — Tuần 6)  
**Người thực hiện:** Trần Đình Trọng (Product Owner & Team Lead)  
**Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH (Khoa CNTT — Trường ĐH Giao thông Vận tải TP.HCM)  
**Doanh nghiệp thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)  
**Ngày cập nhật:** 09/12/2026

---

## 1. TỔNG HỢP ĐÁNH GIÁ TIÊU CHÍ CỔNG GATE G2 (INTEGRATED PILOT)

Kết thúc Sprint 3 (Tuần 5 & Tuần 6), các hạng mục tích hợp End-to-End từ phần cứng thực tế đến Cloud Staging đã được kiểm chứng và tổng hợp:

| STT | Hạng mục nghiệm thu Gate G2 | Bằng chứng kỹ thuật trong Repo | Mã Jira | Trạng thái |
| :---: | :--- | :--- | :---: | :---: |
| 1 | Hạ tầng Cloud Staging & CI/CD (`Mosquitto TLS`, `TimescaleDB`, `Grafana/Loki`) | `docker-compose.staging.yml`, `tools/staging/`, `PR #14`, `PR #23` | `SCRUM-26`, `SCRUM-36` | **ĐẠT** |
| 2 | Firmware ESP32 ESP-IDF 5.4 mTLS MQTT 5 + Cảm biến BH1750 / Hall-Reed | `src/firmware_esp32_idf/`, `Developer-1` | `SCRUM-27`, `SCRUM-37` | **ĐẠT** |
| 3 | Ingestion Pipeline & Kiểm thử tải TimescaleDB (`> 500 msg/s`, `0` mất gói) | `src/ingestion/`, `docs/w6-de-scrum-39/evidence/`, `PR #21` | `SCRUM-29`, `SCRUM-39` | **ĐẠT** |
| 4 | Core REST API FastAPI (JWT/RBAC, Dimming End-to-End, Analytics) | `src/backend/app/`, `PR #12` | `SCRUM-30` | **ĐẠT** |
| 5 | Web Operations Console React + GIS Leaflet + AI Alerts UI | `src/frontend/pccom-frontend/`, `docs/ui/FE_TEST_PLAN_W6.md` (`W6-FE`) | `SCRUM-31`, `SCRUM-41` | **ĐẠT** |
| 6 | AI Inference Microservice (Autoencoder & Isolation Forest, F01–F04) | `ai-inference/`, `W6-HUONG-DAN.md`, `PR #24` | `SCRUM-32`, `SCRUM-42` | **ĐẠT** |
| 7 | Bộ kiểm thử QA Harness, ATP G2, RTM v0.2 & Báo cáo kiểm thử | `docs/qa/SCRUM-33_Final_QA_Report_v1.0.md`, `tests/qa/scrum33/`, `PR #22` | `SCRUM-33` | **ĐẠT** |

---

## 2. KỊCH BẢN DEMO SA BÀN THÔNG MINH (ADAPTIVE STREET LIGHTING)

Phục vụ buổi trình diễn trước Giảng viên hướng dẫn và Doanh nghiệp PCCOM:
- **Mô hình sa bàn:** Tuyến đường mô hình tích hợp cảm biến từ trường (Hall A3144 / Reed Switch), cảm biến ánh sáng môi trường BH1750, cụm trụ đèn LED và vi điều khiển ESP32 kết nối Cloud Staging qua mTLS MQTT 5.
- **Luồng trình diễn trực tiếp (4 bước):**
  1. **Tự động bật/tắt theo ánh sáng môi trường:** Che cảm biến BH1750 mô phỏng trời tối $\rightarrow$ ESP32 gửi telemetry Lux lên Cloud và kích hoạt chiếu sáng nền (30%).
  2. **Adaptive Lighting khi có xe di chuyển:** Xe mô hình đi qua điểm cảm biến từ $\rightarrow$ ESP32 phát signed vehicle alert $\rightarrow$ `svc-adaptive` ra lệnh Dimming tăng sáng cụm đèn phía trước (100%) và giảm sáng cụm đèn phía sau về mức tiết kiệm (30%).
  3. **Điều khiển từ xa qua Web Console:** Người vận hành kéo thanh trượt Dimming trên Web Operations Console React $\rightarrow$ FastAPI Core $\rightarrow$ MQTT Staging $\rightarrow$ đèn trên sa bàn thay đổi độ sáng tức thời (`< 1.5s`).
  4. **Phát hiện bất thường AI F01–F04:** Bơm dữ liệu mô phỏng quá nhiệt/bất thường điện năng $\rightarrow$ AI Inference Service (`ai-inference/`) cảnh báo tức thời lên màn hình `Alerts.tsx` trên Web Console.

---

## 3. TỔNG KẾT SPRINT REVIEW 3

- **Tổng khối lượng Sprint 3:** 20 tasks (`SCRUM-24` $\rightarrow$ `SCRUM-43`) gồm 10 task Tuần 05 và 10 task Tuần 06.
- **Lưu ý bước chuyển tiếp sang Sprint 4 (Tuần 07):** Tiếp tục hoàn thiện đấu nối phần cứng Driver LED công suất thực tế (`SCRUM-38` — Vượng), nghiệm thu HIL Test tổng hợp (`SCRUM-43` — Phước) và chuyển trọng tâm sang luồng duyệt nội dung màn hình LED ngoài trời + tối ưu vận hành toàn hệ thống cho Gate G3.
