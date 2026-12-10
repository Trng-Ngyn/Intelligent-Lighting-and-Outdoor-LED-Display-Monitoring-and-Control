# W6-ML · ghi chú tích hợp

- `docker-compose.staging.yml` quản lý `ai-inference` và `ai-telemetry-adapter`. Hai dịch vụ nằm trên mạng Compose `data`. Inference trả trạng thái model tại `/health`, adapter báo tình trạng MQTT và bộ đếm tại `/healthz`.
- Adapter dùng cùng bộ chuẩn hóa với ingestion, xác thực HMAC trước khi đọc payload, đối chiếu thiết bị đã đăng ký và theo dõi sự cố AT 06. QoS 1 được ACK khi xử lý xong. Backend ghi cảnh báo đã ký bằng khóa chống trùng.
- `004_ai_command_context.sql` phục vụ đối chiếu độ sáng với lệnh được thiết bị nhận. Runtime W6 cấp một chứng chỉ MQTT và một mật khẩu view DB riêng cho adapter.
- `docker-compose.w6-demo.yml` dùng cho project demo, Web HTTP chỉ bind vào loopback. Luồng Staging chuẩn dùng cấu hình HTTPS của dự án.
- `npm ci` và `npm run build` dùng lockfile mới. API đọc cảnh báo chuyển cùng bộ mã AT 06 tới panel Alarms và alias W6-FE.

[Hướng dẫn chạy và nghiệm thu](W6-HUONG-DAN.md) · [Chi tiết bộ mã và dữ liệu](docs/w6-ml/README.md)
