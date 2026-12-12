# Bằng chứng kiểm thử W7-DE · SCRUM-49

Người phụ trách Lê Tiến Công. Ngày kiểm thử 12/12/2026.

Môi trường là Docker local với project `pccom-w7-be`, TimescaleDB `pccom_staging` và dữ liệu mô phỏng. Checkout kiểm thử lấy từ `origin/SCRUM50`, nhánh Backend tuần 7 của Vỹ. Kết quả dưới đây ghi nhận phạm vi kiểm thử local. [PR Backend tuần 7](https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control/pull/28)

## 1. Telemetry LED và cảnh báo AI

AI inference và telemetry adapter đạt trạng thái `Healthy`. `verify_w6.py` chạy trong project Docker W7 và kết nối tới API W7. Cả F01–F04 đều PASS. F04 chạy đủ khoảng im lặng 180 giây.

Truy vấn `lighting.ai_alerts` đối soát theo cặp `fault_code` và `source_message_id`. Mỗi ca thử có đúng một bản ghi khớp.

| Ca thử | Thiết bị | `source_message_id` | Số bản ghi khớp |
| --- | --- | --- | ---: |
| F01 | `W5_LIGHT_001` | `ff04d512-4545-49f6-88d2-d8d7b95467e6` | 1 |
| F02 | `W5_LIGHT_002` | `ac458f08-9cf0-4d68-86e6-7a773a1c17be` | 1 |
| F03 | `W5_LED_001` | `e13452a7-fab3-48e5-bae2-d4ec89c164de` | 1 |
| F04 | `W5_LED_001` | `6143aaa6-f82f-48d0-a67f-601b88a3188f` | 1 |

Trong thời gian chờ F04, hai đèn `W5_LIGHT_001` và `W5_LIGHT_002` cũng ngừng gửi telemetry. Mỗi đèn có thêm một cảnh báo F04 gắn với ID của lần liên lạc cuối. Vì vậy, truy vấn theo bốn ID trả về sáu cảnh báo, gồm bốn bản ghi khớp ca thử và hai bản ghi F04 của hai đèn.

Truy vấn lịch sử điện năng của `W5_LED_001` trả về một nhóm giờ đã tổng hợp từ `lighting.energy_led_hourly`. Lệnh refresh thủ công báo view đã cập nhật. Kết quả này xác nhận API đọc được dữ liệu điện năng LED trên stack W7.

## 2. Đối soát lịch sử phát playlist

`verify_w7.py` trả về `w7_staging_acceptance=PASS`. Đối soát lần phát hành, màn hình nhận và lệnh `activate_manifest` qua `lighting.led_publications`, `lighting.led_publication_targets` và `lighting.led_commands`.

| `publication_id` | Thiết bị | Trạng thái khi đọc | ACK của trình phát | `ack_at` (UTC) |
| --- | --- | --- | --- | --- |
| `87432092-fe54-4991-aea0-9414c8c158b1` | `W5_LED_001` | `expired` | `ACTIVE` | 08:48:20.841569 |
| `00ec6a49-10af-4d65-bd14-529d1ba99498` | `W5_LED_001` | `active` | `ACTIVE` | 08:48:11.437387 |

**2/2 lần phát hành mô phỏng có ACK và thời điểm ACK trong TimescaleDB.** Bản ghi đã hết hạn vẫn cho phép tra lại ACK của lần kích hoạt.

## 3. Đo thời gian phản hồi API

Đo HTTP trong mạng Docker bằng tài khoản demo được cấp quyền. Mỗi API có một lượt khởi động và 20 lượt đo tuần tự. Phép đo dùng dữ liệu đã lưu và bao gồm thời gian nhận, đọc JSON phản hồi. P95 lấy theo hạng gần nhất.

| Truy vấn | Endpoint | Dòng trả về | Số lượt | P95 | Cao nhất | Dưới 200 ms local |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Lịch sử cảnh báo | `GET /api/v1/alerts?limit=50` | 6 | 20 | 28,64 ms | 28,74 ms | Đạt |
| Lịch sử điện năng LED | `GET /api/v1/console/assets/{asset_id}/history?hours=24` | 1 nhóm giờ | 20 | 35,79 ms | 37,36 ms | Đạt |

Kích thước dữ liệu đo là sáu cảnh báo và một nhóm giờ trên Docker local. Nếu nhóm yêu cầu nghiệm thu trên Cloud Staging, lặp lại phép đo với dữ liệu của môi trường đó. [Mã API dùng để đo](https://github.com/Trng-Ngyn/Intelligent-Lighting-and-Outdoor-LED-Display-Monitoring-and-Control/blob/SCRUM50/src/staging_api/main.py)

## 4. Kiểm tra index, nén và lưu trữ

| Hạng mục | Quan sát trên database local |
| --- | --- |
| Index cảnh báo | Có `ai_alerts_recent_idx` trên `(tenant_id, site_id, received_at DESC)`. Ràng buộc duy nhất bao gồm tenant, site, asset, ID nguồn và mã lỗi. |
| Job tổng hợp điện năng | Có lịch refresh theo giờ, ngày và tháng cho LED và đèn đường, với `scheduled = t`. |
| Nén telemetry LED | Lúc kiểm tra catalog, `telemetry_led` có `compression_enabled = f`. |
| Retention dữ liệu LED | Lúc kiểm tra catalog, chưa thấy job retention cho telemetry LED hoặc bảng tổng hợp LED. Job dọn lịch sử thực thi job là cấu hình riêng của TimescaleDB. |

Phụ lục C của PCCOM RFP nêu mặc định 90 ngày online cho telemetry chi tiết và 24 tháng cho dữ liệu tổng hợp. Bằng chứng phát được giữ 24 tháng theo điều kiện quyền sử dụng và lưu giữ pháp lý. Dùng các mốc này khi đối chiếu cấu hình áp dụng cho Cloud Staging.

## 5. Lặp lại kiểm thử tích hợp

Chạy trên stack demo W7 đã khởi động, trong PowerShell có `$w7Run` trỏ tới các tệp Compose của project `pccom-w7-be`.

```powershell
docker compose @w7Run --profile test run --rm -T verify python tools/staging/verify_w7.py
docker compose @w7Run --profile test run --rm -T -e API_BASE_URL=http://api:8000/api/v1 verify-w6 python tools/staging/verify_w6.py
```

Đối soát lại các ID nguồn in ra từ lần chạy mới. Với phép đo HTTP, dùng thứ tự đăng nhập, kiểm tra có dữ liệu, chạy một lượt khởi động rồi đo 20 lượt cho từng endpoint ở mục 3.

## 6. Bàn giao SCRUM-49

- Gắn báo cáo cùng ảnh kết quả playlist, đối soát bốn cặp cảnh báo và log benchmark vào SCRUM-49 hoặc PR W7-DE để nhóm review. Lưu các tệp runtime xác thực ở môi trường kiểm thử.
- Nếu nhóm yêu cầu bằng chứng trên Cloud Staging, phối hợp Hào lặp lại đối soát, đo hai API và kiểm tra cấu hình nén, retention đang chạy. Ghi số bản ghi trong cửa sổ truy vấn cùng thời gian P95, thời gian cao nhất và trạng thái các job.
