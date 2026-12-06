# Đề xuất hợp đồng API cảnh báo dị thường F01–F04

**Trạng thái:** ĐỀ XUẤT, chưa có trong Backend Staging. Cần Backend + ML Developer xác nhận hoặc điều chỉnh.
**Người đề xuất:** Frontend Developer (W6-FE) · **Liên quan:** `docs/ai/FAULT_TAXONOMY.md`

## 1. Vì sao cần tài liệu này

Yêu cầu tuần 6 là hiển thị cảnh báo F01–F04 từ AI Inference Service. Đã rà soát gói Backend Staging Complete, repo `code.zip`, hai file OpenAPI (SCRUM-19) và migration 001/002: **không có endpoint, bảng, schema hay mã nào cho cảnh báo AI**. `FAULT_TAXONOMY.md` chỉ định nghĩa 4 loại lỗi và tiêu chí đánh giá mô hình.

Frontend đã làm xong màn hình theo hợp đồng dưới đây. Cho đến khi backend có endpoint, màn hình hiển thị rõ "Backend chưa có API cảnh báo" và **không hiển thị dữ liệu giả**.

## 2. Endpoint

```
GET /api/v1/alerts
Authorization: Bearer <access_token>
```

| Tham số | Bắt buộc | Mô tả |
| --- | --- | --- |
| `tenant_id`, `site_id` | Với user không phải ADMIN | Giống `/assets` (cũng nhận header `X-Tenant-Id`, `X-Site-Id`) |
| `limit` | Không | Frontend gửi 200. Gợi ý mặc định 100, tối đa 500 |
| `asset_id`, `fault_code`, `status`, `since` | Không | Frontend hiện lọc phía client; backend có thể bổ sung sau |

Quyền: mọi role đã đăng nhập có quyền đọc (ADMIN, OPERATOR…). Thứ tự gợi ý: `detected_at` giảm dần.

## 3. Phản hồi 200

```json
{
  "items": [
    {
      "alert_id": "0b6c1c0e-6f0e-4d5e-9b0a-1f4f2f0a9c11",
      "tenant_id": "…",
      "site_id": "…",
      "asset_id": "…",
      "device_id": "…",
      "fault_code": "F03",
      "severity": "warning",
      "status": "open",
      "detected_at": "2026-11-30T09:41:07Z",
      "resolved_at": null,
      "confidence": 0.91,
      "model_version": "anomaly-v0.3.1",
      "message": "Nhiệt độ 78°C liên tục trên 5 phút"
    }
  ]
}
```

| Trường | Kiểu / giá trị | Ghi chú |
| --- | --- | --- |
| `alert_id` | UUID | Duy nhất, ổn định giữa các lần gọi |
| `asset_id` | UUID | Phải khớp `asset_id` trong `/assets` để hiện mã đèn, vị trí và vòng cảnh báo trên bản đồ |
| `fault_code` | `F01` \| `F02` \| `F03` \| `F04` | Mã khác vẫn được hiển thị nguyên văn là "ngoài danh mục" |
| `severity` | `info` \| `warning` \| `critical` | Thiếu thì hiển thị "—" |
| `status` | `open` \| `acknowledged` \| `resolved` | `resolved` được coi là hết hiệu lực. Thiếu `status`: có `resolved_at` thì là đã xử lý, không thì là đang mở |
| `detected_at`, `resolved_at` | ISO 8601 UTC, hậu tố `Z` | |
| `confidence` | số 0..1 | Frontend hiển thị phần trăm (cũng chấp nhận 0..100) |
| `model_version`, `message` | chuỗi | `message` ngắn, tiếng Việt, hiển thị trực tiếp |

Frontend chấp nhận cả mảng trần `[...]` thay cho `{items: [...]}`. Phản hồi sai hình dạng sẽ báo lỗi hợp đồng thay vì hiện "không có cảnh báo".

## 4. Hành vi của frontend

| Phản hồi backend | Giao diện |
| --- | --- |
| 200 | Bảng cảnh báo, đếm theo F01–F04, huy hiệu trên menu, vòng cam trên marker đèn có cảnh báo đang hiệu lực |
| 404 / 405 / 501 | Thông báo "chưa có API cảnh báo AI", dừng polling (bấm Làm mới để thử lại) |
| Lỗi khác (401 tự refresh, 403, 5xx, mất mạng) | Hiện thông báo lỗi kèm mã HTTP, tiếp tục polling mỗi 10 giây |

Đổi đường dẫn mà không sửa code: đặt `VITE_ALERTS_PATH` trong `.env` của frontend.

## 5. Gợi ý lưu trữ (để Backend/ML quyết định)

Bảng `lighting.anomaly_alerts` với các cột tương ứng mục 3, khóa chính `alert_id`, chỉ mục `(tenant_id, site_id, status, detected_at DESC)` và `(asset_id, detected_at DESC)`. Cần thống nhất AI Inference Service ghi trực tiếp vào DB hay gửi qua MQTT cho backend ghi.

## 6. Câu hỏi cần chốt

1. **Ai ghi cảnh báo và ghi bằng đường nào?** (DB trực tiếp hay MQTT → backend). Ảnh hưởng độ trễ hiển thị.
2. **F04 so với trạng thái Mất kết nối hiện có.** `FAULT_TAXONOMY.md` định nghĩa F04 là quá 180 giây không có heartbeat, còn `/assets` hiện coi đèn mất kết nối khi quá 2× `heartbeat_s` (120 giây nếu heartbeat 60 giây). Hai ngưỡng lệch nhau; cần chọn một nguồn sự thật để bản đồ và danh sách cảnh báo không mâu thuẫn.
3. **F01 so với mã lỗi driver hiện có trong telemetry.** Backend đang dùng `details.fault_code` khác rỗng để đặt trạng thái Lỗi (đỏ) trên `/assets`. Cảnh báo F01 và trạng thái Lỗi có phải cùng một sự kiện, hay hai nguồn độc lập?
4. **Có cần luồng xác nhận (acknowledge) và đóng cảnh báo?** Hiện frontend chỉ đọc. Nếu cần, bổ sung `PATCH /api/v1/alerts/{id}`.
5. **Có cần đẩy thời gian thực (SSE/WebSocket)?** Hiện frontend poll 10 giây.
