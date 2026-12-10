# W6 – API bật/tắt đèn (ON/OFF)

## Nội dung
- `src/staging_api/main.py`: thêm `POST /api/v1/console/switch`, giữ nguyên Dimming/Scheduler.
- `src/staging_api/dispatcher.py`: đóng gói và publish hành động `SWITCH` qua MQTT; northbound dùng action `set_power`.
- `src/edge_simulator/simulator_device.py`: xử lý relay ON/OFF và khôi phục mức sáng trước khi OFF; giữ `clock_quality="synced"` cho telemetry của Simulator.
- `database/migrations/002_add_switch_command_columns.sql`: thêm `action` và `switch_on` vào `lighting.staging_commands`.

## Áp dụng
1. Sao lưu ba file hiện tại:
   - `src/staging_api/main.py`
   - `src/staging_api/dispatcher.py`
   - `src/edge_simulator/simulator_device.py`
2. Giải nén ZIP vào thư mục gốc repo và chọn ghi đè các file Python.
3. Mở PowerShell tại thư mục gốc repo, chạy migration:

```powershell
Get-Content .\database\migrations\002_add_switch_command_columns.sql -Raw |
  docker exec -i pccom-staging-timescaledb-1 psql -U postgres -d pccom_staging

if ($LASTEXITCODE -ne 0) { throw "Migration thất bại; chưa restart API." }
```

4. Rebuild/restart API sau khi xác nhận migration thành công:

```powershell
docker compose up -d --build api
```

5. Nếu Simulator đang chạy, nhấn `Ctrl+C` ở cửa sổ Simulator, sau đó khởi động lại theo lệnh chạy Simulator đã dùng trước đây. Không cần thay đổi certificate hay signing secret.

## API mới
`POST /api/v1/console/switch`

Bật:
```json
{
  "asset_ids": ["44444444-4444-4444-8444-444444444444"],
  "on": true
}
```

Tắt:
```json
{
  "asset_ids": ["44444444-4444-4444-8444-444444444444"],
  "on": false
}
```

Cần gửi header `Authorization: Bearer <access_token>` và `Idempotency-Key: <chuỗi duy nhất>`.

## Trạng thái command
- `executed`: thiết bị đã ACK và báo đã thực thi SWITCH.
- `verified`: chỉ dùng cho Dimming có telemetry đo được khớp mức sáng; SWITCH không bị xác nhận nhầm bằng cách so sánh `dimming_pct`.

## Phạm vi kiểm thử
Bản Simulator khôi phục mức sáng trước đó khi nhận SWITCH ON sau SWITCH OFF. `clock_quality="synced"` chỉ được đặt cho Virtual Edge Simulator dùng đồng hồ hệ thống; không áp dụng mặc định cho firmware ESP32 thật. Việc chạy qua Simulator không thay thế kiểm thử trên bo mạch ESP32 vật lý.
