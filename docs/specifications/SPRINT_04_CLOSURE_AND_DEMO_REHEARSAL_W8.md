# HỒ SƠ TỔNG DUYỆT DEMO TỔNG HỢP & ĐÓNG SPRINT 4 (W8-PO)

**Dự án:** Intelligent Lighting and Outdoor LED Display Monitoring and Control  
**Mã công việc Jira:** `SCRUM-54` (Sprint 4 — Tuần 8)  
**Người thực hiện:** Trần Đình Trọng (Product Owner & Team Lead)  
**Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH (Khoa CNTT — Trường ĐH Giao thông Vận tải TP.HCM)  
**Doanh nghiệp thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)  
**Ngày cập nhật:** 19/12/2026

---

## 1. TỔNG HỢP NGHIỆM THU ĐẦU RA SPRINT 4 (TUẦN 07 & TUẦN 08)

Toàn bộ các phân hệ cốt lõi đã được kiểm tra xung đột, hợp nhất sạch lên nhánh chính `main` và đạt kiểm thử tự động (`197 passed, 7 skipped, 119 subtests passed`):

| STT | Phân hệ / Đầu ra | Bằng chứng trên `main` | Mã Jira | Trạng thái |
| :---: | :--- | :--- | :---: | :---: |
| 1 | Release Freeze, Disaster Recovery (Backup/Rollback), Monitoring & IoT Prep | `docs/week-08/`, `Release-Freeze-Manifest.json`, `compose.freeze.yml`, `PR #32` | `SCRUM-56` | **ĐẠT** |
| 2 | Firmware ESP32 DIM Path, Reconnect Hardening & Hall/Reed Tuning (`LGT_NODE_004`) | `src/firmware_esp32_idf/`, nhánh `Developer-1` | `SCRUM-47`, `SCRUM-57` | **ĐẠT** |
| 3 | Tích hợp LED Driver DALI / PWM 0-10V, NTC Thermistor & Output Tests | `src/firmware_esp32/`, `src/lighting_control/`, `docs/w5/iot/`, `PR #36` | `SCRUM-28`, `SCRUM-38`, `SCRUM-48`, `SCRUM-58` | **ĐẠT** |
| 4 | Energy Baseline (`AT 07`), Data Quality & 30-Day Observation Scripts | `docs/w8-de-scrum-59/`, `tools/data/w8/`, `tests/test_w8_de.py`, `PR #33` | `SCRUM-59` | **ĐẠT** |
| 5 | E2E LED Workflow & Emergency 2FA Hardening, `SEC 04` Audit Log | `src/staging_api/`, `docs/backend/W8_FE_INTEGRATION_NOTES_FOR_BAC.md`, `tests/test_w8_e2e_integration_and_audit.py`, `PR #34` | `SCRUM-60` | **ĐẠT** |
| 6 | Web Operations Console: LED Playlist UI, Approval, Emergency Alert & Diagnostics | `src/frontend/pccom-frontend/` (`Led*.tsx`, `Emergency*.tsx`, `Diagnostics.tsx`), `PR #31` | `SCRUM-51`, `SCRUM-61` | **ĐẠT** |
| 7 | Quản trị Sprint 4 (Planning 4, DoD Sprint 4, Review, Retro & Daily 07/12–18/12) | `docs/scrum/sprint_04/`, `PR #35` | `SCRUM-45`, `SCRUM-55` | **ĐẠT** |

---

## 2. CHECKLIST TỔNG DUYỆT DEMO TỔNG HỢP (GATE G2 INTEGRATED PILOT)

1. **Hạ tầng Cloud Staging (`docker-compose.staging.yml` / `compose.freeze.yml`):**
   - Mosquitto TLS 8883, TimescaleDB, FastAPI Core (`SCRUM-60`), AI Inference (`ai-inference/`), `svc-adaptive` và Web Console React (`PR #31`) hoạt động đồng bộ.
   - Đã hoàn tất diễn tập Backup, Restore & Rollback (`docs/week-08/evidence/`).
2. **Phân hệ Chiếu sáng thông minh (`LGT 02`, `LGT 04`, `AI 01`):**
   - Cảm biến ánh sáng BH1750 + cảm biến từ Hall/Reed Switch kích hoạt Adaptive Lighting cho đèn `LGT_NODE_004` / cụm sa bàn.
   - Điều khiển thủ công Dimming từ Web Console, bảo vệ quá nhiệt NTC và Offline Fallback cục bộ (`SCRUM-28`).
3. **Phân hệ Màn hình LED ngoài trời (`DSP 02–04`, `DSP 08`, `SEC 04`):**
   - Luồng tạo nội dung $\rightarrow$ phê duyệt đa tầng tách quyền $\rightarrow$ lập lịch phát $\rightarrow$ thu hồi.
   - Kích hoạt Emergency Broadcast Override có xác thực 2FA TOTP và tự hết hạn theo TTL; ghi đầy đủ Audit Log.
4. **Hạng mục tiếp nối sang Sprint 5 (Tuần 09+):**
   - Hoàn tất báo cáo đánh giá AI `AT 06` (`SCRUM-52`, `SCRUM-62` — Minh Phi).
   - Thực thi hoàn tất bộ kiểm thử HIL Test End-to-End, `AT 04` (30 ca LED Workflow) & Defect Register (`SCRUM-43`, `SCRUM-53`, `SCRUM-63` — Đại Phước).
   - Bắt đầu giai đoạn **Observation 30 ngày** theo `docs/week-08/Observation-30-Day-Plan.md` phục vụ hồ sơ Gate G3.
