# PCCOM · Web Operations Console · W9-FE

Bản W9 giữ luồng LED, xác thực khẩn cấp và kiểm toán của SCRUM-61. Chạy các lệnh dưới đây trong thư mục
`src/frontend/pccom-frontend` của repo nhóm. Đã kiểm tra với Node.js 24 và npm 11.

```sh
npm ci
npm test
npm run build
npm run dev
```

Mở địa chỉ mà Vite in ra, mặc định là http://localhost:5173. Đăng nhập bằng
tài khoản thử nghiệm do nhóm cấp. FE chỉ giữ phiên trong bộ nhớ. Khi tải lại
toàn bộ trang, người dùng cần đăng nhập lại.

## Kết nối với backend

- Mặc định Vite chuyển `/api` và `/health` đến `http://127.0.0.1:8000`.
  Có thể đặt `STAGING_PROXY_TARGET` trong `.env.local` của thư mục này
  thành địa chỉ gốc do Hào cung cấp, không kèm `/api`. Khởi động lại Vite
  sau khi đổi. Dùng HTTPS hợp lệ hoặc đường hầm cục bộ được nhóm cấp.
- Để trống `VITE_API_BASE_URL` khi dùng proxy. Kiểm tra các tệp `.env` cũ
  từ tuần trước nếu trình duyệt vẫn gọi thẳng sang máy khác.
  Mọi giá trị có tiền tố `VITE_` đều có thể xuất hiện trong bản build.
- Nếu cần thu hẹp dữ liệu, dùng cặp `VITE_TENANT_ID` và `VITE_SITE_ID`
  đúng với tài khoản. Quyền thao tác do API xác định theo từng site.
- Mặc định bản đồ sử dụng OpenStreetMap. Khi mạng demo cần máy chủ bản đồ
  riêng, đặt `VITE_MAP_TILE_URL` theo mẫu `https://may-chu/{z}/{x}/{y}.png`
  trước khi build và kiểm tra ghi công theo nhà cung cấp.
- Bản Docker dùng `deploy/staging/Dockerfile.web` từ gốc repo. Nginx dùng
  `deploy/staging/nginx.conf` hiện có để chuyển `/api/` đến dịch vụ `api:8000`.
  Biến `STAGING_PROXY_TARGET` chỉ dành cho Vite dev và preview.

## Chạy thử theo vai trò

1. Ở **Tổng quan**, đối chiếu đèn và màn hình LED với danh sách đăng ký.
   Đèn chưa có bản tin được tách khỏi nhóm đã mất kết nối. Màu chấm đi kèm
   nhãn chữ. Dấu DEMO dựa trên trường `is_demo` nếu API trả về, hoặc
   cặp dấu hiệu W5 gồm `model = W5-TEST` và tên vị trí bắt đầu bằng `DEMO · `.
   Việc thiếu dấu DEMO không chứng minh thiết bị là phần cứng thật.
   Mở **Kiểm tra đồng bộ API** và chọn **Chạy kiểm tra**. Khi có đèn,
   màn hình LED và đủ quyền, kiểm tra sáu nhóm gồm phiên đăng nhập, thiết bị,
   năng lượng, cảnh báo AI, playlist và phát khẩn cấp.
2. Mở **Bản đồ GIS** để so sánh Online, Degraded và Offline. Đèn và biểu đồ
   đang mở cập nhật theo chu kỳ 5 giây. Cảnh báo AI cập nhật mỗi 10 giây.
   Mã F01–F04 phụ thuộc dữ liệu API. Giá trị thiếu không được xem là số 0.
3. **CONTENT_AUTHOR** tạo playlist từ URL media, sắp thứ tự, chọn màn hình,
   nhập khung giờ và mã bản quyền, kiểm tra kỹ thuật rồi gửi duyệt.
   Chỉ tải bản xem trước khi chủ động nhấn nút. Nếu chạy trên HTTPS, dùng
   media HTTPS có quyền truy cập và định dạng trình duyệt hỗ trợ.
4. **CONTENT_APPROVER** dùng tài khoản khác để duyệt hoặc từ chối.
   Khi bị từ chối, tác giả sửa và gửi lại. **CONTENT_PUBLISHER** xuất bản
   hoặc lập lịch rồi thu hồi. Bật **Hiện nội dung đã kết thúc** để xem lại
   bản đã thu hồi. Dùng thời gian và trạng thái do máy chủ trả về.
5. **OPERATOR** hoặc **ADMIN** chỉ diễn tập trên màn hình thử nghiệm đã
   được nhóm cho phép. Chọn đúng màn hình, nhập thông điệp, cơ quan, lý do
   và thời hạn. Xác thực bằng TOTP đã đăng ký hoặc để người thứ hai đủ
   quyền tự nhập tài khoản xác nhận. Kiểm tra đếm ngược, hủy và khôi phục.
   Chỉ gửi khi đã xác nhận ghi đè. UI lấy trạng thái sau mỗi 2 giây khi
   có lệnh hoạt động, 10 giây khi còn lại.
6. **AUDITOR** có quyền `audit:read` có thể xem nhật ký và yêu cầu API
   kiểm tra tính toàn vẹn của chuỗi sự kiện.

## Kiểm thử W9

Sau khi cài phụ thuộc bằng `npm ci`, chạy trong thư mục này với Node.js 24.

```sh
npm run typecheck
npm test
npx playwright install chromium
npm run test:ui
```

Nếu đã có Chromium tương thích, đặt `CHROMIUM_PATH` đến tệp thực thi
thay cho bước tải trình duyệt. Lệnh `test:ui` build lại bản production,
mở Vite preview trên `127.0.0.1:4189` và chạy Playwright. Dùng bản sao
sạch với cấu hình mặc định. Các tình huống trong `tests/ui` chặn yêu cầu
API tại trình duyệt, dùng bộ dữ liệu riêng và không cần tài khoản Staging.
Không dùng bộ dữ liệu thử để báo cáo Observation.

Luồng tích hợp với FastAPI và PostgreSQL tạm có hướng dẫn riêng trong
[báo cáo kiểm thử W9](../../../docs/w9-fe/TEST_REPORT.md). Báo cáo cũng
có kịch bản bàn phím cho QA trên Staging và giới hạn của từng phép thử.

## Điều hướng khi trình diễn

- Dùng Tab và Shift+Tab để đi giữa các thao tác. Enter mở liên kết.
  Dùng liên kết bỏ qua điều hướng để chuyển nhanh tới nội dung.
- Trên GIS, chọn **Đi tới danh sách và điều khiển đèn** để bỏ qua bản đồ.
  Mỗi hàng có liên kết đến đúng đèn và mã cảnh báo theo API.
- Ở trang năng lượng, dùng mũi tên trên bộ lọc rồi mở bảng số liệu
  bằng Enter hoặc Space. Tab vào bảng và dùng mũi tên để cuộn.
  Các khoảng thiếu số đo giữ giá trị trống. Phạm vi chỉ có đèn đường.
- Trong nội dung LED, Enter chọn playlist. Chọn mục bằng mũi tên,
  dùng nút tải để mở ảnh hoặc video. Video ở trạng thái tạm dừng khi mở.
  Đổi mục yêu cầu tải lại theo lựa chọn của người dùng.
- Trong hộp thoại khẩn cấp, Tab và Shift+Tab ở trong hộp thoại.
  Escape đóng khi chưa gửi yêu cầu. Sau khi đồng hồ về 0, kiểm tra
  phản hồi mới từ API và trạng thái đích trước khi kết luận đã khôi phục.

Không đưa tài khoản, token, mã TOTP, khóa riêng hoặc tệp môi trường lên Git.
