# Ghi Chú Tích Hợp Backend – Frontend Tuần 08 (Gửi Bắc – FE)

> **Người lập:** Trần Hoài Nguyên Vỹ (Backend Developer)  
> **Người nhận:** Đinh Nguyễn Công Bắc (Frontend Developer — `src/frontend/pccom-frontend/`)  
> **Phạm vi:** Tích hợp E2E Luồng duyệt Playlist LED đa tầng (`Draft -> Review -> Approved -> Scheduled -> Active -> Expired`), Thu hồi (`Revoke`), Phát khẩn cấp 2FA (`Emergency Broadcast Override`), và Nhật ký kiểm toán (`Audit Log — SEC 04`) cho buổi tổng duyệt Demo.  
> **Đặc tả chuẩn:** `docs/backend/SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml` (Swagger UI tại `/docs` khi chạy local).

---

## 1. Tóm Tắt Các Thay Đổi Backend Tuần 08 Để FE Ghép Nối Trơn Tru (0 lỗi 5xx)

Backend đã được rà soát toàn bộ endpoint, tinh chỉnh log kiểm toán (SEC 04) và vá các lỗi tích hợp hay gặp khi gọi từ React form:

1. **Chống lỗi 500 từ React Form:**
   - `PATCH /api/v1/content/{contentId}`: Nếu FE gửi kèm trường `null` (ví dụ `{"title": null, "description": "..."}`), BE bỏ qua an toàn thay vì lỗi 500. Chỉ `contentRightsReference` được phép xóa về `null`.
   - Chuỗi chỉ gồm khoảng trắng (`"   "`) ở `title`, `message`, `reason`, `authorityName`, `display_name` được trả **422** rõ ràng thay vì lỗi ràng buộc DB 500.
   - Chuỗi rỗng `""` ở các trường tùy chọn (`mfaCode`, `secondaryUsername`, `secondaryPassword`, `idempotencyKey`, `sha256`, `note`, `comment`) được BE tự chuyển thành `null` — Bắc có thể gửi trực tiếp state form mà không bị lỗi 422 giả khi chọn TOTP hoặc Dual-Control.
   - Mã TOTP có khoảng trắng (ví dụ copy từ Authenticator dạng `"123 456"`) được BE tự loại bỏ khoảng trắng trước khi xác thực.
   - Bộ lọc query `status`, `category`, `action`, `policyOutcome` chấp nhận `""` hoặc `"all"` tương đương không lọc.
2. **CORS, `X-Correlation-Id` & Xử lý lỗi chuẩn hóa:**
   - Staging API đã bật `CORSMiddleware` cho `http://localhost:5173`, `http://localhost:3000`, `http://127.0.0.1:5173`, `http://127.0.0.1:3000` (có thể mở rộng qua biến môi trường `CORS_ALLOW_ORIGINS`), cho phép đủ headers `Authorization`, `Content-Type`, `Idempotency-Key`, `X-Tenant-Id`, `X-Site-Id`, `X-MFA-Code`, `X-Correlation-Id`.
   - Mọi phản hồi (kể cả lỗi 409/422/503) đều trả JSON có `correlation_id`, header `X-Correlation-Id` và giữ nguyên header CORS.
3. **Bổ sung / làm giàu dữ liệu cho UI FE:**
   - `GET /api/v1/auth/me`: Bổ sung `tenant_id`, `site_ids`, `scopes: [{tenant_id, site_id, roles}]` (ngoài `roles`, `permissions`, `mfa_enabled`) để FE tự lấy phạm vi ngay sau khi đăng nhập mà không cần hardcode `.env`.
   - `GET /api/v1/analytics/telemetry/operations-series`: Đã bổ sung trực tiếp trên Staging API khớp đúng contract trong `src/frontend/pccom-frontend/src/api.ts` (biểu đồ Energy không còn 404).
   - `GET /api/v1/assets`: Bổ sung `fault_code`, ép kiểu số cho `latitude`/`longitude`/`power_w`/`brightness`, chấp nhận query `?status=fault` tương đương `degraded`.
   - `GET /api/v1/alerts`: Hỗ trợ thêm query `tenant_id`, `site_id` và bổ sung `device_id`, `confidence`, `model_version`, `status`.
   - `GET /api/v1/approvals` & `GET /api/v1/approvals/{id}`: Bổ sung sẵn `contentTitle`, `mediaUri`, `mediaType`, `targetIds`, `startAt`, `endAt`, `timeZone`, `authorUsername`, `approverUsername` để FE dựng bảng Hàng chờ duyệt trong 1 lần gọi (không cần N+1 request).
   - `GET /api/v1/content` & `GET /api/v1/content/{id}`: Bổ sung `authorUsername`, `approvedByUsername`, **`pendingApprovalId`** (có giá trị khi `status === "review"` để khớp trực tiếp với `Led.tsx` & `LedDetail.tsx` của nhánh W7-FE!), hỗ trợ `?search=` theo tiêu đề, chấp nhận thêm định dạng **`video/hevc`**, và trả `approvalHistory[]` trong chi tiết nội dung.
   - `Emergency Broadcast`: Bổ sung `serverTime` trong từng bản ghi để `Countdown` chống lệch đồng hồ trình duyệt, chuẩn hóa `severity` không phân biệt hoa/thường (`warning` / `WARNING`), và **bổ sung route alias số ít** `GET /api/v1/emergency/broadcast`, `GET /api/v1/emergency/broadcast/{id}`, `POST /api/v1/emergency/broadcast/{id}/cancel` song song với đường dẫn chuẩn số nhiều `/api/v1/emergency/broadcasts` để tương thích với `emergencyPath` trong nhánh W7-FE.
   - `GET /api/v1/audit-events`: Bổ sung bộ lọc `target`, `actorId`, `policyOutcome`, `correlationId` và trả sẵn `actorUsername`, `requestedByUsername`, `approvedByUsername`, `executedByUsername`, `seq`, `prevHash`, `eventHash`.
4. **Nginx Staging Rate-Limit cho Demo:**
   - Đã nâng giới hạn `/api/v1/auth/login` trong `deploy/staging/nginx.conf` lên `30r/m burst=10` và đổi mã trả về khi vượt ngưỡng sang **429** (không còn trả **503** khi chuyển qua lại 5 tài khoản RBAC trong buổi Demo).

---

## 2. Các Điểm Cần Sửa / Đồng Bộ Bên Frontend (Rà Soát Trực Tiếp Nhánh `W7-FE` Của Bắc)

> Dưới đây là các điểm khớp nối thực tế phát hiện khi rà soát `src/frontend/pccom-frontend/src/api.ts`, `ledContent.ts`, `LedDetail.tsx`, `emergencyModel.ts`, `Emergency.tsx`, `Diagnostics.tsx` và `alertModel.ts` (do nhánh `W7-FE` được viết trước khi Backend hoàn thiện `SCRUM-50` & `SCRUM-60`):

### 2.1. Sửa bug Refresh Token Rotation trong `src/frontend/pccom-frontend/src/api.ts` (Bắt buộc)
Backend thu hồi `refresh_token` cũ ngay sau khi gọi `POST /api/v1/auth/refresh` và cấp cặp token mới. Hiện dòng 52–56 trong `api.ts` (nhánh `W7-FE`) chỉ lưu `accessToken` mà quên lưu `refreshToken` mới -> lần refresh thứ 2 sẽ nhận **401** và tự đăng xuất.

```ts
// src/frontend/pccom-frontend/src/api.ts
async function refreshAccessToken() {
  const { data } = await axios.post(
    `${baseURL}/api/v1/auth/refresh`,
    { refresh_token: refreshToken },
    { timeout: 15000 }
  )
  accessToken = data.access_token
  if (data.refresh_token) refreshToken = data.refresh_token // <-- BẮT BUỘC THÊM DÒNG NÀY
}
```

### 2.2. Cập nhật `errorText()` để hiển thị chi tiết lỗi 422 dạng Object (`api.ts`)
Khi `POST /api/v1/content/{id}/submit-approval` bị chặn do nội dung không đạt chuẩn DSP 02 (codec, kích thước, thiếu `contentRightsReference`, malware...), BE trả HTTP **422** với `detail` là object:
```json
{
  "detail": {
    "code": "CONTENT_VALIDATION_FAILED",
    "message": "Nội dung không đạt kiểm tra hợp lệ; không thể gửi duyệt",
    "failedChecks": [
      { "name": "content_rights", "passed": false, "message": "Missing contentRightsReference (unlicensed content blocked)" }
    ]
  }
}
```
Trong `api.ts`, `errorText(e)` hiện chỉ check `typeof detail === 'string'` và `Array.isArray(detail)` nên sẽ bỏ qua object `detail`. Bắc nên bổ sung nhánh `detail && typeof detail === 'object'`:
```ts
const detail = e.response?.data?.detail
const msg = typeof detail === 'string'
  ? detail
  : detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.message === 'string'
    ? `${detail.message}${Array.isArray(detail.failedChecks) ? ': ' + detail.failedChecks.map((c: any) => c.message).join('; ') : ''}`
    : e.message
```

### 2.3. Đồng bộ mã trạng thái & quyền trong `src/frontend/pccom-frontend/src/ledContent.ts` và `LedDetail.tsx` (Rất quan trọng!)
Hiện `ledContent.ts` trên nhánh `W7-FE` đang dùng bộ trạng thái đề xuất cũ (`drafted`, `validated`, `distributing`, `ready`), trong khi Backend và `CoreAPIOpenAPI_3.0.3.yaml` dùng bộ trạng thái chuẩn:
`draft`, `review`, `approved`, `scheduled`, `active`, `expired`, `revoked`, `failed`.

Nếu chưa cập nhật `ledContent.ts` & `LedDetail.tsx`, các nút **Sửa / Kiểm tra kỹ thuật / Gửi duyệt / Duyệt / Thu hồi** sẽ bị vô hiệu hóa vì hàm `contentActions()` đang so sánh `c.status === 'drafted'`, `'validated'`, `'distributing'`, `'ready'`.

| Điểm cần cập nhật ở `ledContent.ts` & `LedDetail.tsx` | Nhánh `W7-FE` hiện tại | Cập nhật khớp Backend `SCRUM-60` |
| :--- | :--- | :--- |
| Trạng thái Bản nháp & Kiểm tra | `'drafted'`, `'validated'` | `'draft'` (và kiểm tra `content.validationStatus === 'passed'` nếu cần hiển thị badge Đã kiểm tra; nút **Gửi duyệt** cho phép bấm ngay khi `status === 'draft'`) |
| Trạng thái Đang chờ duyệt | `'validated'` + `approvalId` | `'review'` (Backend đã trả sẵn `pendingApprovalId` trên cả `GET /content` và `GET /content/{id}`) |
| Trạng thái Đã lên lịch / đang phân phối | `'distributing'`, `'ready'` | `'scheduled'` (nút **Thu hồi** cho phép khi `status ∈ ['approved', 'scheduled', 'active']`) |
| Vai trò nút **Xuất bản** (`publish`) | Chỉ kiểm tra `OPERATOR` / `ADMIN` | Thêm **`CONTENT_PUBLISHER`** (`roles.some(r => ['ADMIN', 'OPERATOR', 'CONTENT_PUBLISHER'].includes(r))`) |
| Vai trò nút **Thu hồi** (`revoke`) | Chỉ kiểm tra `OPERATOR` / `ADMIN` | Thêm **`CONTENT_PUBLISHER`** và **`CONTENT_APPROVER`** |

### 2.4. Đồng bộ Schema Emergency Broadcast & Bổ sung Xác thực 2FA trong `emergencyModel.ts` và `Emergency.tsx` (Bắt buộc cho tiêu chí 2FA!)
Backend đã mở sẵn route alias `/api/v1/emergency/broadcast` (GET & POST cancel) tương thích với `emergencyPath` của Bắc, **nhưng** hợp đồng JSON giữa `emergencyModel.ts` (viết theo bản đề xuất cũ) và Backend chuẩn `CoreAPIOpenAPI_3.0.3.yaml` đang lệch tên trường và **chưa có bước xác thực lớp 2 (2FA)**:

1. **Ánh xạ tên trường Response trong `normalizeEmergency()` (`emergencyModel.ts`):**
   - `broadcastId` -> `emergencyId` *(hiện `normalizeEmergency()` throw lỗi nếu thiếu `emergency_id`/`emergencyId` -> cần đọc `r.broadcastId ?? r.emergencyId ?? r.emergency_id`)*
   - `severity` (`'CRITICAL' | 'HIGH' | 'WARNING'`) -> `severityLevel` (`.toLowerCase()` cho CSS `sev-critical`/`sev-warning`)
   - `reason` -> `emergencyReason`
   - `authorityName` -> `approvalAuthority`
   - `requestedBy` -> `operatorId` (kèm `verifiedBy`, `authMethod`)
   - `activatedAt` -> `startedAt`
   - `remainingTtlSeconds` -> `remainingSeconds` (và `serverTime` Backend đã bổ sung sẵn!)
   - `targets[].assetId` -> `targetId`, `targets[].state` -> `status` (các giá trị Backend: `queued | sent | acknowledged | active | restored | expired | failed`)
2. **Cập nhật Request Body trong `formToBody()` & `TriggerDialog` (`Emergency.tsx`) để bật 2FA bắt buộc (SEC 02):**
   - Đổi tên trường gửi lên từ `snake_case` sang chuẩn OpenAPI: `title` (1–120 ký tự), `message`, `severity` (`"CRITICAL" | "WARNING"`), `authorityName`, `reason`, `targetIds`, `ttlSeconds`.
   - **Bắt buộc thêm lớp xác thực 2FA** (Backend từ chối **403 `MFA_REQUIRED`** hoặc **422** nếu thiếu):
     - Checkbox xác nhận tường minh gửi `confirmOverride: true`
     - Chọn 1 trong 2 phương thức 2FA:
       - **TOTP 6 số:** nhập `mfaCode` (hoặc gọi 2 bước `POST /emergency/broadcast/challenge` -> `POST /emergency/broadcast/{challengeId}/confirm`), **hoặc**
       - **Dual-Control:** nhập `secondaryUsername` + `secondaryPassword` của tài khoản có quyền (`ADMIN` / `OPERATOR` / `CONTENT_APPROVER`) khác người gửi.
3. **Bổ sung trang / bảng Audit Log (SEC 04):**
   - Thêm tab hiển thị `GET /api/v1/audit-events` và nút bấm `GET /api/v1/audit-events/verify` (ẩn khi `!user.permissions.includes('audit:read')`).

### 2.5. Lưu ý ánh xạ `status` của Asset và `severity` của AI Alert (`alertModel.ts`)
- **Asset status:** Backend trả `'online' | 'degraded' | 'offline'` (chuẩn OpenAPI 3.0.3) kèm `fault_code`. Nếu UI hiện tại vẽ màu đỏ cho `'fault'`, hãy map `a.status === 'degraded' ? 'fault' : a.status` ở tầng adapter FE.
- **AI Alert severity:** Backend có thể trả `'CRITICAL' | 'HIGH' | 'WARNING' | 'INFO'`. Hiện `alertModel.ts` chỉ liệt kê `['info', 'warning', 'critical']` nên `'HIGH'` bị rơi về `null`. Bắc có thể map `'high' -> 'warning'` (hoặc bổ sung badge `'high'`).

### 2.6. Lưu ý Headers Bắt Buộc cho Toàn Bộ API LED / Emergency / Audit
Mọi endpoint bên dưới **bắt buộc** có:
- `Authorization: Bearer <access_token>`
- `X-Tenant-Id: <tenant_uuid>` (lấy từ `me.tenant_id` hoặc `me.scopes[0].tenant_id`)
- `X-Site-Id: <site_uuid>` (lấy từ `me.site_ids[0]` hoặc dropdown chọn site — ngoại trừ `/api/v1/users` và `/api/v1/audit-events` chỉ bắt buộc `X-Tenant-Id`, còn `siteId` là query param tùy chọn)
- `Idempotency-Key: <uuid>` (nên gửi trên `POST /content/{id}/publish`, `POST /emergency/broadcast/{challengeId}/confirm`, `POST /emergency/broadcast`, `POST /controls/lighting/dim` để chống double-click hoặc retry mạng).

---

## 3. Hợp Đồng API Chi Tiết Cho 3 Luồng Tuần 08

### 3.1. Luồng 1 — Duyệt Nội Dung & Playlist LED Đa Tầng + Thu Hồi (`Revoke`)

Vòng đời trạng thái:
```text
draft ──(validate + submit-approval)──► review ──(approve, approver ≠ author)──► approved ──(publish)──► scheduled ──(player ACK)──► active ──► expired
  ▲                                        │                                        │                        │                         │
  └──────────(reject / edit PUB 01)────────┴──────────(edit PUB 01)─────────────────┘                        └────────(revoke)─────────┴──► revoked
```

| Bước | Method & Endpoint | Quyền (`permissions` / Role) | HTTP Thành công | Ghi chú quan trọng cho FE |
| :--- | :--- | :--- | :---: | :--- |
| 1. Tạo bản nháp | `POST /api/v1/content` | `content:create` (`CONTENT_AUTHOR`, `ADMIN`) | `201` | Có thể truyền `playlistItems[]`; nếu thiếu `mediaUri`/`mediaType` ở root, BE tự lấy từ `playlistItems[0]`. `endAt` phải > `startAt` và ở tương lai. |
| 2. Danh sách | `GET /api/v1/content?status=&search=&page=1&pageSize=20` | Mọi role trong scope | `200` | Trả `{ items, page, pageSize, total }`. Mỗi item có `authorUsername`, `approvedByUsername`. |
| 3. Chi tiết | `GET /api/v1/content/{contentId}` | Mọi role trong scope | `200` | Trả thêm `latestApproval`, `approvalHistory[]`, `latestPublication`. |
| 4. Chỉnh sửa | `PATCH /api/v1/content/{contentId}` | Tác giả (`authorId`) hoặc `ADMIN` | `200` | Chỉ sửa được khi `status ∈ {draft, review, approved, failed}`. **PUB 01:** Sửa nội dung đang `review`/`approved` sẽ tự đưa về `draft`, tăng `version` và hủy hiệu lực duyệt cũ (`APPROVAL_INVALIDATED`). |
| 5. Kiểm tra hợp lệ | `POST /api/v1/content/{contentId}/validate` | `content:validate` (`CONTENT_AUTHOR`, `ADMIN`) | `200` | Kiểm tra 7 tiêu chí DSP 02 (`codec_format`, `resolution_limit`, `file_size_limit`, `schedule_window`, `target_displays`, `content_rights`, `malware_scan`). |
| 6. Gửi duyệt | `POST /api/v1/content/{contentId}/submit-approval` | Tác giả hoặc `ADMIN` | `202` | Body tùy chọn `{ "note": "..." }`. BE tự chạy lại validation; nếu fail trả **422** (`CONTENT_VALIDATION_FAILED`). Thành công -> `contentStatus: "review"`, trả `approvalId`. |
| 7. Hàng chờ duyệt | `GET /api/v1/approvals?status=pending` | `approval:read` (`CONTENT_APPROVER`, `CONTENT_AUTHOR`, `AUDITOR`, `ADMIN`) | `200` | **Lưu ý RBAC:** `OPERATOR` & `CONTENT_PUBLISHER` không gọi trực tiếp `/approvals` (403); chỉ gọi khi `user.permissions.includes('approval:read')`. Đã có sẵn `contentTitle`, `mediaUri`, `targetIds`, `startAt`, `endAt`. |
| 8. Phê duyệt / Từ chối | `POST /api/v1/approvals/{approvalId}/decision` | `approval:decide` (`CONTENT_APPROVER`, `ADMIN`) | `200` | Body: `{ "decision": "approve" \| "reject", "comment": "..." }`. **DSP 03:** Nếu `currentUser.user_id === approval.authorId`, FE nên **khóa nút Duyệt** (kèm tooltip "Không được tự phê duyệt") — BE cũng chặn cứng **403**. |
| 9. Lên lịch / Xuất bản | `POST /api/v1/content/{contentId}/publish` | `publication:create` (`CONTENT_PUBLISHER`, `OPERATOR`, `ADMIN`) | `202` | Body: `{ "scheduleMode": "immediate" \| "scheduled", "requestedStartAt": "...", "note": "..." }`. Chỉ cho phép khi `status === "approved"`. Nên gửi `Idempotency-Key`. Chuyển `scheduled` và phát MQTT ký số xuống player. |
| 10. Theo dõi phân phối | `GET /api/v1/publications` & `GET /api/v1/publications/{publicationId}` | Mọi role trong scope | `200` | Xem `status` (`distributing -> ready -> active / revoked / expired`) và `perTargetResults[]` theo từng màn hình LED. |
| 11. Thu hồi (`Revoke`) | `POST /api/v1/content/{contentId}/revoke` | `publication:revoke` (`CONTENT_APPROVER`, `CONTENT_PUBLISHER`, `OPERATOR`, `ADMIN`) | `202` | Body: `{ "reason": "..." }` (tối thiểu 3 ký tự). Áp dụng khi `status ∈ {approved, scheduled, active}`. Chuyển `revoked`, gửi lệnh `REVOKE_MANIFEST` qua MQTT, màn hình quay về `fallback` (không thể tái kích hoạt). |

**Ví dụ Payload tạo Playlist LED (`POST /api/v1/content`):**
```json
{
  "title": "Chiến dịch An toàn Giao thông Q4",
  "description": "Phát khung giờ cao điểm 18:00-22:00",
  "mediaUri": "https://cdn.pccom.vn/led/safety.mp4",
  "mediaType": "video/mp4",
  "fileSizeBytes": 8000000,
  "widthPx": 1920,
  "heightPx": 1080,
  "durationSec": 30,
  "playlistItems": [
    {
      "title": "Video ATGT 15s",
      "mediaUri": "https://cdn.pccom.vn/led/safety.mp4",
      "mediaType": "video/mp4",
      "fileSizeBytes": 6000000,
      "widthPx": 1920,
      "heightPx": 1080,
      "durationSec": 15,
      "transition": "cut",
      "orderIndex": 0
    },
    {
      "title": "Banner Thành phố xanh 15s",
      "mediaUri": "https://cdn.pccom.vn/led/green.png",
      "mediaType": "image/png",
      "fileSizeBytes": 2000000,
      "widthPx": 1920,
      "heightPx": 1080,
      "durationSec": 15,
      "transition": "fade",
      "orderIndex": 1
    }
  ],
  "targetIds": ["55555555-5555-4555-8555-555555555555"],
  "startAt": "2026-12-18T11:00:00Z",
  "endAt": "2026-12-18T16:00:00Z",
  "timeZone": "Asia/Ho_Chi_Minh",
  "brightnessPolicyId": "default-outdoor-cap",
  "fallbackPolicyId": "default-safe-fallback",
  "contentRightsReference": "PCCOM-LIC-2026-001"
}
```
> **Lưu ý:** `contentRightsReference` là **bắt buộc phải có giá trị** để pass bước `validate` / `submit-approval` (chống phát nội dung không bản quyền). Định dạng media hợp lệ: `video/mp4`, `video/hevc`, `video/webm`, `image/png`, `image/jpeg`, `image/webp`; giao thức URI hợp lệ: `https://`, `http://`, `s3://`, `pccom://`; độ phân giải tối đa `3840x2160`; tổng dung lượng tối đa `100 MiB`.

---

### 3.2. Luồng 2 — Phát Khẩn Cấp 2FA (`Emergency Broadcast Override`) & Trạng Thái Phát (`CTL 03`)

Hệ thống hỗ trợ **2 phương thức xác thực lớp 2 (2FA)**:
- **Cách A — TOTP 6 chữ số (RFC 6238):** Người dùng đã bật MFA (`me.mfa_enabled === true` qua `/api/v1/auth/mfa/enroll` + `/api/v1/auth/mfa/verify`, hoặc tài khoản bootstrap `staging-operator` dùng secret `/run/secrets/mfa_totp`).
- **Cách B — Dual-Control (2 người xác nhận):**
  - *2 phiên đăng nhập:* `OPERATOR` tạo challenge (Bước 1) -> `CONTENT_APPROVER` / `ADMIN` / `OPERATOR` khác xác nhận (Bước 2) chỉ cần `{ "confirmOverride": true }`.
  - *1 màn hình (inline):* Nhập `secondaryUsername` + `secondaryPassword` của tài khoản có quyền (`ADMIN`, `OPERATOR`, `CONTENT_APPROVER`) **khác người đang đăng nhập** (hỗ trợ cả tài khoản DB lẫn bootstrap `staging-operator`).

| Bước | Method & Endpoint | Quyền | HTTP | Ghi chú cho FE |
| :--- | :--- | :--- | :---: | :--- |
| 1. Khởi tạo Challenge | `POST /api/v1/emergency/broadcast/challenge` | `OPERATOR`, `ADMIN` | `201` | Trả `challengeId`, `payloadHash`, `expiresAt` (120s), `affectedTargets[]`. Dùng cho modal xác nhận bước 2. |
| 2. Xác nhận 2FA | `POST /api/v1/emergency/broadcast/{challengeId}/confirm` | `OPERATOR`, `CONTENT_APPROVER`, `ADMIN` | `202` | Bắt buộc `confirmOverride: true` + (`mfaCode` HOẶC `secondaryUsername`+`secondaryPassword` HOẶC xác nhận từ tài khoản thứ 2). Có thể truyền TOTP qua body `mfaCode` hoặc header `X-MFA-Code`. Gửi kèm `Idempotency-Key` để chống double-click. |
| 2b. Phát trực tiếp 1 bước | `POST /api/v1/emergency/broadcast` | `OPERATOR`, `ADMIN` | `202` | Gộp payload + `confirmOverride: true` + 2FA trong 1 request. |
| 3. Danh sách / Chi tiết | `GET /api/v1/emergency/broadcasts?status=active` & `GET /api/v1/emergency/broadcasts/{broadcastId}` | Mọi role | `200` | Trả `remainingTtlSeconds` và `status` (`active \| expired \| cancelled \| superseded`). BE tự động hết hạn khi quá `ttlSeconds` và gửi lệnh khôi phục playlist bình thường. |
| 4. Hủy sớm | `POST /api/v1/emergency/broadcasts/{broadcastId}/cancel` | `OPERATOR`, `ADMIN` | `200` | Body `{ "reason": "...", "mfaCode": "..." }` (`mfaCode` tùy chọn, nếu truyền phải hợp lệ). Gửi ngay `EMERGENCY_CLEAR` khôi phục playlist cũ. |
| 5. Trạng thái màn hình (`CTL 03`) | `GET /api/v1/led/displays/{assetId}/playback` | Mọi role | `200` | **Khuyên dùng để poll 3–5s trên khung Xem trước màn hình LED!** Trả rõ `mode`: `emergency_override` > `active_playlist` / `scheduled_playlist` > `fallback`, kèm `activeEmergency`, `preemptedPlaylist`, `activePlaylist`. |

**Ví dụ Bước 1 (`POST /api/v1/emergency/broadcast/challenge`):**
```json
{
  "title": "CẢNH BÁO MƯA LỚN VÀ NGẬP ÚNG",
  "message": "Người dân hạn chế di chuyển qua khu vực ngập sâu. Hotline: 112.",
  "severity": "CRITICAL",
  "authorityName": "Ban Chỉ huy Phòng chống Thiên tai TP",
  "reason": "Lệnh cảnh báo khẩn cấp cấp độ 4",
  "targetIds": ["55555555-5555-4555-8555-555555555555"],
  "ttlSeconds": 60
}
```
> `ttlSeconds` bắt buộc trong khoảng `5` đến `86400` giây (khuyến nghị đặt `15`–`30` giây khi Demo để Hội đồng thấy màn hình tự động hết hạn TTL và tự khôi phục playlist quảng cáo ban đầu mà không cần thao tác tay!).

**Ví dụ Bước 2 (`POST /api/v1/emergency/broadcast/{challengeId}/confirm`):**
```json
{
  "confirmOverride": true,
  "mfaCode": "123456"
}
```

**Thiết lập MFA 2FA trên UI (nếu tài khoản chưa bật `me.mfa_enabled`):**
1. `POST /api/v1/auth/mfa/enroll` -> nhận `mfa_secret` và `otpauth_uri` (render QR Code cho Google Authenticator / Authy).
2. `POST /api/v1/auth/mfa/verify` với `{ "mfa_code": "123456" }` -> kích hoạt `mfa_enabled: true`. *(Lưu ý: secret mới chưa verify sẽ bị từ chối 403 khi phát khẩn cấp).*

---

### 3.3. Luồng 3 — Nhật Ký Kiểm Toán Chống Giả Mạo (`Audit Log — SEC 04`)

- **Quyền truy cập:** Chỉ `AUDITOR` và `ADMIN` (`audit:read`). Các vai trò khác sẽ nhận **403** (FE ẩn tab Audit Log nếu `!user.permissions.includes('audit:read')`).
- **Truy vấn log:** `GET /api/v1/audit-events`
  - Header bắt buộc: `X-Tenant-Id`
  - Query params tùy chọn: `siteId`, `category` (`control | publication | approval | security | emergency | admin`), `action`, `target` (ví dụ `content:<uuid>`, `emergency:<uuid>`, `asset:<uuid>`), `actorId`, `policyOutcome` (`allowed | denied`), `correlationId`, `from`, `to`, `limit` (1–500, mặc định 100).
- **Kiểm tra toàn vẹn chuỗi băm SHA-256:** `GET /api/v1/audit-events/verify` (Header `X-Tenant-Id`)
  - Trả về: `{ "valid": true, "checked_events": 42, "total_chain_events": 42, "head_hash": "..." }`.
  - Nếu DB bị can thiệp trái phép sẽ trả `"valid": false`, `"tampered_event_id"`, `"reason"`.

**Cấu trúc mỗi bản ghi Audit Event trả về cho FE:**
```json
{
  "seq": 18,
  "eventId": "a1b2c3d4-...",
  "category": "publication",
  "action": "CONTENT_PUBLISHED",
  "actorId": "...",
  "actorUsername": "demo_publisher",
  "requestedBy": "...",
  "requestedByUsername": "demo_author",
  "approvedBy": "...",
  "approvedByUsername": "demo_approver",
  "executedBy": "...",
  "executedByUsername": "demo_publisher",
  "target": "content:...",
  "timestamp": "2026-12-18T15:30:00.123456+00:00",
  "policyOutcome": "allowed",
  "finalState": "scheduled",
  "reason": "Published manifest ... (immediate)",
  "correlationId": "...",
  "details": { "publication_id": "...", "manifest_id": "...", "targets": ["..."] },
  "prevHash": "...",
  "eventHash": "..."
}
```
> Khi dựng bảng Audit Log trên UI, Bắc hiển thị 7 cột cốt lõi để ghi điểm tối đa cho tiêu chí **SEC 04**: `Thời gian`, `Hành động (action)`, `Đối tượng (target)`, `Người yêu cầu (requestedByUsername)`, `Người duyệt (approvedByUsername)`, `Người thực thi (executedByUsername)`, `Kết quả (policyOutcome + finalState)` kèm nút **"Kiểm tra toàn vẹn SHA-256"**.

---

## 4. Ma Trận Ẩn / Khóa Nút Theo `user.permissions` Từ `/api/v1/auth/me`

| Vai trò (`role`) | Màn hình / Nút được phép bật trên UI |
| :--- | :--- |
| `CONTENT_AUTHOR` | Tạo / sửa / validate / gửi duyệt nội dung LED (`content:create`, `content:update`, `content:validate`, `approval:submit`), xem hàng chờ duyệt của mình (`approval:read`). **Khóa** nút Duyệt, Xuất bản, Thu hồi, Phát khẩn cấp, Dimming, Audit. |
| `CONTENT_APPROVER` | Xem hàng chờ duyệt (`approval:read`), **Phê duyệt / Từ chối** (`approval:decide` — khóa nếu `authorId === user_id`), **Thu hồi** nội dung (`publication:revoke`), xác nhận Dual-Control challenge khẩn cấp. |
| `CONTENT_PUBLISHER` | **Xuất bản / Lập lịch** nội dung đã `approved` (`publication:create`), **Thu hồi** (`publication:revoke`). |
| `OPERATOR` | Điều khiển **Dimming** (`control:lighting:dim`), **Xuất bản / Thu hồi** LED (`publication:create`, `publication:revoke`), **Phát & Hủy cảnh báo khẩn cấp 2FA** (`emergency:broadcast`, `emergency:cancel`). |
| `AUDITOR` | Chế độ **chỉ đọc**: xem thiết bị, nội dung, hàng chờ duyệt, cảnh báo khẩn cấp, **tra cứu Audit Log & Verify SHA-256** (`audit:read`). |
| `ADMIN` | Toàn bộ quyền quản trị user/role + vận hành. **Lưu ý:** Kể cả `ADMIN` vẫn bị **chặn tự phê duyệt** bài do chính mình tạo (`DSP 03`). |

---

## 5. Bảng Mã Lỗi HTTP & Cách Hiển Thị Trên UI

| HTTP | Ý nghĩa | Cách FE nên xử lý |
| :---: | :--- | :--- |
| `200` / `201` | Thành công đồng bộ | Cập nhật UI và refetch query liên quan. |
| `202` | Đã tiếp nhận & xếp hàng đợi MQTT (`dim`, `publish`, `revoke`, `emergency`) | Hiện trạng thái "Đã tiếp nhận (chờ phản hồi thiết bị)" và poll `commands/{id}`, `publications/{id}`, hoặc `led/displays/{assetId}/playback`. **Không tự giả lập thành công vật lý.** |
| `401` | Hết phiên / sai tài khoản / sai TOTP ở `/mfa/verify` | Chỉ refresh token tự động cho lỗi 401 ở API nghiệp vụ (không gọi refresh cho `/auth/login`, `/auth/refresh`, `/auth/mfa/verify`). |
| `403` | Thiếu quyền RBAC, ngoài tenant/site, tự phê duyệt (`DSP 03`), hoặc sai/thiếu mã 2FA (`MFA_REQUIRED` / `INVALID_MFA_CODE`) | Hiển thị nguyên văn `detail` màu đỏ, giữ nguyên form để người dùng nhập lại mã TOTP/Dual-Control. |
| `404` | Không tìm thấy tài nguyên trong phạm vi được phép | Hiển thị thông báo không tìm thấy và làm mới danh sách. |
| `409` | Sai trạng thái vòng đời (`draft` chưa duyệt đòi `publish`, nội dung đã `expired`/`revoked`), `Idempotency-Key` trùng nhưng khác payload, hoặc challenge 2FA đã dùng/hết hạn | Hiển thị thông báo xung đột + refetch trạng thái mới nhất từ server; tạo lại challenge mới nếu challenge hết hạn. |
| `422` | Lỗi dữ liệu đầu vào hoặc `CONTENT_VALIDATION_FAILED` | Hiển thị lỗi ngay cạnh trường/form; nếu có `detail.failedChecks` thì liệt kê từng tiêu chí bị fail. |
| `429` | Gửi request đăng nhập quá nhanh | Hiển thị "Thao tác quá nhanh, vui lòng chờ vài giây". |
| `503` | Cơ sở dữ liệu hoặc MQTT broker tạm gián đoạn | Hiển thị banner mất đồng bộ, khóa nút gửi lệnh, cho phép bấm "Thử lại" và gửi `correlation_id` cho Backend. |

---

## 6. Checklist Tổng Duyệt Demo E2E (Bắc FE + Vỹ BE)

Trước giờ tổng duyệt Demo, hai bên chạy lần lượt 6 kịch bản sau và xác nhận **0 lỗi 5xx** trên Network tab & **100% Audit Log hợp lệ**:

- [ ] **Kịch bản 1 — Đăng nhập & Phân quyền:** Đăng nhập lần lượt `CONTENT_AUTHOR`, `CONTENT_APPROVER`, `CONTENT_PUBLISHER`, `OPERATOR`, `AUDITOR`; kiểm tra `GET /api/v1/auth/me` trả đúng `tenant_id`, `site_ids`, `permissions`, `mfa_enabled`, chuyển đổi qua lại không bị Nginx 503.
- [ ] **Kịch bản 2 — Luồng duyệt LED đa tầng (`Draft -> Review -> Approved -> Scheduled -> Active`):**
  1. `AUTHOR` tạo playlist LED (2 mục media, có `contentRightsReference`), bấm **Validate** (7/7 pass) -> **Gửi duyệt** (`review`).
  2. Thử dùng chính `AUTHOR` duyệt -> UI khóa nút (và nếu gọi API trả `403` chống tự duyệt `DSP 03`).
  3. `APPROVER` mở Hàng chờ duyệt thấy đúng `contentTitle`, bấm **Từ chối** -> về `draft` -> `AUTHOR` sửa & gửi lại -> `APPROVER` bấm **Phê duyệt** (`approved`).
  4. `PUBLISHER` bấm **Xuất bản ngay** -> `202 scheduled` -> poll `/led/displays/{assetId}/playback` chuyển `active_playlist`.
- [ ] **Kịch bản 3 — Chỉnh sửa sau khi duyệt (`PUB 01`) & Thu hồi (`Revoke`):**
  1. Sửa 1 bản `approved` -> tự quay về `draft` v2, duyệt cũ chuyển `invalidated`.
  2. Trên bản đang `active`, `APPROVER` hoặc `OPERATOR` bấm **Thu hồi** kèm lý do -> `202 revoked`, màn hình playback quay về `fallback`.
- [ ] **Kịch bản 4 — Phát khẩn cấp 2FA (`TOTP` & `Dual-Control`) + Tự động hết hạn TTL:**
  1. Đang phát playlist bình thường -> `OPERATOR` tạo Challenge khẩn cấp (`ttlSeconds: 20`).
  2. Thử nhập sai TOTP -> `403 INVALID_MFA_CODE`, không ghi đè màn hình.
  3. Nhập đúng mã TOTP 6 số (hoặc Dual-Control với `APPROVER`) + tick xác nhận -> `202 active`, khung Preview màn hình chuyển ngay sang **KHẨN CẤP** với đồng hồ đếm ngược `remainingTtlSeconds`.
  4. Chờ hết 20s -> tự động chuyển `expired` và **tự khôi phục playlist bình thường** (`activePlaylist`).
  5. Test thêm nút **Hủy sớm** (`cancel`) với 1 cảnh báo khẩn cấp mới -> chuyển `cancelled` và khôi phục ngay.
- [ ] **Kịch bản 5 — Dimming & Energy & AI Alerts:** Gửi lệnh Dimming (`202` -> poll `verified`), mở biểu đồ Energy (`operations-series` trả `200`, không 404/422), mở trang AI Alerts (`200`).
- [ ] **Kịch bản 6 — Kiểm toán SEC 04:** Đăng nhập `AUDITOR` -> mở trang Audit Log -> lọc theo `target=content:<id>` và `category=emergency`, xác nhận có đủ **Ai yêu cầu, Ai duyệt, Ai thực thi, Kết quả cuối** -> bấm **Kiểm tra toàn vẹn SHA-256** (`GET /api/v1/audit-events/verify`) trả `"valid": true`.
