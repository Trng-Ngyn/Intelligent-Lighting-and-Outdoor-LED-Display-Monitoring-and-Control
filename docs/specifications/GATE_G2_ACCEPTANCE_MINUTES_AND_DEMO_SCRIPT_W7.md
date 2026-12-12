# BIÊN BẢN NGHIỆM THU GATE G2, QUY CHUẨN ADAPTIVE LIGHTING (LGT 04 / AI 01) & KỊCH BẢN DEMO TỔNG HỢP (W7-PO)

**Dự án:** Intelligent Lighting and Outdoor LED Display Monitoring and Control  
**Mã công việc Jira:** `SCRUM-44` (Sprint 4 — Tuần 7)  
**Người thực hiện:** Trần Đình Trọng (Product Owner & Team Lead)  
**Giảng viên hướng dẫn:** HÀN TRUNG ĐỊNH (Khoa CNTT — Trường ĐH Giao thông Vận tải TP.HCM)  
**Doanh nghiệp thẩm định:** CÔNG TY TNHH KỸ THUẬT TIN HỌC PHÚC CHÂU (PCCOM CO., LTD)  
**Ngày cập nhật:** 12/12/2026

---

## 1. BIÊN BẢN XÁC NHẬN NGHIỆM THU CỔNG GATE G2 & CHUYỂN GIAO SPRINT 4

Kết thúc Sprint 3 và tuần đầu tiên của Sprint 4 (Tuần 07), toàn bộ hạ tầng và luồng nghiệp vụ cốt lõi đã được tích hợp và kiểm chứng trên nhánh `main`:

| STT | Hạng mục kỹ thuật | Bằng chứng trong Repository | Mã Jira | Trạng thái |
| :---: | :--- | :--- | :---: | :---: |
| 1 | Hạ tầng Cloud Staging 24/7, Uptime Timer & Runbook vận hành | `docs/week-07/Cloud-Staging-Runbook.md`, `tools/staging/uptime-check.sh`, `PR #29` | `SCRUM-46` | **ĐẠT** |
| 2 | Luồng duyệt nội dung LED đa tầng & Emergency Broadcast Override (2FA/TTL) | `src/staging_api/led_workflow.py`, `emergency.py`, `005_led_workflow_and_emergency.sql`, `PR #28` | `SCRUM-50` | **ĐẠT** |
| 3 | Kiểm chứng đối soát năng lượng & bằng chứng tải TimescaleDB W7 | `docs/w7-de-scrum-49/W7-DE-SCRUM-49.md`, `PR #30` | `SCRUM-49` | **ĐẠT** |
| 4 | Firmware ESP32 ESP-IDF 5.4 mTLS MQTT 5 + Cảm biến BH1750 / Hall-Reed | `src/firmware_esp32_idf/`, `docs/test_reports/FIRMWARE_W6_HARDWARE_VALIDATION.md` | `SCRUM-37` | **ĐẠT** |
| 5 | Web Operations Console React + GIS Leaflet + AI Alerts UI | `src/frontend/pccom-frontend/`, `docs/ui/FE_TEST_PLAN_W6.md` | `SCRUM-41` | **ĐẠT** |
| 6 | AI Inference Microservice (Autoencoder & Isolation Forest, F01–F04) | `ai-inference/`, `W6-HUONG-DAN.md`, `PR #24` | `SCRUM-42` | **ĐẠT** |
| 7 | Hồ sơ QA Harness, ATP G2, RTM v0.2 & Báo cáo kiểm thử | `docs/qa/SCRUM-33_Final_QA_Report_v1.0.md`, `PR #22` | `SCRUM-33` | **ĐẠT** |

---

## 2. CƠ SỞ TÀI LIỆU GỐC (RFP) VỀ ĐIỀU KHIỂN ĐÈN THEO ÁNH SÁNG & MẬT ĐỘ XE (`LGT 04`, `AI 01`, `B 03`)

Để thống nhất tài liệu chuyên môn cho cả đội viết báo cáo và đội IoT/AI, dưới đây là đối chiếu chính xác từ tài liệu đặc tả gốc của dự án (**Lighting and Outdoor LED Display Systems RFP**):

1. **Section 2 — Deployment baseline (Trang 4 RFP):**
   - `Sensors: Ambient light at both sites; occupancy where approved` (*Cảm biến ánh sáng môi trường tại cả 2 site; cảm biến hiện diện/lưu lượng tại nơi được phê duyệt*).
2. **Section 3 — Lighting control requirements (`LGT 04`, Trang 5 RFP):**
   - *"Adapt lighting using ambient light, occupancy or other approved inputs. Enforce approved minimum illumination profiles, ramp rates, curfews and exclusions locally."*
   - **Ý nghĩa kỹ thuật:** Điều chỉnh độ sáng đèn đường thích ứng dựa trên **cường độ ánh sáng môi trường (`ambient light`)** và **mật độ/sự hiện diện (`occupancy`)** hoặc các đầu vào được phê duyệt khác, đồng thời vẫn bắt buộc tuân thủ **ngưỡng chiếu sáng an toàn tối thiểu (`minimum illumination profiles`)** (không tắt tối om gây mất an toàn giao thông).
3. **Section 5 — AI and ML work packages (`AI 01 Adaptive lighting`, Trang 7 RFP):**
   - **Inputs:** *Ambient light, approved occupancy counts, schedules and energy.*
   - **Outputs:** *Bounded brightness recommendations or approved control.*
4. **Annex B — Feature contracts (`B 03 Adaptive lighting`, Trang 20 RFP):**
   - **Required inputs:** *Ambient lux, sensor quality, approved occupancy count, time, approved minimum service profile, ramp and dimming bounds.*
   - **Ghi chú phạm vi:** *"Occupancy means approved aggregate activity counts, not personal identification."* (Số liệu hiện diện mang tính tổng hợp mật độ lưu thông qua khu vực — ví dụ lượng xe hoặc người đi qua — không thu thập định danh cá nhân/biển số).
5. **Kết luận áp dụng vào sa bàn & báo cáo:**
   - Trong tài liệu tiếng Anh không ghi từ "vehicle/car" trực tiếp mà dùng chuẩn công nghiệp **`occupancy` / `approved occupancy count`** (*sự hiện diện / mật độ hoạt động lưu thông*).
   - Khi thiết kế ngoài thực tế hoặc trên sa bàn mô hình, việc dùng cảm biến (PIR, Radar, hoặc cảm biến từ Hall/Reed khi có xe mô hình đi qua) để kích hoạt tăng độ sáng đèn từ mức nền tiết kiệm (ví dụ 30%) lên mức phục vụ (80%–100%) là hoàn toàn đúng chuẩn **LGT 04 & AI 01** của đề tài.

---

## 3. KỊCH BẢN DEMO TỔNG HỢP SPRINT 4 (CHIẾU SÁNG + MÀN HÌNH LED NGOÀI TRỜI)

1. **Phần 1 — Chiếu sáng thông minh thích ứng (Smart Street Lighting — LGT 02, LGT 04, AI 01):**
   - Điều khiển theo lịch biểu & cảm biến ánh sáng BH1750 (`Ambient lux < ngưỡng tối` $\rightarrow$ bật nền 30%).
   - Khi phát hiện phương tiện/hiện diện (`Occupancy` qua cảm biến từ) $\rightarrow$ tăng sáng mượt mà (`Ramp rate` 2–5s) lên 100%, sau đó giảm về ngưỡng an toàn tối thiểu.
   - Điều khiển thủ công / nhóm trực tiếp từ Web Console (`Dimming Slider`) với độ trễ phản hồi `< 1.5 giây`.
2. **Phần 2 — Quản trị & Phát nội dung LED ngoài trời (DSP 02–04, DSP 08):**
   - Tạo nội dung (Author) $\rightarrow$ Duyệt đa tầng tách quyền (Approver $\neq$ Author) $\rightarrow$ Lập lịch phát (Scheduled).
   - Kích hoạt **Emergency Broadcast Override** với xác thực 2FA TOTP và tự động hết hạn theo TTL.
3. **Phần 3 — Giám sát năng lượng & Cảnh báo dị thường AI (LGT 05–06, AI 02):**
   - Hiển thị công suất tiêu thụ theo thời gian thực trên TimescaleDB và cảnh báo sự cố F01–F04 trên Web Console.
