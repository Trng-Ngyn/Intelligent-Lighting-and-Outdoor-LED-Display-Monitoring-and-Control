# SCRUM-28 — Biên bản kiểm thử phần cứng (Template)

**Trạng thái ban đầu:** PENDING / NOT RUN — chưa có mạch/driver thật để đo.  
**Người thực hiện:** Nguyễn Tấn Vượng  
**Ngày kiểm thử:** Chưa thực hiện.

> Không chuyển trạng thái sang PASS nếu chưa có kết quả đo và bằng chứng thật. Host/simulator test phải ghi riêng, không thay thế Hardware Test.

## 1. Thiết bị thực tế

| Thiết bị | Hãng/model | Thông số | Serial/ghi chú |
|---|---|---|---|
| ESP32 | | | |
| DALI Master / Opto-Isolated | | | |
| PWM-to-0–10V Converter | | | |
| LED Driver | | | |
| LED Load | | | |
| NTC | | R25= / Beta= | |
| Relay module | | Active HIGH/LOW | |
| DMM / Lux meter | | | |

## 2. Sơ đồ đấu nối thực tế

Chèn ảnh sơ đồ và ảnh đấu nối sau khi Lab xác nhận an toàn.

## 3. Kết quả kiểm thử

| ID | Test | Giá trị đặt | Giá trị đo | Kết quả | Evidence path |
|---|---|---:|---:|---|---|
| HW-01 | PWM-to-0–10V | 0% | | PENDING | |
| HW-02 | PWM-to-0–10V | 25% | | PENDING | |
| HW-03 | PWM-to-0–10V | 50% | | PENDING | |
| HW-04 | PWM-to-0–10V | 75% | | PENDING | |
| HW-05 | PWM-to-0–10V | 100% | | PENDING | |
| HW-06 | Fade Up | 0→100%, 4s | | PENDING | |
| HW-07 | Fade Down | 100→0%, 4s | | PENDING | |
| HW-08 | Thermal Derating | >75°C | | PENDING | |
| HW-09 | Thermal Shutdown | >90°C | | PENDING | |
| HW-10 | Offline Fallback | >300s | | PENDING | |
| HW-11 | DALI Arc Power | 1/85/126/170/195/229/254 | | PENDING | |

## 4. Sự cố và xử lý

| Thời điểm | Hiện tượng | Nguyên nhân | Cách xử lý | Trạng thái |
|---|---|---|---|---|
| | | | | |

## 5. Kết luận

- Software/host tests: xem `SCRUM-28_TEST_REPORT.md`.
- Hardware tests: PENDING cho tới khi có thiết bị và số đo thực tế.
- Người kiểm thử:
- Người xác nhận Lab:
