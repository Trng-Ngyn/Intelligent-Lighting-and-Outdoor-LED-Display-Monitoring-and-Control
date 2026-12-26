# SCRUM-38 — Biên bản đo kiểm cụm đèn LED (Template)

> Chỉ điền sau khi thực hiện phép đo trên phần cứng thật. Không sao chép kết quả simulator vào cột đo thực tế.

## 1. Thông tin lần kiểm thử

| Trường | Giá trị |
|---|---|
| Ngày/giờ | TBD |
| Người thực hiện | Nguyễn Tấn Vượng |
| Commit / firmware version | TBD |
| ESP32 board / revision | TBD |
| LED Driver model / serial | TBD |
| Driver type | DALI DT6 / PWM-to-0–10V / khác: TBD |
| DALI Master / converter model | TBD |
| NTC model, R25, Beta | TBD |
| Nhiệt kế tham chiếu / thiết bị đo | TBD |
| Nguồn và tải LED | TBD |
| Backend được chọn | DALI / PWM_0_10V |

## 2. Sơ đồ và kiểm tra trước khi cấp nguồn

- Ảnh sơ đồ đấu nối: TBD
- Ảnh setup thực tế: TBD
- GPIO, polarity, isolation, nguồn bus / DIM wiring: TBD
- Đã kiểm tra datasheet và rating: YES / NO
- Đã xác nhận output OFF khi boot: YES / NO
- Ghi chú an toàn: TBD

## 3. Lệnh dimming từ Web Console / MQTT

| Lần | Target (%) | Command ID | Latency (ms) | Mức sáng đo/quan sát | Output feedback | Pass/Fail |
|---:|---:|---|---:|---|---|---|
| 1 | 0 | TBD | TBD | TBD | TBD | PENDING |
| 2 | 25 | TBD | TBD | TBD | TBD | PENDING |
| 3 | 50 | TBD | TBD | TBD | TBD | PENDING |
| 4 | 75 | TBD | TBD | TBD | TBD | PENDING |
| 5 | 100 | TBD | TBD | TBD | TBD | PENDING |

## 4. Fade Time/Rate

| Test | Start (%) | Target (%) | Cấu hình Fade (s) | Thời gian đo (s) | Flicker / overshoot | Pass/Fail |
|---|---:|---:|---:|---:|---|---|
| Fade up | 0 | 100 | 4 | TBD | TBD | PENDING |
| Fade down | 100 | 30 | 4 | TBD | TBD | PENDING |
| Fade step | 30 | 70 | 3 | TBD | TBD | PENDING |

## 5. Thermal Derating / Shutdown

| Nhiệt độ tham chiếu (°C) | Nhiệt độ firmware (°C) | Target trước (%) | Target sau (%) | Relay/output state | Pass/Fail |
|---:|---:|---:|---:|---|---|
| 74 | TBD | 80 | 80 | TBD | PENDING |
| 76 | TBD | 80 | 64 | TBD | PENDING |
| 89 | TBD | 80 | 64 | TBD | PENDING |
| 91 | TBD | 80 | 0 | TBD | PENDING |

Recovery dưới 75°C liên tục 300 giây: PENDING. Timer reset khi nhiệt độ ≥75°C: PENDING.

## 6. Offline Fallback

| Lần | Clock valid | Thời gian mất MQTT (s) | Lịch dự kiến (%) | Output quan sát/đo (%) | Reconnect behavior | Pass/Fail |
|---:|---|---:|---:|---:|---|---|
| 1 | YES | 301 | TBD | TBD | TBD | PENDING |
| 2 | NO | 301 | HOLD last valid | TBD | TBD | PENDING |

## 7. Bằng chứng

| Loại bằng chứng | Tên file / đường dẫn | Ghi chú |
|---|---|---|
| Serial log (đã loại secret) | TBD | TBD |
| MQTT capture (đã loại secret) | TBD | TBD |
| Ảnh đấu nối | TBD | TBD |
| Video/đồ thị Fade | TBD | TBD |
| Log nhiệt / NTC / relay | TBD | TBD |
| Log offline / reconnect | TBD | TBD |

## 8. Kết luận

- Tổng số test PASS: TBD
- Tổng số test FAIL: TBD
- Tổng số test NOT RUN: TBD
- Lỗi / giới hạn còn lại: TBD
- Kết luận nghiệm thu: PASS / PARTIAL / FAIL / NOT RUN
- Người xác nhận: TBD
