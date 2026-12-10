# Hợp đồng W6-ML

[Cách chạy demo và Staging](../../W6-HUONG-DAN.md) · [Kết quả kiểm thử](../../reports/w6_validation_status.md)

## Luồng Staging

1. Thiết bị/gateway gửi bản tin MQTT v5 ở `telemetry/v1/{field_site}/{device_type}/{device_code}` qua mTLS. User Properties gồm `correlation_id`, `ts_ms` và `signature`. Ký trên đúng bytes payload gửi đi.
2. `ai-telemetry-adapter` đối chiếu registry, xác thực chữ ký và dùng bộ chuẩn hóa ingestion. Adapter nhận dạng canonical `schema_version: 1` cùng `message_type` và UUID, hoặc dạng ESP32 legacy có mã thiết bị, version chuỗi và epoch `source_time` trên topic đã đăng ký.
3. Adapter gửi ngữ cảnh `at06-v1` tới `POST /api/v1/ai/predict-anomaly`. Dữ liệu phản hồi lệnh lấy từ view DB qua tài khoản `pccom_ai` có quyền đọc view.
4. AI trả mã AT 06. Adapter phát cảnh báo có ký lên `alerts/v1`. Backend ghi vào `lighting.ai_alerts`, chống trùng theo asset, bản tin và mã. Web đọc dữ liệu có xác thực tại `GET /api/v1/console/ai-alerts`. W6-FE cũng có thể cấu hình đọc `GET /api/v1/alerts`.

| Mã | Điều kiện phát hiện |
|---|---|
| F01 | Relay báo ON, mức dimming đã xác nhận lớn hơn 0%, điện áp hoặc dòng điện bằng 0 |
| F02 | Thiết bị đã ACK lệnh, và hai số đo độ sáng mới đứng yên, lệch mức được yêu cầu sau thời gian chờ một chu kỳ heartbeat, tối thiểu 5 giây. Dung sai là 2 điểm phần trăm. |
| F03 | Nhiệt độ vận hành đo được cao hơn 75°C liên tục quá 300 giây. Cửa sổ bắt đầu lại khi thiếu số đo hợp lệ hoặc khoảng cách mẫu vượt hai chu kỳ heartbeat. |
| F04 | Adapter đã quan sát thiết bị và không nhận telemetry/heartbeat mới trong hơn 180 giây khi MQTT đang kết nối. |

AT 06 dùng các số đo scalar có `quality: measured`. ESP32 legacy có `relay_state` boolean được chuẩn hóa thành `is_on`. IoT/DE cần xác nhận nguồn đo trên thiết bị thật. Dữ liệu mô phỏng vẫn có ích để kiểm tra đúng đường đi.

## Dữ liệu model và đầu ra API

[Ví dụ telemetry có đủ vector](examples/telemetry.ai_features_v1.example.json) cho thấy khối tùy chọn `metrics.ai_features_v1` phiên bản `1.0.0`. Chỉ đưa vào các feature có cùng ý nghĩa và đơn vị với W3. Khi có vector đầy đủ, AI chạy hai model và trả `model_features_used`, `model_anomaly` và `anomaly_score`. `fault_code` và `is_anomaly` của `at06-v1` biểu diễn sự cố AT 06 được xác định. API W5 dùng mẫu phẳng vẫn trả các mã W3 và tín hiệu bất thường như trước, với `taxonomy: w3-ml-v1`.

Adapter gom một cảnh báo cho mỗi đợt liên tục của mã chính. Cửa sổ quá nhiệt, lần nhận cuối và trạng thái đợt trong adapter được xây dựng từ telemetry của lần chạy hiện tại. Kiểm tra khởi động lại cùng IoT/QA khi nghiệm thu Staging.
