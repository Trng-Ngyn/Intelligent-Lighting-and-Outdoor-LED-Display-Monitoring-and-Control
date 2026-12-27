# W9-BE · Báo Cáo Vận Hành Thực Tế API LED Workflow & Emergency 2FA và Bàn Giao AT 12

> **Ngày lập:** 27/12/2026  
> **Người thực hiện:** Trần Hoài Nguyên Vỹ (Backend Developer)  
> **Phạm vi:** `[W9-BE]` Theo dõi độ ổn định Core REST API giai đoạn Observation, xử lý edge-case luồng duyệt LED (`DSP 02–04`) & Emergency Override 2FA (`DSP 08`), và hoàn thiện tài liệu bàn giao vận hành & xoay vòng credential (`AT 12 Handover`).

---

## 1. Tóm Tắt Các Hạng Mục Đã Hoàn Thành

### 1.1. Xử lý Edge-Case Luồng Duyệt LED (`DSP 02–04`) & Emergency Override (`DSP 08`)
1. **Khắc phục triệt để rủi ro chồng lấn đa màn hình Emergency Override (`src/staging_api/emergency.py` — đối soát QA `SCRUM-53` §3):**
   - Bổ sung lọc trạng thái target đang hoạt động (`t.state IN ('queued', 'sent', 'acknowledged', 'active')`) trong `_enqueue_restore_for_target()`, `_activate_emergency()` và `get_led_display_playback()`.
   - Khi lệnh `E2` ghi đè màn hình `A` của lệnh `E1` (`[A, B]`) và `E2` hết hạn/bị hủy trước `E1`, màn hình `A` lập tức nhận `EMERGENCY_CLEAR` để khôi phục playlist bình thường/fallback mà không bị chặn bởi bản ghi target đã `expired` của `E1`; đồng thời `E1` kết thúc sau đó chỉ khôi phục màn hình `B` (không gửi trùng `EMERGENCY_CLEAR` cho `A`).
2. **Gia cố các edge-case Emergency Override 2FA (`src/staging_api/emergency.py`):**
   - Kiểm tra đồng nhất `targetIds` khi dùng lại `Idempotency-Key` trên `POST /api/v1/emergency/broadcast` (trả `409` nếu khác danh sách màn hình).
   - Chặn race condition hủy lệnh ngay sau mốc `expires_at <= now` sau khi khóa `FOR UPDATE` (`409`).
   - Trả lỗi `403` tường minh và ghi nhật ký `EMERGENCY_2FA_DENIED` khi chỉ gửi 1 trong 2 trường `secondaryUsername`/`secondaryPassword`.
   - Tính sẵn `latencySeconds` cho từng màn hình đích từ `ack_at - activated_at` để Web Operations Console hiển thị chỉ tiêu SLA `< 15s` (DSP 08).
3. **Gia cố Luồng Duyệt LED (`src/staging_api/led_workflow.py`, `src/staging_api/domain.py`):**
   - Áp dụng khóa hàng `SELECT ... FOR UPDATE` (`for_update=True`) cho toàn bộ thao tác ghi `led_contents` (`update`, `validate`, `submit-approval`, `decide`, `publish`, `revoke`) chống race condition khi nhiều vai trò thao tác đồng thời.
   - Đồng bộ `mediaUri`/`mediaType` gốc theo `playlistItems[0]` khi `PATCH /content/{id}` chỉ gửi `playlistItems`.
   - Chuẩn hóa không phân biệt hoa/thường cho `mediaType` và URI scheme trong `evaluate_content_validation()`, đồng thời phòng thủ giá trị `None` trong JSONB `playlist_items` để tránh `TypeError` (500).
   - Kiểm tra xung đột `scheduleMode`/`requestedStartAt` khi tái sử dụng `Idempotency-Key` trên `publish` (`409`) và bổ sung audit từ chối `CONTENT_PUBLISH_BLOCKED` khi hết hạn ngay trước bước phát.
   - Giới hạn cận trên `page <= 100000` trên `/api/v1/content` và `/api/v1/assets` tránh tràn số `OverflowError` (500).

### 1.2. Gia Cố Tiêu Chí 0 Lỗi 5xx, Tương Thích W9-FE & Giám Sát Observation
1. **Chống lỗi 5xx tiềm ẩn & tương thích W9-FE:**
   - `src/staging_api/controls_api.py`: Chuẩn hóa `start_time`/`end_time` sang UTC bằng `utc_dt()` trên `/api/v1/analytics/telemetry/operations-series` (tránh `TypeError` 500 khi trộn timestamp có/không múi giờ); bổ sung trường `is_demo` từ `lighting.ingestion_bindings` vào `GET /api/v1/assets` và `GET /api/v1/assets/{asset_id}` đáp ứng ghi chú Observation của `docs/w9-fe/TEST_REPORT.md`.
   - `src/staging_api/http_runtime.py`: Kiểm tra đầy đủ MRO ngoại lệ, map `SerializationFailure`/`DeadlockDetected` (`40001`/`40P01`) -> `409 CONFLICT` và `LockNotAvailable` (`55P03`) -> `503 SERVICE_UNAVAILABLE`.
   - `src/backend/app/routers/auth.py` & `core/security.py`: Kiểm tra `is_active` ngay khi gọi `/api/v1/auth/refresh` (thu hồi phiên tức thì khi khóa tài khoản theo quy trình xoay vòng credential AT 12), chuẩn hóa so sánh `expires_at` UTC và bọc lỗi parse form trả `422`.
   - `src/staging_api/dispatcher.py`: Chặn poison-pill MQTT (bản tin JSON không phải object, `command_id` không phải UUID, `source_time` sai định dạng ISO) để không bao giờ làm nghẽn vòng lặp ACK; xử lý đúng trạng thái `failed` khi player báo `emergency_clear` thất bại.
2. **Đo lường & Cảnh báo 5xx thời gian thực:**
   - `src/staging_api/http_runtime.py` & `main.py`: Bổ sung `ApiMetricsTracker` (đếm `pccom_http_requests_total`, `pccom_http_responses_total{status_class}`, `pccom_http_errors_5xx_total`, `pccom_http_unhandled_exceptions_total`, `pccom_api_uptime_seconds`, `pccom_db_connected`), ghi log cấu trúc `API_5XX ... correlation_id=...` mỗi khi có trạng thái `>= 500`, và bảo vệ `/metrics` không chết scrape khi DB gián đoạn.
   - `deploy/staging/monitoring/alerts.yml` & `overview.json`: Bổ sung cảnh báo Prometheus `CoreApi5xxDetected`, `DatabaseConnectionLost` và panel Grafana `API 5xx errors`.
   - `tools/staging/observe_api_health.py`: Công cụ CLI dùng thuần thư viện chuẩn Python để kiểm tra `/health`, `/metrics`, Prometheus, Loki, log container xuất ra tệp và chuỗi băm `SEC 04`, tự động xuất báo cáo JSON/Markdown xác nhận tiêu chí **0 lỗi 5xx**.

### 1.3. Tài Liệu Bàn Giao Vận Hành Backend & Xoay Vòng Credential (AT 12)
- Tạo mới sổ tay vận hành chuẩn bàn giao: [`BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md`](BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md) (thao tác toàn bộ luồng REST API, giám sát log/5xx Observation, quy trình xoay vòng chi tiết cho 9 nhóm credential/chứng chỉ và checklist bàn giao AT 12).
- Đồng bộ đặc tả OpenAPI 3.0.3: [`SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml`](SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml) (`is_demo`, `fault_code`, `brightness`, `power_w`, `last_seen`, `source_time`, `latencySeconds`, `page <= 100000`) và chỉ mục [`SCRUM-19/README.md`](SCRUM-19/README.md).

---

## 2. Kết Quả Kiểm Thử & Bằng Chứng Xác Nhận

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Bằng chứng |
| :--- | :--- | :--- | :--- |
| Kiểm thử hồi quy W9 (`test_w9_be_operations_and_edge_cases.py`) | `python -m unittest -v tests/test_w9_be_operations_and_edge_cases.py` | **7/7 PASS**, 0 lỗi 5xx trên toàn bộ traffic nghiệp vụ & edge-case | [`w9-be-tests.txt`](evidence/w9-be-tests.txt) |
| Kiểm thử tích hợp E2E W8 + SEC 04 Audit (`test_w8_e2e_integration_and_audit.py`) | `python -m unittest -v tests/test_w8_e2e_integration_and_audit.py` | **4/4 PASS** | [`w9-be-tests.txt`](evidence/w9-be-tests.txt) |
| Kiểm thử hợp đồng W7 (`test_w7_led_workflow_and_emergency.py`) | `python -m unittest -v tests/test_w7_led_workflow_and_emergency.py` | **16/17 PASS**, 1 skipped (`jsonschema` không cài sẵn cục bộ) | [`w9-be-tests.txt`](evidence/w9-be-tests.txt) |
| Kiểm thử QA SCRUM-53 (`test_qa_scrum53_*.py`) | `python -m unittest -v tests/test_qa_scrum53_*.py` | **13/13 PASS** (19/19 subtests PASS) | [`w9-be-tests.txt`](evidence/w9-be-tests.txt) |
| Kiểm tra Observation Zero-5xx (`observe_api_health.py`) | Quét 171 lượt gọi ASGI thực tế qua W8 + W9 routers & middleware | **PASS** — 149 phản hồi 2xx, 22 phản hồi 4xx dự kiến, **0 lỗi 5xx**, 0 unhandled exceptions | [`w9-be-observation-audit.md`](evidence/w9-be-observation-audit.md) · [`w9-be-observation-audit.json`](evidence/w9-be-observation-audit.json) · [`w9-be-metrics-snapshot.prom`](evidence/w9-be-metrics-snapshot.prom) |
| Biên dịch Python & Xác thực YAML/JSON | `py_compile`, `yaml.safe_load`, `json.loads`, `tools/run_ci_tests.py syntax` | **PASS** (13 tệp Python, OpenAPI 3.0.3, `alerts.yml`, `overview.json`, `schemas.json`) | — |

> **Phạm vi và giới hạn xác nhận trung thực:**
> - Toàn bộ kết quả kiểm thử và bằng chứng tại `docs/backend/evidence/` được thực thi cục bộ (Python 3.13 trên Windows, không có Docker Engine / TimescaleDB / Mosquitto thật hoặc truy cập SSH trực tiếp tới VM Azure Staging trong phiên này).
> - Nhánh phát hành **`SCRUM70`** chứa đầy đủ mã nguồn vá edge-case, giám sát 5xx, công cụ `observe_api_health.py` và tài liệu bàn giao vận hành **AT 12** để mở Pull Request hợp nhất lên `main` và xác nhận GitHub Actions CI.
> - Để đóng hoàn toàn bằng chứng Observation thực tế 7 ngày/30 ngày trên môi trường Azure Staging, Technical Lead và Backend chạy `tools/staging/observe_api_health.py` trực tiếp đối với VM Staging theo hướng dẫn tại mục 3.1 của [`BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md`](BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md).
