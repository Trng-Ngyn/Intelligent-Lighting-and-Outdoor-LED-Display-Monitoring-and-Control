# Tài Liệu Hướng Dẫn Vận Hành Core REST API & Xoay Vòng Credential (AT 12 Handover)

> **Mã công việc:** `[W9-BE]` — Hỗ trợ vận hành thực tế API LED Workflow & Emergency 2FA, bổ sung tài liệu hướng dẫn vận hành Backend (AT 12)  
> **Người biên soạn:** Trần Hoài Nguyên Vỹ (Backend Developer)  
> **Phạm vi áp dụng:** Core REST API (`src/staging_api/`, `src/backend/app/`), MQTT 5 Outbox Dispatcher, TimescaleDB (`lighting.*`), Nginx TLS Reverse Proxy, Prometheus/Loki/Grafana trên môi trường Cloud Staging (`pccom-staging`).  
> **Tham chiếu đặc tả:** [`CoreAPIOpenAPI_3.0.3.yaml`](SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml) · [`Cloud-Staging-Runbook.md`](../week-07/Cloud-Staging-Runbook.md) · [`Deployment-Rollback-Runbook.md`](../week-08/Deployment-Rollback-Runbook.md) · [`Observation-30-Day-Plan.md`](../week-08/Observation-30-Day-Plan.md)  
> **Tiêu chuẩn đáp ứng:** RFP **AT 12** (Handover & Operations), **DSP 02–04** (LED Approval Workflow), **DSP 07–08 / CTL 03** (Emergency Override & Precedence), **LGT 02 / CTL 01** (Dimming E2E), **SEC 02 / SEC 04** (RBAC, 2FA, Tamper-Evident Audit).

---

## 1. Tổng Quan Kiến Trúc Vận Hành Backend

```mermaid
flowchart LR
    FE["Web Operations Console / Operator CLI"] -->|HTTPS 443 TLS 1.2+| NGINX["Nginx Proxy (web:8443)"]
    NGINX -->|HTTP /api/*| API["Core REST API (api:8000, FastAPI + Uvicorn)"]
    API -->|psycopg + SQLAlchemy| DB[("TimescaleDB (timescaledb:5432, lighting.*)")]
    API -->|mTLS MQTT 5 Outbox| MQTT["Mosquitto Broker (mosquitto:8883)"]
    MQTT -->|Signed commands & ACKs| EDGE["ESP32 Luminaires & LED Players"]
    PROM["Prometheus (127.0.0.1:9090)"] -->|Scrape /metrics 15s| API
    ALLOY["Grafana Alloy"] -->|Docker logs| LOKI["Loki (loki:3100)"]
    GRAFANA["Grafana (127.0.0.1:3000)"] --> PROM
    GRAFANA --> LOKI
```

### 1.1. Thành phần mã nguồn & dịch vụ chính

| Thành phần | Vị trí / Service | Vai trò vận hành |
| :--- | :--- | :--- |
| Core REST API & Outbox | `src/staging_api/` (`api` container) | Xử lý REST API OpenAPI 3.0.3, Middleware `X-Correlation-Id` / chống lỗi 5xx / đếm metrics (`http_runtime.py`), vòng lặp nền `Dispatcher` gửi lệnh MQTT 5 ký số và tự động hết hạn TTL mỗi 1 giây. |
| Xác thực & Phiên | `src/backend/app/routers/auth.py`, `core/security.py` | Cấp phát JWT Access (30 phút) & Refresh Token xoay vòng một lần (7 ngày), đăng ký/xác minh TOTP RFC 6238, thu hồi phiên khi logout hoặc vô hiệu hóa tài khoản. |
| LED Workflow | `src/staging_api/led_workflow.py`, `domain.py` | Máy trạng thái đa tầng `draft -> review -> approved -> scheduled -> active -> expired/revoked`, chặn tự duyệt (DSP 03), hủy hiệu lực duyệt khi sửa (PUB 01), khóa hàng `FOR UPDATE` chống race condition. |
| Emergency 2FA | `src/staging_api/emergency.py` | Phát cảnh báo khẩn cấp bắt buộc xác thực lớp 2 (TOTP hoặc Dual-Control), ưu tiên CTL 03, tự động hết hạn TTL và khôi phục playlist bình thường/fallback (kể cả khi chồng lấn đa màn hình). |
| Kiểm toán bất biến | `src/staging_api/audit.py`, `admin_audit.py` | Chuỗi băm SHA-256 tuyến tính (`prev_hash -> event_hash`) kết hợp trigger `BEFORE UPDATE OR DELETE` chống sửa/xóa (SEC 04). |
| Migration & Quyền DB | `tools/staging/migrate.py`, `database/staging/001..005.sql` | Cấp quyền tối thiểu (least privilege) cho `pccom_api`, `pccom_ingestion`, `pccom_ai`; tách biệt DB admin `postgres`. |
| Công cụ giám sát API | `tools/staging/observe_api_health.py` | Kiểm tra `/health`, `/metrics`, Prometheus, Loki, log cục bộ và chuỗi băm SEC 04; xác nhận tự động tiêu chí **0 lỗi 5xx**. |

### 1.2. Nguyên tắc vận hành bắt buộc
1. **Không bao giờ để lộ secret/private key** vào Git, ảnh chụp màn hình, log lỗi, hoặc đối số dòng lệnh (`ps aux`). Luôn đọc qua Docker secrets (`/run/secrets/*`) hoặc tệp quyền `0400`/`0600`.
2. **Không bao giờ chạy lại `tools/staging/bootstrap.py`** để khởi tạo lại thư mục `.staging/` của môi trường đang chạy (sẽ làm mất Root CA, khóa ký HMAC và phá vỡ kết nối mTLS của toàn bộ thiết bị sa bàn).
3. **HTTP `202 Accepted` không đồng nghĩa thực thi vật lý:** Mọi lệnh Dimming, LED Publish/Revoke, Emergency Override chỉ được xác nhận hoàn tất khi thiết bị phản hồi ACK có chữ ký hợp lệ (và telemetry `clock_quality='synced'`, `quality='measured'` đối với Dimming).
4. **Duy trì chính sách 1 worker trên Staging (`--workers 1`):** `api` chạy kèm luồng nền `Dispatcher` giữ kết nối mTLS `client_id="pccom-web-gateway"`; nếu nhân bản nhiều process cùng `client_id` sẽ gây ngắt kết nối MQTT liên tục.

---

## 2. Hướng Dẫn Thao Tác Core REST API Hàng Ngày

Thiết lập biến môi trường cục bộ qua SSH tunnel (xem `docs/week-07/Cloud-Staging-Runbook.md` mục 8):

```bash
export API_BASE="https://127.0.0.1:18443"
export CA_CERT="/opt/pccom/.staging/ca/ca.crt"   # Hoặc đường dẫn ca.crt đã sao chép về máy vận hành
```

> Lưu ý: Nếu kết nối trực tiếp cổng nội bộ API trên host Staging (`http://127.0.0.1:8000` qua `docker exec`), thay `--cacert "$CA_CERT"` bằng gọi HTTP loopback nội bộ.

### 2.1. Kiểm tra sức khỏe hệ thống (`/health` & `/metrics`)

```bash
# Kiểm tra qua Nginx HTTPS (endpoint công khai trả "ok")
curl --cacert "$CA_CERT" -fsS "$API_BASE/health"

# Kiểm tra trực tiếp trong container API (xác nhận TimescaleDB + MQTT mTLS + bộ đếm 5xx)
sudo docker exec pccom-staging-api-1 python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())"

sudo docker exec pccom-staging-api-1 python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/metrics', timeout=5).read().decode())"
```

**Kỳ vọng trạng thái khỏe mạnh:**
- `/health` trả `HTTP 200` với `{"database": "ok", "mqtt": true}`.
- `/metrics` trả `pccom_db_connected 1`, `pccom_mqtt_connected 1`, và **`pccom_http_errors_5xx_total 0`**.

### 2.2. Đăng nhập, Lấy Scope, Xoay Vòng Token & Đăng Xuất

```bash
# 1. Đăng nhập (chấp nhận application/json hoặc application/x-www-form-urlencoded)
LOGIN_JSON=$(curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"<username>","password":"<password>"}')
export ACCESS_TOKEN=$(echo "$LOGIN_JSON" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
export REFRESH_TOKEN=$(echo "$LOGIN_JSON" | python3 -c "import sys,json; print(json.load(sys.stdin)['refresh_token'])")

# 2. Lấy thông tin người dùng, tenant_id, site_ids, roles, permissions, mfa_enabled
curl --cacert "$CA_CERT" -fsS "$API_BASE/api/v1/auth/me" \
  -H "Authorization: Bearer $ACCESS_TOKEN"

# 3. Cấp mới cặp token (LƯU Ý: Refresh Token cũ bị thu hồi ngay sau khi dùng — bắt buộc lưu cả refresh_token mới)
REFRESH_JSON=$(curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/auth/refresh" \
  -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}")

# 4. Đăng xuất và thu hồi phiên trên máy chủ (HTTP 204)
curl --cacert "$CA_CERT" -fsS -i -X POST "$API_BASE/api/v1/auth/logout" \
  -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

### 2.3. Quản Trị Người Dùng & Phân Quyền RBAC (6 Vai Trò — SEC 02)

| Vai trò | Phạm vi quyền cốt lõi | Lưu ý bắt buộc |
| :--- | :--- | :--- |
| `ADMIN` | Quản trị user/role, vận hành toàn bộ API, đọc/kiểm tra audit log | **Vẫn bị cấm tự phê duyệt** nội dung LED do chính mình tạo (DSP 03). |
| `OPERATOR` | Dimming đèn (`control:lighting:dim`), xuất bản/thu hồi LED, phát & hủy Emergency 2FA | Cần bật TOTP MFA hoặc phối hợp Dual-Control khi phát khẩn cấp. |
| `CONTENT_AUTHOR` | Tạo/sửa/kiểm tra/gửi duyệt nội dung LED (`content:*`, `approval:submit`) | Không thể tự duyệt (`403`) hay xuất bản (`403`). |
| `CONTENT_APPROVER` | Xem hàng chờ, phê duyệt/từ chối (`approval:decide`), thu hồi LED, xác nhận Dual-Control | Phải khác `authorId` của nội dung cần duyệt. |
| `CONTENT_PUBLISHER` | Lập lịch/xuất bản nội dung đã duyệt (`publication:create`), thu hồi LED | Chỉ xuất bản được nội dung ở trạng thái `approved`. |
| `AUDITOR` | Chế độ chỉ đọc toàn bộ tài nguyên + tra cứu/xác minh SHA-256 Audit Log | Mọi thao tác ghi đều trả `403`. |

```bash
export TENANT_ID="<tenant-uuid>"
export SITE_ID="<site-uuid>"

# Tạo tài khoản mới (ADMIN; mật khẩu >= 12 ký tự; enable_mfa=true trả về mfa_secret & otpauth_uri)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/users" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" \
  -H "Content-Type: application/json" \
  -d '{
    "username": "ops_le_minh",
    "password": "<StrongPass_Min12Chars!>",
    "display_name": "Le Minh - NOC Operator",
    "roles": ["OPERATOR"],
    "site_ids": ["'"$SITE_ID"'"],
    "enable_mfa": true
  }'

# Cập nhật lại vai trò hoặc phạm vi site cho người dùng (ADMIN)
curl --cacert "$CA_CERT" -fsS -X PUT "$API_BASE/api/v1/users/<user-uuid>/roles" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" \
  -H "Content-Type: application/json" \
  -d '{"roles": ["OPERATOR", "CONTENT_PUBLISHER"], "site_ids": ["'"$SITE_ID"'"]}'
```

### 2.4. Thiết Lập & Xác Minh 2FA TOTP (RFC 6238)

```bash
# Bước 1: Tạo secret mới (trạng thái mfa_enabled=false cho đến khi verify thành công)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/auth/mfa/enroll" \
  -H "Authorization: Bearer $USER_TOKEN"

# Bước 2: Nhập mã 6 số từ Google Authenticator / Authy để kích hoạt
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/auth/mfa/verify" \
  -H "Authorization: Bearer $USER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mfa_code": "123456"}'
```

> **Cảnh báo bảo mật:** Một `mfa_secret` mới tạo qua `/mfa/enroll` nhưng chưa qua `/mfa/verify` sẽ bị **từ chối `403 INVALID_MFA_CODE`** khi phát Emergency Broadcast.

### 2.5. Quy Trình Duyệt & Xuất Bản Nội Dung LED Đa Tầng (DSP 02–04, PUB 01–04)

Vòng đời chuẩn: `draft -> review -> approved -> scheduled -> active -> expired` (hoặc `revoked`).

```bash
# Bước 1 (CONTENT_AUTHOR): Tạo bản nháp playlist LED (HTTP 201)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/content" \
  -H "Authorization: Bearer $AUTHOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Thong diep An toan Giao thong",
    "mediaUri": "https://cdn.pccom.vn/led/atgt.mp4",
    "mediaType": "video/mp4",
    "fileSizeBytes": 8000000,
    "widthPx": 1920,
    "heightPx": 1080,
    "durationSec": 30,
    "targetIds": ["<led-asset-uuid>"],
    "startAt": "2026-12-28T11:00:00Z",
    "endAt": "2026-12-28T16:00:00Z",
    "timeZone": "Asia/Ho_Chi_Minh",
    "contentRightsReference": "PCCOM-LIC-2026-12"
  }'

# Bước 2 (CONTENT_AUTHOR): Kiểm tra kỹ thuật 7 tiêu chí DSP 02 (HTTP 200)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/content/<content-id>/validate" \
  -H "Authorization: Bearer $AUTHOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID"

# Bước 3 (CONTENT_AUTHOR): Gửi phê duyệt (HTTP 202 -> contentStatus=review, nhận approvalId)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/content/<content-id>/submit-approval" \
  -H "Authorization: Bearer $AUTHOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{"note": "Da kiem tra dinh dang va ban quyen"}'

# Bước 4 (CONTENT_APPROVER != AUTHOR): Phê duyệt hoặc Từ chối (HTTP 200)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/approvals/<approval-id>/decision" \
  -H "Authorization: Bearer $APPROVER_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{"decision": "approve", "comment": "Dat chuan noi dung & ky thuat"}'

# Bước 5 (CONTENT_PUBLISHER hoặc OPERATOR): Xuất bản ký số MQTT (HTTP 202, gửi kèm Idempotency-Key)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/content/<content-id>/publish" \
  -H "Authorization: Bearer $PUBLISHER_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"scheduleMode": "immediate", "note": "Phat khung gio cao diem"}'

# Bước 6 (Khi cần thu hồi khẩn nội dung approved/scheduled/active): Revoke (HTTP 202)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/content/<content-id>/revoke" \
  -H "Authorization: Bearer $APPROVER_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Thu hoi theo yeu cau dieu chinh chien dich"}'
```

**Lưu ý vận hành LED Workflow:**
- **PUB 01:** Mọi thao tác `PATCH /api/v1/content/{id}` trên nội dung đang `review` hoặc `approved` sẽ tự động tăng `version`, đưa trạng thái về `draft`, vô hiệu hóa bản duyệt cũ (`invalidated`) và ghi log `APPROVAL_INVALIDATED`.
- **Annex C:** Nội dung đã `expired` hoặc `revoked` là trạng thái kết thúc, không thể tái xuất bản (`HTTP 409`); cần tạo bản mới.
- **Định dạng hợp lệ:** `video/mp4`, `video/hevc`, `video/webm`, `image/png`, `image/jpeg`, `image/webp`; tổng kích thước <= `100 MiB`; độ phân giải <= `3840x2160`; bắt buộc có `contentRightsReference`.

### 2.6. Quy Trình Phát Khẩn Cấp 2FA (Emergency Broadcast Override — DSP 07–08, CTL 03)

Hệ thống hỗ trợ **luồng 2 bước (`challenge -> confirm`)** hoặc **luồng 1 bước (`POST /emergency/broadcast`)** với 1 trong 2 phương thức 2FA: **TOTP 6 chữ số** hoặc **Dual-Control** (người xác nhận thứ hai có vai trò `ADMIN`/`OPERATOR`/`CONTENT_APPROVER` khác người yêu cầu).

```bash
# Bước 1 (OPERATOR): Khởi tạo phiên Challenge (hiệu lực 120 giây, HTTP 201)
CHAL=$(curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/emergency/broadcast/challenge" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "CANH BAO MUA LON NGAP UNG",
    "message": "HAN CHE DI CHUYEN QUA KHU VUC NGAP SAU. HOTLINE 112.",
    "severity": "CRITICAL",
    "authorityName": "Ban Chi huy Phong chong Thien tai TP",
    "reason": "Cong dien khan cap cap do 4",
    "targetIds": ["<led-asset-uuid>"],
    "ttlSeconds": 900
  }')
CHAL_ID=$(echo "$CHAL" | python3 -c "import sys,json; print(json.load(sys.stdin)['challengeId'])")

# Bước 2A (Xác nhận bằng TOTP 6 số — HTTP 202)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/emergency/broadcast/$CHAL_ID/confirm" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"confirmOverride": true, "mfaCode": "123456"}'

# HOẶC Bước 2B (Dual-Control: người duyệt thứ 2 xác nhận bằng phiên token riêng — HTTP 202)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/emergency/broadcast/$CHAL_ID/confirm" \
  -H "Authorization: Bearer $APPROVER_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"confirmOverride": true}'

# Theo dõi trạng thái hiển thị thực tế theo thứ tự ưu tiên CTL 03 & độ trễ DSP 08 (< 15s)
curl --cacert "$CA_CERT" -fsS "$API_BASE/api/v1/led/displays/<led-asset-uuid>/playback" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID"

# Hủy sớm khẩn cấp & khôi phục ngay playlist bình thường (HTTP 200)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/emergency/broadcasts/<broadcast-id>/cancel" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Tinh huong khan cap da ket thuc an toan"}'
```

> **Hành vi chồng lấn đa màn hình (DSP 07–08):** Nếu lệnh `E1` áp dụng cho `[LED_A, LED_B]` và lệnh mới `E2` ghi đè riêng `LED_A`, mục `LED_A` của `E1` tự chuyển sang `expired (Superseded)`. Khi `E2` hết TTL hoặc bị hủy trước `E1`, `LED_A` lập tức nhận `EMERGENCY_CLEAR` để khôi phục playlist bình thường/fallback mà không bị kẹt bởi `E1`, trong khi `LED_B` vẫn duy trì `E1` đến khi `E1` hết hạn.

### 2.7. Điều Khiển Dimming E2E, Năng Lượng & Kiểm Toán SEC 04

```bash
# Gửi lệnh Dimming đèn đường (HTTP 202 -> chờ MQTT ACK + telemetry readback)
curl --cacert "$CA_CERT" -fsS -X POST "$API_BASE/api/v1/controls/lighting/dim" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"asset_id": "<light-asset-uuid>", "brightness_pct": 70, "priority": "operator", "expires_in_seconds": 60}'

# Tra cứu trạng thái lệnh Dimming (pending -> acknowledged -> executed -> verified / expired / rejected)
curl --cacert "$CA_CERT" -fsS "$API_BASE/api/v1/controls/lighting/commands/<command-id>" \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID" -H "X-Site-Id: $SITE_ID"

# Tra cứu nhật ký kiểm toán SEC 04 (AUDITOR hoặc ADMIN)
curl --cacert "$CA_CERT" -fsS "$API_BASE/api/v1/audit-events?category=emergency&limit=50" \
  -H "Authorization: Bearer $AUDITOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID"

# Xác minh toàn vẹn chuỗi băm SHA-256 (phải trả "valid": true)
curl --cacert "$CA_CERT" -fsS "$API_BASE/api/v1/audit-events/verify" \
  -H "Authorization: Bearer $AUDITOR_TOKEN" \
  -H "X-Tenant-Id: $TENANT_ID"
```

---

## 3. Giám Sát Log Lỗi API & Quy Trình Xử Lý Sự Cố 5xx (Observation)

### 3.1. Công cụ kiểm tra tự động hàng ngày (`observe_api_health.py`)

Chạy trên VM Staging (hoặc qua SSH tunnel cục bộ) mỗi ngày trong giai đoạn Observation để tạo bằng chứng JSON/Markdown cho tiêu chí **0 lỗi 5xx**:

```bash
# Kiểm tra trực tiếp Prometheus + Loki + Audit Chain trên Staging
python3 tools/staging/observe_api_health.py \
  --api-url "https://127.0.0.1:18443" \
  --skip-metrics \
  --ca-file "/opt/pccom/.staging/ca/ca.crt" \
  --prom-url "http://127.0.0.1:9090" \
  --window "24h" \
  --out-json "/var/log/pccom/api-obs-$(date -u +%Y%m%d).json" \
  --out-md "/var/log/pccom/api-obs-$(date -u +%Y%m%d).md"

# Kiểm tra offline từ log xuất của container API & Nginx
sudo docker logs --since 24h pccom-staging-api-1 > /tmp/api-24h.log 2>&1
sudo docker logs --since 24h pccom-staging-web-1 > /tmp/web-24h.log 2>&1
python3 tools/staging/observe_api_health.py \
  --log-file /tmp/api-24h.log \
  --log-file /tmp/web-24h.log \
  --out-json /tmp/api-log-audit.json
```

Exit code `0` xác nhận `zero_5xx_pass: true` và mọi chỉ số sức khỏe đều đạt; exit code `1` báo có lỗi 5xx, traceback hoặc mất kết nối DB/MQTT.

### 3.2. Truy vấn giám sát Prometheus (PromQL) & Loki (LogQL)

| Mục tiêu kiểm tra | Truy vấn | Ngưỡng chuẩn Observation |
| :--- | :--- | :--- |
| API sẵn sàng | `up{job="pccom-api"}` | `== 1` liên tục |
| Tổng lỗi HTTP 5xx (7 ngày) | `increase(pccom_http_errors_5xx_total[7d])` | **`== 0`** (Alert `CoreApi5xxDetected` kích hoạt ngay khi `> 0`) |
| Ngoại lệ chưa xử lý | `pccom_http_unhandled_exceptions_total` | **`== 0`** |
| Kết nối TimescaleDB & MQTT | `pccom_db_connected == 1 and pccom_mqtt_connected == 1` | `== 1` (Alert `DatabaseConnectionLost` / `MqttDisconnected`) |
| Hàng đợi lỗi telemetry (DLQ) | `delta(pccom_dlq_total[5m])` | `== 0` (Alert `DeadLettersIncreasing`) |
| Log lỗi 5xx / Traceback trên Loki | `{container="pccom-staging-api-1"} \|~ "(API_5XX\|Unhandled API exception\|Traceback)"` | **0 dòng** |
| Truy vết 1 sự cố theo `X-Correlation-Id` | `{container=~"pccom-staging-(api\|web)-1"} \|= "<correlation_id>"` | Xác định đúng endpoint, stack trace và mã DB |

### 3.3. Bảng tra cứu xử lý nhanh theo mã HTTP

| Mã HTTP | Nguyên nhân thường gặp | Hành động xử lý Backend / Vận hành |
| :---: | :--- | :--- |
| `401` | Access token hết hạn 30 phút, refresh token cũ đã xoay vòng, hoặc tài khoản vừa bị vô hiệu hóa (`is_active=false`) | Kiểm tra đồng bộ đồng hồ hệ thống; nếu sau khi xoay `jwt` secret, yêu cầu toàn bộ người dùng đăng nhập lại. |
| `403` | Thiếu vai trò RBAC, sai `X-Tenant-Id`/`X-Site-Id`, tự phê duyệt (DSP 03), thiếu/sai TOTP hoặc Dual-Control chưa đủ cặp | Tra `GET /api/v1/audit-events?policyOutcome=denied` để xác định lý do từ chối chính xác. |
| `409` | Sai vòng đời LED (`draft` đòi `publish`), nội dung đã `expired`/`revoked`, trùng `Idempotency-Key` khác payload/đích/lịch, challenge 2FA replay/hết hạn, hoặc xung đột khóa DB (`40001`/`40P01`) | Refetch trạng thái mới nhất từ server; tạo challenge hoặc `Idempotency-Key` mới nếu thao tác hợp lệ. |
| `422` | Sai schema, `startAt >= endAt`, `page > 100000`, hoặc không đạt 7 tiêu chí DSP 02 (`CONTENT_VALIDATION_FAILED`) | Xem trường `detail.failedChecks` để bổ sung `contentRightsReference`, định dạng/kích thước hợp lệ. |
| `429` | Vượt ngưỡng rate-limit đăng nhập Nginx (`30r/m burst=10` trên `/api/v1/auth/login`) | Chờ vài giây; kiểm tra log Nginx xem có brute-force bất thường không. |
| `503` | TimescaleDB đang restart/quá tải kết nối (`08*`/`53*`/`55*`/`57*`), hoặc `/health` báo `database: "error"` | Kiểm tra `sudo docker ps -a`, `docker logs pccom-staging-timescaledb-1`, dung lượng đĩa (`df -h`) và RAM (`free -h`). |
| `500` | Lỗi không mong muốn trong mã ứng dụng (`INTERNAL_ERROR`) | **Mức độ nghiêm trọng cao:** Lấy ngay `correlation_id` từ phản hồi/Loki (`API_5XX`), lập Incident Record theo `Observation-30-Day-Plan.md`, phân tích root cause, viết regression test và triển khai bản vá qua cửa sổ thay đổi được phê duyệt. |

---

## 4. Quy Trình Xoay Vòng Credential & Chứng Chỉ (AT 12 Credential Rotation)

> **Nguyên tắc chung trước mọi đợt xoay vòng:**
> 1. Chỉ thực hiện trong cửa sổ bảo trì đã được Technical Lead & PO phê duyệt; ghi nhật ký thời điểm bắt đầu/kết thúc.
> 2. **Sao lưu trước khi đổi:** Chạy backup DB & runtime (`docs/week-08/ops/periodic-backup.sh`) và kiểm tra checksum SHA-256 trước khi ghi đè bất kỳ tệp nào trong `.staging/secrets/` hay `.staging/pki/`.
> 3. **Quyền tệp bắt buộc trên host Linux:** Thư mục `.staging` và `.staging/secrets` là `0700`; `ca/ca.key` là `0600`; các tệp secret đọc bởi container non-root UID `10001` (`api`, `ingestion`, `ai-telemetry-adapter`, `adaptive`) là `0444` (chỉ đọc, không chứa ký tự xuống dòng thừa).
> 4. **Luôn dùng lệnh nguyên tử (atomic replace):** Ghi vào tệp tạm -> `chmod` -> `mv` thay thế tệp đích -> `docker compose ... up -d --no-build --force-recreate <service>` (KHÔNG dùng `down -v`).

### 4.1. Danh mục toàn bộ Credential & Bí mật của Backend Staging

| Bí mật / Tệp nguồn | Mount trong container | Dịch vụ sử dụng | Tác động khi xoay vòng | Chu kỳ khuyến nghị |
| :--- | :--- | :--- | :--- | :--- |
| Tài khoản người dùng DB (`lighting.users`) & TOTP MFA | TimescaleDB | `api` | Không downtime; người dùng đổi mật khẩu / quét lại QR | 90 ngày hoặc khi thay nhân sự |
| `.staging/secrets/jwt` | `/run/secrets/jwt` | `api` | Toàn bộ JWT hiện hành mất hiệu lực; người dùng đăng nhập lại | 90 ngày hoặc khi nghi lộ token |
| `.staging/secrets/operator_password` | `/run/secrets/operator_password` | `api` (tài khoản bootstrap `staging-operator`) | Chỉ ảnh hưởng đăng nhập mới của `staging-operator` | 90 ngày |
| `.staging/secrets/mfa_totp` | `/run/secrets/mfa_totp` | `api` (TOTP bootstrap `staging-operator`) | Cần nạp secret mới vào Authenticator của NOC trước khi cắt | 180 ngày hoặc khi bàn giao ca |
| `.staging/secrets/db_api` | `/run/secrets/db_api` | `migrate`, `api` | Gián đoạn API ~5–10s khi recreate `api` | 90 ngày |
| `.staging/secrets/db_ingestion`, `db_ai`, `db_admin` | `/run/secrets/db_*` | `migrate`, `ingestion`, `ai-telemetry-adapter`, `timescaledb` | Recreate service tương ứng | 90 ngày |
| `.staging/secrets/signing` | `/run/secrets/signing` | `api`, `ai-telemetry-adapter`, `adaptive`, **và khóa dẫn xuất trên ESP32/Gateway** | **Tác động cao:** Phải đồng bộ cập nhật khóa dẫn xuất (`derive_device_key` / `derive_gateway_key`) xuống thiết bị sa bàn trong cùng cửa sổ bảo trì | 180 ngày hoặc khi mất thiết bị |
| `.staging/pki/<identity>/client.{crt,key}` | `/run/pki/*` | `web`, `mosquitto`, `api`, `ingestion`, `ai-telemetry-adapter`, `adaptive`, thiết bị | Gia hạn trước hạn 365 ngày (tối thiểu 30 ngày trước expiry); **giữ nguyên `ca/ca.crt` & `ca/ca.key`** | Trước hết hạn >= 30 ngày (mỗi ~330 ngày) |
| `.staging/secrets/grafana_password` | `/run/secrets/grafana_password` | `grafana` | Đăng nhập lại Grafana admin | 90 ngày |

---

### 4.2. Quy trình 1 — Xoay vòng mật khẩu / TOTP người dùng & Thu hồi khẩn tài khoản sự cố

1. **Xoay vòng TOTP 2FA tự phục vụ (không downtime):**
   - Người dùng đăng nhập -> gọi `POST /api/v1/auth/mfa/enroll` -> quét `otpauth_uri` mới vào ứng dụng Authenticator -> gọi `POST /api/v1/auth/mfa/verify` với mã 6 số mới.
   - Kiểm tra `GET /api/v1/audit-events?category=security` ghi nhận đủ `MFA_ENROLLED` và `MFA_VERIFIED`.
2. **Thu hồi khẩn tài khoản nghi lộ thông tin (Compromised User Lockout):**
   ```bash
   # Khóa tài khoản và thu hồi toàn bộ phiên đang hoạt động trong TimescaleDB
   sudo docker exec -i pccom-staging-timescaledb-1 psql -U postgres -d pccom_staging <<'SQL'
   BEGIN;
   UPDATE lighting.users
      SET is_active = false, updated_at = clock_timestamp()
    WHERE username = '<compromised_username>';

   UPDATE lighting.auth_sessions
      SET revoked_at = clock_timestamp(), updated_at = clock_timestamp()
    WHERE user_id = (SELECT user_id::text FROM lighting.users WHERE username = '<compromised_username>')
      AND revoked_at IS NULL;
   COMMIT;
   SQL
   ```
   - **Xác minh:** Mọi Access Token và Refresh Token hiện tại của tài khoản đó lập tức bị từ chối `HTTP 401` (cả `current_user` lẫn `/auth/refresh` đều kiểm tra `revoked_at` và `is_active`).
3. **Đặt lại mật khẩu mới (PBKDF2-SHA256 210.000 vòng):**
   ```bash
   # Sinh hash PBKDF2 bên trong container API (nhập mật khẩu qua stdin, không lưu vào shell history)
   NEW_HASH=$(sudo docker exec -i pccom-staging-api-1 python -c \
     "import sys; from staging_api.security_utils import hash_password; print(hash_password(sys.stdin.read().strip()))")
   # Cập nhật password_hash và kích hoạt lại (nếu được phép)
   sudo docker exec -i pccom-staging-timescaledb-1 psql -U postgres -d pccom_staging \
     -v uname="<username>" -v phash="$NEW_HASH" \
     -c "UPDATE lighting.users SET password_hash = :'phash', is_active = true, updated_at = clock_timestamp() WHERE username = :'uname';"
   ```

---

### 4.3. Quy trình 2 — Xoay vòng `JWT_SECRET`, `operator_password` và `mfa_totp`

**Lưu ý:** `staging_api.main.configure_auth()` yêu cầu `JWT_SECRET` và `DEV_PASSWORD` có độ dài **>= 24 ký tự**.

```bash
cd /opt/pccom

# 1. Sinh secret mới (>= 36 bytes URL-safe, không xuống dòng) và thay thế nguyên tử
python3 -c "import secrets, pathlib; p=pathlib.Path('.staging/secrets/jwt.new'); p.write_text(secrets.token_urlsafe(36)); p.chmod(0o444)"
mv .staging/secrets/jwt.new .staging/secrets/jwt

# (Tùy chọn) Xoay vòng operator_password
python3 -c "import secrets, pathlib; p=pathlib.Path('.staging/secrets/operator_password.new'); p.write_text(secrets.token_urlsafe(36)); p.chmod(0o444)"
mv .staging/secrets/operator_password.new .staging/secrets/operator_password

# (Tùy chọn) Xoay vòng bootstrap mfa_totp (Base32 160-bit)
python3 -c "import base64, secrets, pathlib; p=pathlib.Path('.staging/secrets/mfa_totp.new'); p.write_text(base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')); p.chmod(0o444)"
mv .staging/secrets/mfa_totp.new .staging/secrets/mfa_totp

# 2. Nếu xoay JWT_SECRET: thu hồi toàn bộ phiên cũ trong DB cho sạch sẽ
sudo docker exec pccom-staging-timescaledb-1 psql -U postgres -d pccom_staging \
  -c "UPDATE lighting.auth_sessions SET revoked_at = clock_timestamp() WHERE revoked_at IS NULL;"

# 3. Recreate duy nhất container api (giữ nguyên image đã đóng băng)
sudo docker compose --env-file .staging/compose.env \
  -f docker-compose.staging.yml -f docs/week-08/releases/20261217-r2/compose.freeze.yml \
  up -d --no-build --pull never --force-recreate --no-deps api

# 4. Xác minh hậu xoay vòng
sudo docker exec pccom-staging-api-1 python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())"
```

- **Xác minh:** Token ký bằng `jwt` cũ bị từ chối `401`; đăng nhập mới nhận cặp token hợp lệ; gọi `/api/v1/auth/me` trả `200`; `pccom_http_errors_5xx_total == 0`.

---

### 4.4. Quy trình 3 — Xoay vòng mật khẩu Database (`db_api`, `db_ingestion`, `db_ai`)

`tools/staging/migrate.py` đọc trực tiếp `.staging/secrets/db_{api,ingestion,ai}` và thực thi `ALTER ROLE ... PASSWORD` một cách idempotent!

```bash
cd /opt/pccom

# 1. Sinh mật khẩu mới cho role cần xoay (ví dụ db_api)
python3 -c "import secrets, pathlib; p=pathlib.Path('.staging/secrets/db_api.new'); p.write_text(secrets.token_urlsafe(36)); p.chmod(0o444)"
mv .staging/secrets/db_api.new .staging/secrets/db_api

# 2. Đồng bộ mật khẩu vào PostgreSQL bằng job migrate (chỉ chạy trong 1-2 giây, giữ nguyên dữ liệu)
sudo docker compose --env-file .staging/compose.env \
  -f docker-compose.staging.yml -f docs/week-08/releases/20261217-r2/compose.freeze.yml \
  run --rm --no-deps migrate

# 3. Recreate container dùng secret vừa xoay (api cho db_api; ingestion cho db_ingestion; ai-telemetry-adapter cho db_ai)
sudo docker compose --env-file .staging/compose.env \
  -f docker-compose.staging.yml -f docs/week-08/releases/20261217-r2/compose.freeze.yml \
  up -d --no-build --pull never --force-recreate --no-deps api

# 4. Xác minh sức khỏe kết nối DB & 0 lỗi 5xx
python3 tools/staging/observe_api_health.py --api-url http://127.0.0.1:8000 --out-json /tmp/post-db-rotate.json
```

> **Đối với `db_admin` (`postgres`):** Phải đổi đồng thời mật khẩu role `postgres` trong TimescaleDB (`ALTER ROLE postgres PASSWORD '...'`) VÀ cập nhật tệp `.staging/secrets/db_admin` trước khi recreate `timescaledb` (vì `POSTGRES_PASSWORD_FILE` chỉ tự khởi tạo ở lần tạo volume `pgdata` đầu tiên).

---

### 4.5. Quy trình 4 — Xoay vòng khóa ký HMAC `SIGNING_SECRET` (`.staging/secrets/signing`)

> **CẢNH BÁO TÁC ĐỘNG SA BÀN:** `SIGNING_SECRET` là master secret dùng để dẫn xuất khóa HMAC-SHA256 cho từng thiết bị (`derive_device_key`) và gateway (`derive_gateway_key`). Nếu chỉ xoay trên Cloud mà chưa nạp lại khóa dẫn xuất xuống ESP32/Gateway/LED Player, mọi lệnh điều khiển (`DIM`, `ACTIVATE_MANIFEST`, `EMERGENCY_OVERRIDE`) và cảnh báo AI/xe sẽ bị từ chối với `SignatureError`.

**Trình tự phối hợp Backend + IoT (bắt buộc theo thứ tự):**
1. Thống nhất cửa sổ bảo trì với nhóm IoT/Edge; xác nhận không có Emergency Broadcast nào đang chạy (`GET /api/v1/emergency/broadcasts?status=active` rỗng).
2. Sinh `SIGNING_SECRET` mới vào `.staging/secrets/signing.new` (`chmod 0444`), sau đó thay thế `.staging/secrets/signing`.
3. Dẫn xuất bộ khóa thiết bị mới từ `signing` mới bằng `tools/provision_esp32.py` / `tools/staging/w6_provision.py` và nạp NVS xuống thiết bị sa bàn (ESP32 + Gateway + LED Player).
4. Recreate đồng thời 3 dịch vụ Cloud sử dụng `/run/secrets/signing`:
   ```bash
   sudo docker compose --env-file .staging/compose.env \
     -f docker-compose.staging.yml -f docs/week-08/releases/20261217-r2/compose.freeze.yml \
     up -d --no-build --pull never --force-recreate --no-deps api ai-telemetry-adapter adaptive
   ```
5. Kiểm tra E2E: gửi 1 lệnh Dimming trên thiết bị thử, xác nhận trạng thái tiến tới `executed`/`verified` và không xuất hiện `Invalid command result dropped` hay `SignatureError` trên Loki.

---

### 4.6. Quy trình 5 — Gia hạn & Xoay vòng chứng chỉ TLS/mTLS (`.staging/pki/`)

Chứng chỉ lá do `tools/staging/bootstrap.py` cấp có thời hạn **365 ngày**; Root CA (`ca/ca.crt`) có thời hạn **3650 ngày**.

1. **Kiểm tra ngày hết hạn tất cả chứng chỉ định kỳ hàng tháng:**
   ```bash
   for crt in /opt/pccom/.staging/ca/ca.crt /opt/pccom/.staging/pki/*/client.crt; do
     printf "%-55s " "$crt"
     openssl x509 -in "$crt" -noout -enddate
   done
   ```
2. **Gia hạn chứng chỉ lá bằng CA hiện có (KHÔNG tạo mới CA):**
   Ví dụ gia hạn chứng chỉ `svc-web-gateway` (dùng bởi `api` kết nối mTLS Mosquitto) hoặc `server` (dùng bởi `web` HTTPS và `mosquitto` TLS):
   ```bash
   cd /opt/pccom/.staging
   IDENTITY="svc-web-gateway"   # Hoặc "server" (nhớ thêm SAN DNS:mosquitto,DNS:localhost,IP:127.0.0.1,<STAGING_HOST> nếu là server)
   WORK=$(mktemp -d)

   openssl req -new -newkey rsa:2048 -nodes -sha256 -subj "/CN=$IDENTITY" \
     -keyout "$WORK/client.key" -out "$WORK/request.csr"

   cat > "$WORK/ext.cnf" <<EOF
   basicConstraints=CA:FALSE
   keyUsage=digitalSignature,keyEncipherment
   extendedKeyUsage=clientAuth
   EOF

   openssl x509 -req -in "$WORK/request.csr" \
     -CA ca/ca.crt -CAkey ca/ca.key -CAcreateserial \
     -days 365 -sha256 -extfile "$WORK/ext.cnf" -out "$WORK/client.crt"

   # Xác minh chuỗi chứng chỉ trước khi thay thế
   openssl verify -CAfile ca/ca.crt -purpose sslclient "$WORK/client.crt"

   chmod 0444 "$WORK/client.crt" "$WORK/client.key"
   mv "$WORK/client.crt" "pki/$IDENTITY/client.crt"
   mv "$WORK/client.key" "pki/$IDENTITY/client.key"
   rm -rf "$WORK"
   ```
   *(Với `IDENTITY="server"`: đổi `extendedKeyUsage=serverAuth`, thêm `subjectAltName=DNS:mosquitto,DNS:localhost,IP:127.0.0.1,IP:<STAGING_IP>` hoặc `DNS:<STAGING_HOST>`, kiểm tra bằng `openssl verify -purpose sslserver`, rồi recreate cả `mosquitto` và `web`.)*
3. **Nạp lại dịch vụ sử dụng chứng chỉ vừa gia hạn:**
   ```bash
   sudo docker compose --env-file .staging/compose.env \
     -f docker-compose.staging.yml -f docs/week-08/releases/20261217-r2/compose.freeze.yml \
     up -d --no-build --pull never --force-recreate --no-deps api
   ```
4. **Xác minh:** `/health` trả `{"database": "ok", "mqtt": true}` và `pccom_mqtt_connected == 1`.

---

### 4.7. Quy trình 6 — Xoay vòng `grafana_password`

```bash
cd /opt/pccom
NEW_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
printf "%s" "$NEW_PASS" > .staging/secrets/grafana_password.new
chmod 0444 .staging/secrets/grafana_password.new
mv .staging/secrets/grafana_password.new .staging/secrets/grafana_password
sudo docker exec pccom-staging-grafana-1 grafana cli admin reset-admin-password "$NEW_PASS"
unset NEW_PASS
```

---

## 5. Tổng Hợp Các Edge-Case Đã Xử Lý (W8–W9 Hardening)

| Hạng mục | Edge-Case thực tế | Giải pháp đã triển khai | Tệp mã nguồn |
| :--- | :--- | :--- | :--- |
| **DSP 08** (QA SCRUM-53 §3) | `E1` phát `[A, B]` (TTL 60s), `E2` ghi đè riêng `[A]` (TTL 10s). Khi `E2` hết hạn/hủy trước `E1`, màn hình `A` bị kẹt vì truy vấn trước đây không lọc trạng thái target đang hoạt động của `E1` trên `A`. | Lọc tường minh `t.state IN ('queued','sent','acknowledged','active')` trong `_enqueue_restore_for_target`, `_activate_emergency`, `get_led_display_playback`; bỏ qua target đã `expired`/`restored` khi `E1` kết thúc sau đó để tránh gửi trùng `EMERGENCY_CLEAR`. | `src/staging_api/emergency.py` |
| **DSP 08** | Trùng `Idempotency-Key` trên `POST /emergency/broadcast` với khác `targetIds`; hủy lệnh trong cửa sổ mili-giây sau khi TTL vừa hết; gửi thiếu 1 trong 2 trường Dual-Control; FE thiếu `latencySeconds` đo SLA `< 15s`. | So sánh cả danh sách `targetIds` khi kiểm tra idempotency (`409`); kiểm tra `expires_at <= now` sau `FOR UPDATE` (`409`); trả `403` rõ ràng khi thiếu `secondaryUsername`/`secondaryPassword`; tính sẵn `latencySeconds` từ `ack_at - activated_at`. | `src/staging_api/emergency.py` |
| **DSP 02–04 / PUB 01** | Race condition khi gửi duyệt/duyệt/sửa/xuất bản đồng thời; `PATCH` chỉ gửi `playlistItems` không đồng bộ `mediaUri`/`mediaType` gốc; trùng `Idempotency-Key` khác `scheduleMode`/`requestedStartAt`; `mediaType`/scheme viết hoa; trường số `null` trong JSONB; `page` quá lớn gây `OverflowError` 500. | Khóa hàng `SELECT ... FOR UPDATE` trên mọi thao tác ghi `led_contents`; tự đồng bộ `mediaUri`/`mediaType` từ `playlistItems[0]`; kiểm tra tham số lịch trên idempotency publish (`409`); chuẩn hóa case-insensitive & guard `None`; giới hạn `page <= 100000`. | `src/staging_api/led_workflow.py`, `src/staging_api/domain.py` |
| **Zero-5xx & Observation** | Trộn timestamp có/không múi giờ ở `operations-series` gây `TypeError` 500; thiếu cờ `is_demo` trên `/api/v1/assets` (ghi nhận W9-FE); deadlock/serialization DB rơi về 500; không có bộ đếm & cảnh báo Prometheus 5xx. | Chuẩn hóa UTC qua `utc_dt()`; trả `is_demo` từ `ingestion_bindings`; map `40001`/`40P01` -> `409` và `55*` -> `503`; bổ sung `ApiMetricsTracker`, log `API_5XX`, `/metrics` chịu lỗi DB, alert `CoreApi5xxDetected` & panel Grafana. | `src/staging_api/http_runtime.py`, `main.py`, `controls_api.py`, `deploy/staging/monitoring/` |
| **Auth / SEC 02** | Tài khoản bị vô hiệu hóa (`is_active=false`) vẫn refresh được token nếu phiên chưa thu hồi; lỗi parse form đăng nhập gây 500. | Kiểm tra `is_active` ngay tại `/api/v1/auth/refresh` (`401`); bọc lỗi parse form trả `422`. | `src/backend/app/routers/auth.py`, `core/security.py` |
| **MQTT Dispatcher** | Bản tin kết quả MQTT lỗi định dạng (JSON không phải object hoặc `command_id` không phải UUID) gây lặp vô hạn (poison pill) làm nghẽn hàng đợi ACK; `emergency_clear` báo `failed` vẫn ghi nhầm target thành `restored`. | Kiểm tra kiểu `dict` + `UUID(...)` + ISO `source_time` trước khi ghi DB để chuyển sang `ValueError` (bỏ qua an toàn & ACK); giữ trạng thái `failed` khi player báo clear thất bại. | `src/staging_api/dispatcher.py` |

---

## 6. Checklist Nghiệm Thu Bàn Giao Backend (AT 12 Handover Sign-Off)

- [ ] **Mã nguồn & tài liệu trên `main`:** Tài liệu này (`docs/backend/BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md`), đặc tả OpenAPI 3.0.3 (`docs/backend/SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml`) và báo cáo W9 (`docs/backend/W9_BE_OPERATIONS_AND_VERIFICATION_REPORT.md`) đã được cập nhật và kiểm duyệt trên `main`.
- [ ] **Kiểm thử tự động & CI:** Toàn bộ bộ kiểm thử W7, W8, QA SCRUM-53 và W9 edge-case/zero-5xx (`tests/test_w9_be_operations_and_edge_cases.py`) đạt 100% PASS, 0 lỗi cú pháp/lint.
- [ ] **Giám sát 0 lỗi 5xx trong giai đoạn Observation:** Đã chạy `tools/staging/observe_api_health.py` trên môi trường Cloud Staging, xác nhận `pccom_http_errors_5xx_total == 0`, Loki 0 dòng `API_5XX`/`Traceback`, và lưu bằng chứng định kỳ hàng ngày.
- [ ] **Toàn vẹn kiểm toán SEC 04:** `GET /api/v1/audit-events/verify` trả `"valid": true` trên toàn bộ chuỗi sự kiện của tuần quan sát.
- [ ] **Diễn tập xoay vòng credential (AT 12):** Technical Lead & đội vận hành PCCOM đã rà soát và xác nhận quyền truy cập quy trình xoay vòng cho `jwt`, `db_api`, `operator_password`, `mfa_totp`, `signing` và chứng chỉ mTLS (không có secret thật bị lộ trong kho mã hay báo cáo).
